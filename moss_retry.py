"""Bounded retries of incomplete output or invalid time localization, preserving PCM."""
import copy,hashlib,json,math,wave
from pathlib import Path
RATE=16000
POLICY='bounded_output_retry_v12'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,data):
    path=Path(path);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)
def pcm(path):
    with wave.open(str(path),'rb') as w:
        if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,RATE):raise ValueError('重试需要16kHz单声道PCM录音。')
        frames=w.getnframes();data=w.readframes(frames)
    if len(data)!=frames*2:raise ValueError('PCM录音不完整。')
    return frames,data

def valid(result,path,digest,hotwords,complete=False,*,check_timestamps=True):
    try:
        frames,_=pcm(path)
        if not isinstance(result,dict):return False
        if result.get('model')!='moss' or result.get('dtype')!='float32' or result.get('audio_sha256')!=digest or sha(path)!=digest or Path(result.get('input','')).resolve()!=Path(path).resolve():return False
        if result.get('hotwords_sha256')!=hotwords or type(result.get('possibly_truncated')) is not bool:return False
        if not math.isfinite(result.get('processed_seconds',-1)) or abs(result['processed_seconds']-frames/RATE)>.002 or not isinstance(result.get('segments'),list):return False
        if complete and result['possibly_truncated']:return False
        for r in result['segments']:
            if not isinstance(r,dict):return False
            if not isinstance(r.get('text'),str) or not isinstance(r.get('speaker'),str):return False
            if any(type(r.get(k)) not in (float,int) or not math.isfinite(r[k]) for k in ['start','end']):return False
            if check_timestamps and not (0<=r['start']<frames/RATE and r['start']<r['end']<=frames/RATE+.05):return False
        return True
    except (ValueError,TypeError,KeyError,OSError,wave.Error):return False

def normalize_tiny_tail(result,path,digest,hotwords):
    """Bound only a final turn's <=200ms end drift; preserve its text and raw time."""
    if not valid(result,path,digest,hotwords,check_timestamps=False):return result
    if valid(result,path,digest,hotwords) or not result['segments']:return result
    duration=pcm(path)[0]/RATE;last=result['segments'][-1]
    if not (0<=last['start']<duration and .05<last['end']-duration<=.200000001):return result
    fixed=copy.deepcopy(result);tail=fixed['segments'][-1];tail['end']=duration
    tail['timestamp_adjustment']=dict(original_start=last['start'],original_end=last['end'],clamped_end=duration,overshoot_seconds=last['end']-duration,policy='final_end_overshoot_at_most_200ms',requires_review=True)
    # An invalid earlier row cannot be hidden by correcting the final row.
    return fixed if valid(fixed,path,digest,hotwords) else result

def validate_recovery(result,path):
    """Bind cached derived rows to complete children, PCM partition and result hashes."""
    if result.get('recovery_policy')!=POLICY:return True
    try:
        path=Path(path);frames,data=pcm(path);cursor=0
        parts=result['recovery_parts']
        if len(parts)!=2:return False
        for n,p in enumerate(parts,1):
            start,end=p['start_frame'],p['end_frame'];child=path.parent/'output-limit-retry'/str(n)/'audio.wav';out=child.parent/'moss.json'
            if type(start) is not int or type(end) is not int or start!=cursor or not start<end<=frames:return False
            cf,cd=pcm(child)
            if cf!=end-start or cd!=data[start*2:end*2] or sha(out)!=p['result_sha256']:return False
            r=json.loads(out.read_text(encoding='utf-8'))
            if not valid(r,child,p['audio_sha256'],result['hotwords_sha256'],True) or not validate_recovery(r,child):return False
            cursor=end
        return cursor==frames
    except (OSError,KeyError,TypeError,ValueError,wave.Error):return False

