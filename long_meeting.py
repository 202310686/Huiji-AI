"""Disk-backed long recording preparation and conservative chunk assembly."""
import hashlib,json,math,os,re,shutil
from pathlib import Path
from uuid import uuid4
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))/'results/meetings'
RATE=16000
MAX_SECONDS=7200

def file_hash(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def write_json(path,data):
    path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    os.replace(tmp,path)

def ranges(frames):
    if not isinstance(frames,int) or not 3*RATE<=frames<=MAX_SECONDS*RATE:raise ValueError('长录音试验接受3秒至2小时，不会静默截取。')
    count=math.ceil(frames/(25*RATE))
    return [(i*frames//count,(i+1)*frames//count) for i in range(count)]

def folder(identifier,root=ROOT):
    if not isinstance(identifier,str) or not re.fullmatch('[0-9a-f]{32}',identifier):raise ValueError('请填写有效的长录音任务ID。')
    root=Path(root).resolve();job=(root/identifier).resolve()
    if job.parent!=root:raise ValueError('任务路径无效。')
    return job

def prepare(audio,selected,threshold,margin,root=ROOT):
    import av,soundfile as sf
    source=Path(audio)
    if not source.is_file():raise ValueError('请先上传录音。')
    if not -1<=threshold<=1 or not 0<=margin<=1:raise ValueError('声纹参数无效。')
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root).free<2*2**30:raise ValueError('项目所在磁盘需至少2GiB可用空间用于音频快照及分段。')
    identifier=uuid4().hex;job=folder(identifier,root);job.mkdir()
    snapshot=job/'audio.wav';frames=0
    try:
        with av.open(str(source)) as container,sf.SoundFile(snapshot,'w',samplerate=RATE,channels=1,subtype='PCM_16') as out:
            if not container.streams.audio:raise ValueError('文件没有音轨。')
            resampler=av.AudioResampler(format='s16',layout='mono',rate=RATE)
            def append(output):
                nonlocal frames
                part=output.to_ndarray().reshape(-1);frames+=len(part)
                if frames>MAX_SECONDS*RATE:raise ValueError('当前试验最多接受2小时录音，未进行静默截断。')
                out.write(part)
            for frame in container.decode(audio=0):
                for output in resampler.resample(frame):append(output)
            for output in resampler.resample(None):append(output)
        ranges(frames)  # Enforce the existing recording duration limit first.
        from meeting_boundaries import phrase_pause_ranges,PHRASE_STRATEGY
        chunks=[]
        with sf.SoundFile(snapshot) as wave:
            parts=phrase_pause_ranges(wave,frames)
            for index,(start,end) in enumerate(parts):
                directory=job/'chunks'/f'{index+1:04d}';directory.mkdir(parents=True)
                path=directory/'audio.wav';wave.seek(start)
                sf.write(path,wave.read(end-start,dtype='int16'),RATE,subtype='PCM_16')
                chunks.append(dict(start=start,end=end,audio=str(path.relative_to(job)),output=str((directory/'named.json').relative_to(job)),sha256=file_hash(path)))
        task=dict(version=3,segment_strategy=PHRASE_STRATEGY,id=identifier,frames=frames,sha256=file_hash(snapshot),selected=list(selected),threshold=threshold,margin=margin,chunks=chunks,state='ready')
        write_json(job/'task.json',task)
        from recording_metadata import inherit_capture
        inherit_capture(source,job,task)
        return task
    except BaseException:
        # Preserve a failed preparation for diagnosis; never publish it as complete.
        write_json(job/'preparation-failed.json',dict(id=identifier,frames=frames,state='preparation_failed'))
        raise

def load_task(identifier,root=ROOT):
    job=folder(identifier,root);task=json.loads((job/'task.json').read_text(encoding='utf-8'))
    if task.get('version') not in [1,2,3] or task.get('id')!=identifier or task.get('chunks') is None:raise ValueError('任务版本或来源不匹配。')
    if file_hash(job/'audio.wav')!=task['sha256']:raise ValueError('原始音频快照已改变，不能恢复此任务。')
    if task['version']==1:expected=ranges(task['frames'])
    else:
        from meeting_boundaries import valid_partition,STRATEGY,valid_phrase_partition,PHRASE_STRATEGY
        expected=[(c['start'],c['end']) for c in task['chunks']]
        strategy,validate=(STRATEGY,valid_partition) if task['version']==2 else (PHRASE_STRATEGY,valid_phrase_partition)
        if task.get('segment_strategy')!=strategy or not validate(task['frames'],expected):raise ValueError('停顿分段边界不完整或时长无效。')
    if len(expected)!=len(task['chunks']):raise ValueError('任务分段信息不完整。')
    for index,(chunk,span) in enumerate(zip(task['chunks'],expected)):
        directory=job/'chunks'/f'{index+1:04d}'
        for key,filename in [('audio','audio.wav'),('output','named.json')]:
            if (job/chunk[key]).resolve()!=(directory/filename).resolve() or directory.resolve().parent!=(job/'chunks').resolve():raise ValueError('分段路径无效。')
        if (chunk['start'],chunk['end'])!=span or file_hash(job/chunk['audio'])!=chunk['sha256']:raise ValueError('分段音频或边界已变更。')
    return task

def verified_result(job,chunk):
    path=Path(job)/chunk['output']
    if not path.is_file():return None
    try:
        result=json.loads(path.read_text(encoding='utf-8'))
        if result.get('audio_sha256')!=chunk['sha256'] or result.get('possibly_truncated') or not isinstance(result.get('segments'),list):return None
        seconds=(chunk['end']-chunk['start'])/RATE;processed=result['processed_seconds']
        if not isinstance(processed,(int,float)) or not math.isfinite(processed) or abs(processed-seconds)>.002:return None
        if not result['segments']:
            return result if result.get('verified_digital_silence') and silence_result(job,chunk) is not None else None
        for row in result['segments']:
            if not isinstance(row,dict):return None
            start,end=row.get('start'),row.get('end')
            if not all(isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v) for v in [start,end]) or not 0<=start<end<=seconds+.001:return None
        return result
    except (OSError,ValueError,KeyError,TypeError):return None

def silence_result(job,chunk):
    """Only exact zero PCM qualifies; quiet voices/noise never get discarded."""
    import soundfile as sf,numpy as np
    with sf.SoundFile(Path(job)/chunk['audio']) as wave:
        if wave.samplerate!=RATE or wave.channels!=1 or wave.frames!=chunk['end']-chunk['start']:return None
        for block in wave.blocks(blocksize=RATE,dtype='int16'):
            if np.any(block):return None
    return dict(audio_sha256=chunk['sha256'],processed_seconds=(chunk['end']-chunk['start'])/RATE,segments=[],verified_digital_silence=True,possibly_truncated=False,warnings=[])

def merge(task,results,audio,refinement=True):
    from meeting_core import render_transcript,render_minutes_source
    from asr_hotwords import fingerprint
    if len(results)!=len(task['chunks']) or any(r is None or r.get('possibly_truncated') for r in results):raise ValueError('存在未完成或截断的分段，不能发布完整会议。')
    vocabulary={r.get('hotwords_sha256',fingerprint([])) for r in results if not r.get('verified_digital_silence')}
    if len(vocabulary)>1:raise ValueError('不同分段热词不一致，未合并为整场结果。')
    boundary_note='优先在持续停顿处分段，整场音频连续保留；连续讲话超过模型时长时仍需核对边界。' if task.get('version')==3 else '在附近低能量停顿处切分，所有音频连续保留；无明显停顿时仍需核对分段边界。' if task.get('version')==2 else '长录音分段试验：切分处可能截断词语，请对照边界录音核对。'
    rows=[];silent=[];warnings=[boundary_note,'匿名标签只在各分段内有效；不同分段不自动合并未知说话人。同名声纹匹配也需核对。']
    for index,(chunk,result) in enumerate(zip(task['chunks'],results)):
        seconds=(chunk['end']-chunk['start'])/RATE
        for row in result['segments']:
            start,end=row.get('start'),row.get('end')
            if not all(isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v) for v in [start,end]) or not 0<=start<end<=seconds+.001:raise ValueError(f'第{index+1}段含无效时间戳，未发布完整会议。')
            item=dict(row,start=start+chunk['start']/RATE,end=end+chunk['start']/RATE,speaker=f'分段{index+1:04d}/{row.get("speaker","未标注")}',chunk=index+1)
            rows.append(item)
        if not result['segments']:
            if result.get('verified_digital_silence'):silent.append(dict(start=chunk['start']/RATE,end=chunk['end']/RATE))
            else:raise ValueError(f'第{index+1}段没有有效时间片段，不能当作已完整转写。')
        warnings.extend(f'第{index+1}段：{w}' for w in result.get('warnings',[]))
    anchor_report={}
    if refinement:
        from meeting_speaker_anchors import load_report,apply
        anchor_report=load_report(Path(audio).parent,rows,task['sha256'])
        if anchor_report:rows=apply(rows,anchor_report,task['sha256'])
    missing=[dict(start=r['start'],end=r['end'],text=r['text']) for r in rows if r.get('unrecognized_audio')]
    return dict(transcription_complete=not missing,unrecognized_audio_intervals=missing,speaker_refinement=anchor_report,audio=str(audio),audio_sha256=task['sha256'],processed_seconds=task['frames']/RATE,segments=rows,
        quality_audit_seconds=sum(r.get('quality_audit_seconds',0) for r in results),
        transcript=render_transcript(rows) or '录音仅含已验证的数字静音，没有转写文字。',minutes_source=render_minutes_source(rows),warnings=list(dict.fromkeys(warnings)),silence_intervals=silent,
        hotwords_sha256=next(iter(vocabulary),fingerprint([])),hotwords_count=max((r.get('hotwords_count',0) for r in results),default=0),hotwords_terms=next((r.get('hotwords_terms',[]) for r in results if r.get('hotwords_terms')),[]),hotwords_warnings=list(dict.fromkeys(w for r in results for w in r.get('hotwords_warnings',[]))),
        transcription_devices=sorted({r.get('transcription_device','cpu') for r in results if not r.get('verified_digital_silence')}),naming_device='cpu',
        possibly_truncated=False,review_required=True,calibrated=False,device='cpu',long_recording=True,chunk_count=len(results),candidate_count=len(task['selected']))
