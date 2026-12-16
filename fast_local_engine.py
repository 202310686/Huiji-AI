"""CPU INT8 transcription with independent diarization and conservative coverage."""
from pathlib import Path
import hashlib, math, os, re, time

MODEL_ID='sensevoice-int8-diarized-v1'
CONFUSABLE_TERM = re.compile(r'(?:加载|下载)(?:缓慢|很慢|太慢|速度(?:较)?慢|延迟)')

def audible_regions(audio):
    """Low energy threshold supplements VAD; these regions never prove identity."""
    import numpy as np
    size=320;duration=len(audio)/16000
    count=len(audio)//size
    if not count:return []
    rms=np.sqrt(np.mean(np.asarray(audio[:count*size]).reshape(-1,size)**2,axis=1))
    active=np.flatnonzero(rms>.002)
    if not len(active):return []
    groups=[];start=last=int(active[0])
    for frame in active[1:]:
        if frame-last>10:
            if last-start>=5:groups.append((max(0.,start*.02-.1),min(duration,(last+1)*.02+.1)))
            start=int(frame)
        last=int(frame)
    if last-start>=5:groups.append((max(0.,start*.02-.1),min(duration,(last+1)*.02+.1)))
    return groups

def checked_text(row,text):
    text=text.strip()
    if not any(c.isalnum() for c in text):
        if not row.get('speech_confirmed',True):return ''
        raise ValueError(f'检测到的讲话片段 {row["start"]:.2f}～{row["end"]:.2f} 秒未识别出有效文字，未发布完整转写；请回听并用原版MOSS重试。')
    return text

def empty_boundary(row,text,audio,retry):
    """Keep undecodable unassigned audio visible, never classify it as silence."""
    import numpy as np
    if any(c.isalnum() for c in text) or row.get('identity_eligible') is not False or row.get('speaker')!='分段待核对':return None
    if len(audio)<3200 or not np.isfinite(audio).all():return None
    rms=float(np.sqrt(np.mean(np.asarray(audio,dtype='float64')**2)))
    second=retry(audio[320:-320]).strip()
    if any(c.isalnum() for c in second):
        return dict(row,text=second,recognition_retry=dict(method='independent_trimmed_audio',original_text=text))
    return dict(row,text='[此段声音未识别出文字，需回听]',unrecognized_audio=True,
                recognition_retry=dict(method='independent_trimmed_audio',original_text=text,retry_text=second,rms=rms))


def same_recognized_text(left,right):
    """Allow one internal ASR substitution in a long otherwise identical turn.

    This only restores the independently diarized core interval. It neither
    confirms uncertain boundary audio nor changes voiceprint acceptance scores.
    Insertions/deletions and changed leading/trailing words remain excluded.
    """
    def letters(text):return ''.join(c for c in text if c.isalnum())
    left,right=letters(left),letters(right)
    if not left or len(left)!=len(right):return False
    differences=[i for i,(a,b) in enumerate(zip(left,right)) if a!=b]
    if not differences:return True
    return len(left)>=16 and len(differences)==1 and 3<=differences[0]<len(left)-3 and not any(c.isdigit() for c in (left[differences[0]],right[differences[0]]))

def same_trimmed_tail_text(context,core_text):
    """Accept minor internal spelling differences when only an uncertain tail was cut."""
    left=''.join(c for c in context if c.isalnum())
    right=''.join(c for c in core_text if c.isalnum())
    if len(left)!=len(right) or len(left)<16:return False
    changed=[i for i,(a,b) in enumerate(zip(left,right)) if a!=b]
    if not 1<=len(changed)<=(2 if len(left)>=40 else 1):return False
    return all(2<=i<len(left)-3 and all('\u4e00'<=s[i]<='\u9fff' and s[i] not in '不没无未非零一二三四五六七八九十' for s in (left,right)) for i in changed)