def transcribe_complete(session,path,digest,check_stop=lambda:None,on_retry=lambda depth:None,depth=0):
    from asr_hotwords import fingerprint
    path=Path(path).resolve();frames,data=pcm(path)
    if sha(path)!=digest:raise ValueError('音频快照已变更，取消重试。')
    hotwords=getattr(session,'hotwords',{}).get('sha256',fingerprint([]));output=path.parent/'moss.json';attempt=path.parent/'moss-attempt.json'
    check_stop();result=None
    for cached in [output,attempt]:
        try:r=json.loads(cached.read_text(encoding='utf-8'))
        except (OSError,ValueError):continue
        normalized=normalize_tiny_tail(r,path,digest,hotwords)
        if valid(normalized,path,digest,hotwords) and validate_recovery(normalized,path):result=normalized;break
        # A source-bound raw attempt with bad model timestamps is useful retry
        # evidence. Repeating the same greedy decode on the same PCM is wasted
        # work; partition it using the existing bounded recovery below.
        if valid(normalized,path,digest,hotwords,check_timestamps=False) and not valid(normalized,path,digest,hotwords) and not normalized.get('recovery_policy'):
            result=normalized;break
    if result is None:
        result=session.transcribe(path,digest);check_stop()
        if not valid(result,path,digest,hotwords,check_timestamps=False):raise ValueError('识别结果来源、时长或格式无效，未采用。')
        write(attempt,result)
        result=normalize_tiny_tail(result,path,digest,hotwords)
    bad_timestamps=not valid(result,path,digest,hotwords)
    if not result['possibly_truncated'] and not bad_timestamps:
        write(output,result);return result
    write(attempt,result)
    if depth>=3 or frames<6*RATE:
        if bad_timestamps:raise RuntimeError('当前片段缩短重试后时间定位仍不合规，原始结果和进度已保留；未发布异常转写。')
        raise RuntimeError('密集语音缩短重试后仍触及输出上限，已保存进度；未发布不完整转写。')
    on_retry(depth+1);check_stop()
    import numpy as np
    audio=np.frombuffer(data,dtype='<i2');middle=frames//2
    low=max(3*RATE,middle-int(.6*RATE));high=min(frames-3*RATE,middle+int(.6*RATE))
    cut=min(range(low,high+1,160),key=lambda c:(float(np.mean(audio[c-800:c+800].astype('float64')**2)),abs(c-middle)))
    parts=[];rows=[]
    for n,(start,end) in enumerate([(0,cut),(cut,frames)],1):
        check_stop();directory=path.parent/'output-limit-retry'/str(n);directory.mkdir(parents=True,exist_ok=True);child=directory/'audio.wav';expected=data[start*2:end*2]
        if child.exists():
            if pcm(child)!=(end-start,expected):raise ValueError('已保存的重试音频与原始切片不一致。')
        else:
            with wave.open(str(child),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE);w.writeframes(expected)
        child_hash=sha(child);r=transcribe_complete(session,child,child_hash,check_stop,on_retry,depth+1)
        for raw in r['segments']:
            row=copy.deepcopy(raw);row.update(start=raw['start']+start/RATE,end=min(raw['end'],(end-start)/RATE)+start/RATE,speaker=f'重试{n}/'+raw['speaker']);rows.append(row)
        parts.append((start,end,r,child_hash,sha(directory/'moss.json')))
    merged=copy.deepcopy(result);merged.update(segments=rows,text='\n'.join(p[2]['text'] for p in parts),possibly_truncated=False,recovery_policy=POLICY,recovery_reason='invalid_timestamps' if bad_timestamps else 'output_limit',recovery_original_generated_tokens=result.get('generated_tokens'),recovery_parts=[dict(start_frame=s,end_frame=e,audio_sha256=h,result_sha256=rh) for s,e,_,h,rh in parts])
    for field in ['total_seconds','load_seconds','inference_seconds','generated_tokens']:merged[field]=result.get(field,0)+sum(p[2].get(field,0) for p in parts)
    merged['inference_rtf']=merged.get('inference_seconds',0)/(frames/RATE)
    check_stop();write(output,merged);return merged
