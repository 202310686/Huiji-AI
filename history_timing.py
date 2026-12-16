"""Visible generation times from the current run or saved evidence only."""
import math,json,re,copy
from processing_time import duration

def generation_seconds(metrics):
    if not isinstance(metrics,dict):return None
    timing=metrics.get('timing');timing=timing if isinstance(timing,dict) else {}
    values=[metrics.get('minutes_wall_seconds'),timing.get('minutes_seconds')]
    if 'minutes_sections' in metrics or 'generation_steps' in metrics:values.append(metrics.get('wall_seconds'))
    for value in values:
        if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0:return value
    return None

def attach_time(status,metrics,label='本次',unknown=False):
    timing=metrics.get('timing') if isinstance(metrics,dict) else None
    timing=timing if isinstance(timing,dict) else {}
    speech=valid_seconds(timing.get('transcription_seconds'));seconds=generation_seconds(metrics)
    total=valid_seconds(timing.get('total_seconds'))
    active=unknown or speech is not None or seconds is not None or total is not None
    reused=timing.get('transcription_reused') or (seconds is not None and not timing)
    combined=timing.get('basis')=='original_transcription_plus_latest_minutes'
    if active and '转文字耗时：' not in status:
        note='（原转写，本次复用）' if combined and speech is not None else '（本次复用已有文字）' if reused else ''
        status+='\n'+label+'转文字耗时：'+duration(speech)+note
    if '生成纪要耗时：' not in status:
        if seconds is not None or unknown:status+='\n'+label+'生成纪要耗时：'+duration(seconds)
    if active and '总用时：' not in status:
        if total is None and seconds is not None:total=seconds+(speech or 0)
        note='（原转写＋最近一次纪要）' if combined and speech is not None else '（本次仅生成纪要）' if reused else ''
        status+='\n'+label+'总用时：'+duration(total)+note
    if '生成方式：' not in status:
        method=generation_method(metrics)
        if method or unknown:status+='\n'+label+'生成方式：'+(method or '未记录')
    return status

def valid_seconds(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0 else None

def record_timing(history,record,metrics):
    """Keep original ASR time only when its saved source hash matches exactly."""
    if not isinstance(metrics,dict):return {}
    result=copy.deepcopy(metrics);seconds=generation_seconds(metrics)
    if seconds is None:return result
    timing=metrics.get('timing');timing=timing if isinstance(timing,dict) else {}
    speech=valid_seconds(timing.get('transcription_seconds'))
    if speech is not None and not timing.get('transcription_reused'):return result
    if timing.get('basis')=='original_transcription_plus_latest_minutes':return result
    from meeting_history import digest
    speech=None
    try:
        folder=history.folder(record['id']).resolve();paths=[]
        for path in folder.glob('minutes-evidence-r*.json'):
            match=re.fullmatch(r'minutes-evidence-r(\d+)\.json',path.name)
            if match and path.resolve().parent==folder and int(match[1])<=record.get('revision',10**12):paths.append((int(match[1]),path))
        for _,path in sorted(paths,reverse=True):
            try:
                saved=json.loads(path.read_text(encoding='utf-8'))
                if saved.get('source_hash')!=digest(record['transcript']):continue
                details=saved.get('details');old=details.get('timing') if isinstance(details,dict) else None
                if not isinstance(old,dict):continue
                value=valid_seconds(old.get('transcription_seconds'))
                if value is not None and (not old.get('transcription_reused') or old.get('basis')=='original_transcription_plus_latest_minutes'):
                    speech=value;break
            except (OSError,ValueError,TypeError,AttributeError):continue
    except (OSError,ValueError,KeyError,TypeError):pass
    result['timing']=dict(transcription_seconds=speech,minutes_seconds=seconds,total_seconds=seconds+(speech or 0),transcription_reused=True,basis='original_transcription_plus_latest_minutes' if speech is not None else 'minutes_only_current_run')
    return result

def generation_method(metrics):
    """Use execution evidence first, then the saved run's selection snapshot."""
    if not isinstance(metrics,dict):return ''
    options=metrics.get('processing_options')
    if not isinstance(options,dict):
        regeneration=metrics.get('regeneration')
        options=regeneration.get('processing_options') if isinstance(regeneration,dict) else None
    options=options if isinstance(options,dict) else {}
    devices={'cpu':'Windows本机CPU','Windows CPU':'Windows本机CPU','Windows本机CPU':'Windows本机CPU',
             'cuda-remote':'Linux主机显卡','cuda':'Linux主机显卡','gpu':'Linux主机显卡','Linux GPU':'Linux主机显卡'}
    device=''
    for value in (metrics.get('device'),metrics.get('backend'),options.get('mode')):
        if isinstance(value,str) and value in devices:device=devices[value];break
    model=metrics.get('model')
    if not isinstance(model,str) or not model.strip():model=options.get('model')
    model=model.strip() if isinstance(model,str) else ''
    labels={'qwen3:1.7b':'千问1.7B（原文摘录）','qwen3:4b-instruct-2507-q4_K_M':'千问4B',
            'qwen3:8b-q4_K_M':'千问8B','qwen3:14b':'千问14B'}
    model=labels.get(model,model)
    if not device and not model:return ''
    return (device or '设备未记录')+' · '+(model or '模型未记录')
