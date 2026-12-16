"""Separate CPU worker: matches only sufficiently long, non-overlapping turns."""
import argparse,hashlib,json,math,sys,time,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def verify_source(request,data,samples):
    audio=Path(request['audio']).resolve()
    if data.get('model') not in ('moss','sensevoice-int8-diarized-v1') or Path(data.get('input','')).resolve()!=audio:
        raise ValueError('转写结果与本次音频来源不一致。')
    if hashlib.sha256(audio.read_bytes()).hexdigest()!=request['sha256']:
        raise ValueError('音频快照已变更，取消姓名匹配。')
    seconds=len(samples)/16000
    processed=data.get('processed_seconds')
    if not isinstance(processed,(int,float)) or not math.isfinite(processed) or not 3<=seconds<=30 or abs(processed-seconds)>.002:
        raise ValueError('转写时长与音频不一致。')
    return seconds

def screen_transcription(segments,seconds):
    from meeting_core import screen_segments
    rows=screen_segments(segments,seconds)
    for row,raw in zip(rows,segments):
        if raw.get('identity_eligible') is False:
            row['eligible']=False
            row['reason']='说话人分段证据不足或重叠发言，不填写姓名'
    return rows

def execute(request,db=None):
    import numpy as np
    from trial_core import decode_audio
    from meeting_core import screen_segments,attach_names,render_transcript,render_minutes_source
    from voiceprint_core import extract_samples,identify_embedding,resolve_candidates
    started=time.perf_counter()
    data=json.loads(Path(request['moss_result']).read_text(encoding='utf-8'))
    samples=decode_audio(request['audio'],31)
    seconds=verify_source(request,data,samples)
    selected=request['selected']
    database={} if db is None else {'db':db}
    if selected:resolve_candidates(selected,**database)
    rows=screen_transcription(data['segments'],seconds)
    for row,raw in zip(rows,data['segments']):
        for key in ['unrecognized_audio','recognition_retry','asr_alignment','raw_recognized_text','text_corrections']:
            if key in raw:row[key]=raw[key]
        if raw.get('timestamp_adjustment') and row.get('_valid'):
            row['timestamp_adjustment']=dict(raw['timestamp_adjustment'])
    def match_audio(audio):
        if not selected:
            return dict(accepted=False,reason='未录入声纹档案，保留匿名标签')
        vector,metrics=extract_samples(audio)
        return identify_embedding(vector,selected,request['threshold'],request['margin'],**database)
    from speaker_pooling import match_speaker_groups
    rows,decisions=match_speaker_groups(rows,samples,match_audio)
    from short_speaker import match_short_turns
    rows,decisions=match_short_turns(rows,decisions,samples,selected,request['threshold'],request['margin'],db=db)
    named=attach_names(rows,decisions)
    from meeting_speaker_anchors import refine,apply
    anchor_report=refine(named,samples,selected,request['sha256'])
    named=apply(named,anchor_report,request['sha256'])
    from asr_canonical import apply as canonicalize
    named,correction_warnings=canonicalize(named,selected)
    warnings=list(data.get('warnings',[]))
    warnings.extend(correction_warnings)
    methods={correction.get('method') for row in named for correction in row.get('text_corrections',[])}
    if 'user_confirmed_spelling_rule' in methods:warnings.append('部分词汇使用已确认的拼写规则校正；逐段保留原始识别文字。')
    if 'isolated_speaker_term_check' in methods:warnings.append('部分易混词经单人发言片段复核并修正；逐段保留原始识别文字。')
    if any(r.get('timestamp_adjustment') for r in named):warnings.append('解码结束时间轻微超出音频，已收回到实际音频末尾；原始时间保留在分段详情，边界处文字需核对。')
    if data.get('possibly_truncated'):warnings.append('MOSS输出达到长度上限，转写可能不完整。')
    if not rows:warnings.append('未解析出时间片段，原始输出保留，未进行姓名匹配。')
    if any('冲突' in r['reason'] for r in named):warnings.append('部分说话人标签存在身份冲突，已撤回对应姓名。')
    if any(r.get('match',{}).get('method')=='independent_short_turn_v11' for r in named):warnings.append('部分短句通过独立中文声纹模型的两次核验；相似度不是概率，需核对实际姓名。')
    warnings.append('同一分段同标签的非重叠短句汇总匹配；证据不足、身份不一致或已标出的重叠片段保留匿名。说话人分段错误或未标出的混音仍可能误认。')
    result=dict(speaker_refinement=anchor_report,audio=request['audio'],audio_sha256=request['sha256'],processed_seconds=seconds,
        candidate_count=len(selected),segments=named,transcript=render_transcript(named) or data['text'],
        minutes_source=render_minutes_source(named) or data['text'],
        raw_moss_text=data['text'],possibly_truncated=bool(data.get('possibly_truncated')),
        warnings=warnings,review_required=True,calibrated=False,device='cpu',
        transcription_device=data.get('device','cpu'),transcription_backend=data.get('backend','Windows CPU'),naming_device='cpu',
        hotwords_sha256=data.get('hotwords_sha256',__import__('asr_hotwords').fingerprint([])),hotwords_count=data.get('hotwords_count',0),hotwords_terms=data.get('hotwords_terms',[]),hotwords_warnings=data.get('hotwords_warnings',[]),
        moss_seconds=data['total_seconds'],moss_dtype=data.get('dtype'),moss_peak_memory_gib=data.get('peak_process_memory_gib'),
        moss_inference_rtf=data.get('inference_rtf'),naming_seconds=time.perf_counter()-started,
        transcription_engine=data.get('model'),model_reused=data.get('model_reused',False),asr_load_seconds=data.get('load_seconds'))
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--request',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--parent-pid',type=int,required=True)
    args=parser.parse_args()
    from trial_core import watch_parent
    watch_parent(args.parent_pid)
    import msvcrt,psutil
    with open(ROOT/'work/inference.lock','a+b') as lock:
        lock.seek(0,2)
        if not lock.tell():lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('已有语音或纪要任务运行，请稍后再试。')
        try:
            if psutil.virtual_memory().available<2*2**30:raise RuntimeError('当前可用内存不足2GiB，请关闭不用的软件。')
            result=execute(json.loads(args.request.read_text(encoding='utf-8')))
            result['peak_naming_memory_gib']=getattr(psutil.Process().memory_info(),'peak_wset',0)/2**30
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
            args.output.with_suffix('.txt').write_text(result['transcript']+'\n\n注意：'+'；'.join(result['warnings']),encoding='utf-8-sig')
        finally:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