def reconcile_core_term(context, core_text):
    """Use the isolated speaker's decode for a known, uniquely aligned term."""
    if not CONFUSABLE_TERM.search(context) or not same_recognized_text(context, core_text):
        return context
    positions = [i for i, char in enumerate(context) if char.isalnum()]
    left = ''.join(context[i] for i in positions)
    right = ''.join(char for char in core_text if char.isalnum())
    for match in CONFUSABLE_TERM.finditer(left):
        start, end = match.span()
        alternate = right[start:end]
        if {match[0][:2], alternate[:2]} == {'加载', '下载'} and match[0][2:] == alternate[2:]:
            position = positions[start]
            return context[:position] + alternate[0] + context[position + 1:]
    return context

def identity_core(row):
    parts=row.get('recognition_adjustment',{}).get('source_regions',[])
    safe=[part for part in parts if part.get('identity_eligible')]
    if len(safe)!=1:return None
    core=safe[0]
    if core['end']-core['start']<.12:return None
    other=[part for part in parts if part is not core]
    if not other or sum(p['end']-p['start'] for p in other)>1.5:return None
    if any('重叠' in p.get('speaker','') or p['start']<core['end'] and p['end']>core['start'] for p in other):return None
    return dict(core)

def recognition_regions(regions):
    """Give boundary fragments context without discarding audio or guessing names."""
    import copy
    rows=copy.deepcopy(regions)
    index=0
    while index<len(rows):
        row=rows[index]
        if not row['speech_confirmed'] or row['end']-row['start']>=1.2:
            index+=1;continue
        neighbors=[]
        if index>0 and 0<=row['start']-rows[index-1]['end']<=.12:
            neighbors.append(index-1)
        if index+1<len(rows) and 0<=rows[index+1]['start']-row['end']<=.12:
            neighbors.append(index+1)
        if not neighbors:
            index+=1;continue
        neighbor=min(neighbors,key=lambda i:rows[i]['end']-rows[i]['start'])
        lo,hi=sorted((index,neighbor));parts=rows[lo:hi+1]
        original=[]
        for part in parts:
            original.extend(part.get('recognition_adjustment',{}).get('source_regions',[
                {k:part[k] for k in ('start','end','speaker','identity_eligible','speech_confirmed')}]))
        merged=dict(start=parts[0]['start'],end=parts[-1]['end'],speaker='边界待核对',
                    identity_eligible=False,speech_confirmed=True,
                    recognition_adjustment=dict(policy='short_boundary_context',source_regions=original))
        rows[lo:hi+1]=[merged];index=lo
    return rows

def speech_regions(turns, speech, duration, extra=()):
    """Partition diarization + VAD coverage; uncertain/overlap regions cannot be named."""
    if not math.isfinite(duration) or duration<=0:raise ValueError('录音时长无效。')
    for start,end,*_ in list(turns)+list(speech)+list(extra):
        if not all(isinstance(x,(int,float)) and math.isfinite(x) for x in (start,end)) or not 0<=start<end<=duration:
            raise ValueError('说话人分段时间无效，未采用。')
    edges=sorted({x for row in list(turns)+list(speech)+list(extra) for x in row[:2]})
    result=[]
    for a,b in zip(edges,edges[1:]):
        mid=(a+b)/2;ids={s for start,end,s in turns if start<=mid<end}
        confirmed=bool(ids) or any(start<=mid<end for start,end in speech)
        if not confirmed and not any(start<=mid<end for start,end in extra):continue
        safe=len(ids)==1
        speaker=f'S{int(next(iter(ids)))+1:02d}' if safe else ('重叠发言' if ids else '分段待核对')
        if result and result[-1]['speaker']==speaker and (result[-1]['end']==a or (not safe and a-result[-1]['end']<=.6)):
            result[-1]['end']=b
            result[-1]['speech_confirmed']=result[-1]['speech_confirmed'] or confirmed
        else:result.append(dict(start=a,end=b,speaker=speaker,identity_eligible=safe,speech_confirmed=confirmed))
    return result

