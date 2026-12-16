"""Audio-derived duration and explicitly captured microphone clock metadata."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import hashlib,json,math,re,wave

TZ=timezone(timedelta(hours=8))

def seconds(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0

def stamp(value):
    if not seconds(value):return '未明确'
    hours,rest=divmod(int(value),3600);minutes,secs=divmod(rest,60)
    return f'{hours:02d}:{minutes:02d}:{secs:02d}' if hours else f'{minutes:02d}:{secs:02d}'

def read_json(path):
    try:
        value=json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError,TypeError):return {}

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def clock(value):
    try:
        result=datetime.fromisoformat(value)
        return result if result.tzinfo is not None else None
    except (ValueError,TypeError):return None

def audio_info(record,current=None,job=None):
    audio=Path(record['audio']) if record.get('audio') else None
    job=Path(job) if job else audio.parent if audio else None
    original=read_json(job/'named.json') if job else {}
    current=current or original;duration=None;basis='unavailable'
    if audio:
        try:
            with wave.open(str(audio),'rb') as stream:duration=stream.getnframes()/stream.getframerate()
            basis='audio_frames'
        except (OSError,wave.Error,EOFError,ZeroDivisionError):pass
    if not seconds(duration):
        duration=current.get('processed_seconds',original.get('processed_seconds'))
        basis='saved_processed_seconds' if seconds(duration) else 'unavailable'
    if not seconds(duration) and job:
        task=read_json(job/'task.json');frames=task.get('frames')
        if type(frames) is int and frames>=0:duration=frames/16000;basis='saved_audio_frames'
    info=dict(start='未明确',end='未明确',duration=duration if seconds(duration) else None,duration_source=basis,time_source='not_saved')
    if job:
        saved=read_json(job/'recording-info.json');start,end=clock(saved.get('started_at')),clock(saved.get('ended_at'))
        audio_hash=original.get('audio_sha256') or current.get('audio_sha256') or read_json(job/'task.json').get('sha256')
        if saved.get('version')==1 and saved.get('source')=='in_app_microphone' and audio_hash and saved.get('audio_sha256')==audio_hash and start and end and end>=start:
            info.update(start=start.astimezone(TZ).strftime('%Y-%m-%d %H:%M:%S'),end=end.astimezone(TZ).strftime('%Y-%m-%d %H:%M:%S'),time_source='in_app_microphone')
    return info

def time_label(info):
    if info.get('start','未明确')!='未明确' and info.get('end','未明确')!='未明确':
        return info['start']+' ～ '+info['end']
    return '实际录制起止时间未保存'

def range_label(info):
    return '00:00 ～ '+stamp(info['duration']) if seconds(info.get('duration')) else ''

def enrich(minutes,record,current=None,job=None):
    """Update only factual recording lines in the six-section document."""
    if not isinstance(minutes,str) or not re.search(r'^## 一、录音信息\s*$',minutes,re.M):return minutes
    info=audio_info(record,current,job)
    lines={'录音时间':time_label(info),'录音时长':stamp(info.get('duration'))}
    def replace(match):
        part=match[0]
        # Playback offsets never appear in the actual recording-clock field.
        part=re.sub(r'^- 音频(?:范围|播放范围)\s*[:：].*\n?','',part,flags=re.M)
        for key,value in lines.items():
            part=re.sub(r'^- '+key+r'\s*[:：].*$',lambda m:'- '+key+'：'+value,part,flags=re.M)
        if info.get('time_source')=='not_saved' and range_label(info):
            part=re.sub(r'^- 录音时长\s*[:：].*$',lambda m:m[0]+'\n- 音频播放范围：'+range_label(info),part,flags=re.M)
        return part
    return re.sub(r'^## 一、录音信息\s*\n(?:(?!^## ).)*',replace,minutes,count=1,flags=re.M|re.S)

def capture_start(previous):
    previous=previous if isinstance(previous,dict) else {}
    if previous.get('paused') and previous.get('started_at'):
        return dict(previous,paused=False,ended_at=None,path=None,input_sha256=None)
    return dict(started_at=datetime.now(TZ).isoformat(timespec='milliseconds'),paused=False)

def capture_pause(previous):
    return dict(previous or {},paused=True)

def capture_stop(audio,previous):
    if not audio or not isinstance(previous,dict) or not clock(previous.get('started_at')):return {}
    path=Path(audio)
    if not path.is_file():return {}
    return dict(previous,ended_at=datetime.now(TZ).isoformat(timespec='milliseconds'),paused=False,path=str(path.resolve()),input_sha256=sha(path))

def persist_capture(identifier,capture,audio,root=None):
    if not isinstance(capture,dict) or not audio:return False
    source=Path(audio);start,end=clock(capture.get('started_at')),clock(capture.get('ended_at'))
    if not start or not end or end<start or not source.is_file() or capture.get('path')!=str(source.resolve()) or capture.get('input_sha256')!=sha(source):return False
    from long_meeting import ROOT,folder,write_json
    job=folder(identifier,root or ROOT);task=read_json(job/'task.json');duration=task.get('frames',0)/16000
    if not task.get('sha256') or duration>(end-start).total_seconds()+2:return False
    path=job/'recording-info.json'
    if path.exists():return False
    write_json(path,dict(version=1,source='in_app_microphone',started_at=capture['started_at'],ended_at=capture['ended_at'],audio_sha256=task['sha256']))
    return True

def inherit_capture(source,job,task):
    """A reprocessing copy retains clocks only if its exact source is verified."""
    source=Path(source);saved=read_json(source.parent/'recording-info.json')
    start,end=clock(saved.get('started_at')),clock(saved.get('ended_at'))
    if saved.get('version')!=1 or saved.get('source')!='in_app_microphone' or not start or not end or end<start or not saved.get('audio_sha256'):return False
    if saved['audio_sha256']!=sha(source):return False
    from long_meeting import write_json
    write_json(Path(job)/'recording-info.json',dict(saved,audio_sha256=task['sha256']))
    return True

def capture_events(events,capture,audio):
    attached=False
    for event in events:
        if event[0] and not attached:
            # Failure to save optional clocks must not stop the recording flow.
            try:persist_capture(event[0],capture,audio)
            except (OSError,ValueError,TypeError):pass
            attached=True
        yield event

def build_capture(gr,audio):
    state=gr.State({})
    audio.start_recording(capture_start,[state],[state],queue=False,api_name=False)
    audio.pause_recording(capture_pause,[state],[state],queue=False,api_name=False)
    audio.stop_recording(capture_stop,[audio,state],[state],queue=False,api_name=False)
    audio.upload(lambda:{},[],[state],queue=False,api_name=False)
    audio.clear(lambda:{},[],[state],queue=False,api_name=False)
    return state