class FastEngine:
    def __init__(self, assets):
        import sherpa_onnx as s
        assets = Path(assets)
        start = time.perf_counter()
        # SenseVoice and Pyannote gain from a third thread on this Windows desktop.
        # Leave the parallelism at the earlier setting on smaller hosts.
        import psutil
        try:
            logical_cpus = len(psutil.Process().cpu_affinity())
        except (AttributeError, OSError, psutil.Error):
            logical_cpus = os.cpu_count() or 1
        decode_threads = 3 if logical_cpus >= 8 else 2
        config_path = Path(__file__).with_name('fast-cpu-ort.conf')
        provider = f'cpu:{config_path}' if config_path.is_file() else 'cpu'
        asr=assets/'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17'
        self.asr=s.OfflineRecognizer.from_sense_voice(model=str(asr/'model.int8.onnx'),tokens=str(asr/'tokens.txt'),num_threads=decode_threads,provider=provider,language='zh',use_itn=True)
        config=s.OfflineSpeakerDiarizationConfig(
            segmentation=s.OfflineSpeakerSegmentationModelConfig(pyannote=s.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(assets/'sherpa-onnx-pyannote-segmentation-3-0/model.onnx')),num_threads=decode_threads,provider=provider),
            embedding=s.SpeakerEmbeddingExtractorConfig(model=str(assets/'speaker.onnx'),num_threads=2,provider=provider),
            clustering=s.FastClusteringConfig(num_clusters=-1,threshold=.5),min_duration_on=.2,min_duration_off=.3)
        if not config.validate():raise ValueError('快速转写模型文件缺失或配置无效。')
        self.diarizer=s.OfflineSpeakerDiarization(config)
        self.vad_config=s.VadModelConfig();self.vad_config.silero_vad.model=str(assets/'silero_vad.onnx')
        self.vad_config.silero_vad.min_speech_duration=.15;self.vad_config.silero_vad.min_silence_duration=.2
        self.vad_config.sample_rate=16000;self.vad_config.num_threads=1
        self.vad_config.provider=provider
        self.vad = s.VoiceActivityDetector(self.vad_config, buffer_size_in_seconds=60)
        self.load_seconds=time.perf_counter()-start;self.calls=0

    def transcribe(self,path,expected_sha,progress=lambda text:None):
        import soundfile as sf
        path=Path(path).resolve();start=time.perf_counter()
        cpu_start = time.process_time()
        phases = {}

        def measure(name, function, *args):
            wall, cpu = time.perf_counter(), time.process_time()
            result = function(*args)
            slot = phases.setdefault(name, {'wall': 0., 'cpu': 0., 'calls': 0})
            slot['wall'] += time.perf_counter() - wall
            slot['cpu'] += time.process_time() - cpu
            slot['calls'] += 1
            return result
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if digest!=expected_sha:raise ValueError('录音快照已改变，取消转写。')
        audio,rate=sf.read(path,dtype='float32');seconds=len(audio)/rate
        if rate!=16000 or audio.ndim!=1 or not 3<=seconds<=30:raise ValueError('快速转写需要3～30秒的16kHz单声道录音片段。')
        progress('正在划分说话人片段')
        turns=[]
        for seg in measure('diarization', self.diarizer.process, audio).sort_by_start_time():
            # Model output can extend to its padded final analysis frame.
            a=max(0.,float(seg.start));b=min(seconds,float(seg.end))
            if a<b:turns.append((a,b,int(seg.speaker)))
        def detect_speech():
            vad = self.vad
            vad.reset()
            import numpy as np
            padded=np.pad(audio,(0,16000))
            for offset in range(0,len(padded),512):vad.accept_waveform(padded[offset:offset+512])
            vad.flush();speech=[]
            while not vad.empty():
                row=vad.front;a=row.start/16000;b=min(seconds,(row.start+len(row.samples))/16000)
                if a<b:speech.append((a,b))
                vad.pop()
            return speech

        speech = measure('vad', detect_speech)
        regions=recognition_regions(speech_regions(turns,speech,seconds,extra=audible_regions(audio)));rows=[];boundary_review=[]
        for index,row in enumerate(regions,1):
            if not row['speech_confirmed'] and row['end']-row['start']<.35:
                boundary_review.append(dict(start=row['start'],end=row['end'],reason='仅能量补查检出的短边界，未确认有人讲话，需回听'))
                continue
            progress(f'正在转文字（{index}/{len(regions)}片段）')
            stream=self.asr.create_stream()
            stream.accept_waveform(rate,audio[round(row['start']*rate):round(row['end']*rate)])
            measure('primary_decode', self.asr.decode_stream, stream)
            def retry_empty(samples):
                independent=self.asr.create_stream();independent.accept_waveform(rate,samples)
                measure('empty_retry', self.asr.decode_stream, independent)
                return independent.result.text
            recovered=empty_boundary(row,stream.result.text,audio[round(row['start']*rate):round(row['end']*rate)],retry_empty)
            if recovered is not None:
                rows.append(recovered)
                if recovered.get('unrecognized_audio'):
                    boundary_review.append(dict(start=row['start'],end=row['end'],reason='未分配声音两次识别没有有效文字；保留未识别标记，不视为静音'))
                continue
            text=checked_text(row,stream.result.text)
            if text:
                core=identity_core(row)
                if core is not None:
                    progress('正在独立核验主体发言与姓名匹配范围')
                    independent=self.asr.create_stream()
                    independent.accept_waveform(rate,audio[round(core['start']*rate):round(core['end']*rate)])
                    measure('identity_core_decode', self.asr.decode_stream, independent)
                    core_text=independent.result.text.strip()
                    exact=same_recognized_text(text,core_text)
                    tail=(core['start']==row['start'] and core['end']<row['end']
                          and same_trimmed_tail_text(text,core_text))
                    if exact or tail:
                        adjustment=dict(row['recognition_adjustment'],identity_core_recovered=True,
                                        identity_core_text=core_text,identity_context_text=text,
                                        identity_text_check=('independent_core_trimmed_tail_spelling' if tail and not exact
                                                             else 'same_length_one_internal_substitution_at_most'))
                        for part in adjustment['source_regions']:
                            if not part.get('identity_eligible'):
                                boundary_review.append(dict(start=part['start'],end=part['end'],reason='主体片段独立识别与上下文结果一致；此边界未产生额外可确认文字，未赋予姓名'))
                        row=dict(core,recognition_adjustment=adjustment)
                        corrected = reconcile_core_term(text, core_text) if exact else text
                        if corrected != text:
                            row['raw_recognized_text'] = text
                            row['text_corrections'] = [dict(method='isolated_speaker_term_check',
                                                            before=text, after=corrected)]
                            text = corrected
                timing_result = independent.result if row.get('recognition_adjustment', {}).get('identity_core_recovered') else stream.result
                rows.append(dict(row,text=text,asr_alignment=dict(
                    text=timing_result.text.strip(), tokens=list(timing_result.tokens),
                    timestamps=list(timing_result.timestamps))))
            else:boundary_review.append(dict(start=row['start'],end=row['end'],reason='能量补查检出声音但未确认讲话，未识别出文字，需回听'))
        if not rows:raise ValueError('未识别到可确认的讲话文字；录音已保留，可试听后重试或选择原版多人转写。')
        from asr_hotwords import fingerprint
        elapsed=time.perf_counter()-start;reused=self.calls>0;self.calls+=1
        return dict(model=MODEL_ID,input=str(path),audio_sha256=digest,processed_seconds=seconds,segments=rows,
            text='\n'.join(r['text'] for r in rows),device='cpu',backend='Windows CPU 快速转写＋说话人分段',dtype='int8',
            asr_profile=dict(wall=elapsed, cpu=time.process_time()-cpu_start, phases=phases),
            total_seconds=elapsed,load_seconds=0. if reused else self.load_seconds,inference_seconds=elapsed,
            inference_rtf=elapsed/seconds,model_reused=reused,possibly_truncated=False,
            hotwords_sha256=fingerprint([]),hotwords_count=0,hotwords_terms=[],hotwords_warnings=['快速模式暂不应用热词；可选择原版MOSS使用热词。'],
            boundary_review=boundary_review,
            recognition_adjustments=[row['recognition_adjustment'] for row in rows if row.get('recognition_adjustment')],
            warnings=['时间戳为讲话片段边界，并非逐字对齐；重叠发言和分段证据不足的片段不填写姓名。']+([f'有{len(boundary_review)}处未确认声音边界，请按分段详情时间回听。'] if boundary_review else [])+(['过短边界已连同相邻上下文识别；仅在主体独立识别文字一致时恢复主体姓名匹配，其他部分保留未确认。'] if any(row.get('recognition_adjustment') for row in rows) else []))
