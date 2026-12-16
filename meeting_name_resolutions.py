"""Versioned, source-bound name corrections; original recognition is immutable."""
import copy,hashlib,json,re
from pathlib import Path

def digest(value):return hashlib.sha256(value.encode('utf-8')).hexdigest()
def prefix_hash(source):
    prefixes=[m[1].strip() for m in re.finditer(r'^([^\r\n:：]{1,80})[:：]',source,re.M)]
    return digest(json.dumps(prefixes,ensure_ascii=False))
def named_hash(job):return hashlib.sha256((job/'named.json').read_bytes()).hexdigest()

def load_resolutions(history,record):
    job=history.folder(record['id']);paths=[]
    for path in job.glob('name-resolutions-r*.json'):
        match=re.fullmatch(r'name-resolutions-r(\d+)\.json',path.name)
        if match and int(match[1])<=record['revision'] and path.resolve().parent==job.resolve():paths.append((int(match[1]),path))
    for _,path in sorted(paths,reverse=True):
        try:
            d=json.loads(path.read_text(encoding='utf-8'))
            if d.get('version')==1 and d.get('record_id')==record['id'] and d.get('prefix_hash')==prefix_hash(record['transcript']) and d.get('original_named_sha256')==named_hash(job):return d.get('segments',{})
        except (OSError,ValueError,TypeError):continue
    # Compatibility with manual corrections made before resolution snapshots.
    from minutes_presentation import load_evidence
    confirmation=load_evidence(history,record).get('name_sync',{}).get('manual_confirmation',{})
    if confirmation.get('previous_label') and confirmation.get('confirmed_name'):
        original=json.loads((job/'named.json').read_text(encoding='utf-8'))
        return {str(i):dict(name=confirmation['confirmed_name'],method='manual') for i,row in enumerate(original.get('segments',[])) if (row.get('name') or '未确认姓名'+row['speaker'])==confirmation['previous_label']}
    return {}

def save_resolutions(history,before,after,mapping,method):
    try:
        if before['id']!=after['id'] or method not in ['manual','voiceprint']:raise ValueError('姓名修订来源无效。')
        if any(not isinstance(v,str) or not 1<=len(v)<=40 or re.search(r'[\r\n:：]',v) for v in mapping.values()):raise ValueError('姓名修订格式无效。')
        job=history.folder(after['id']);original=json.loads((job/'named.json').read_text(encoding='utf-8'));resolved=copy.deepcopy(load_resolutions(history,before))
        for i,row in enumerate(original.get('segments',[])):
            current=resolved.get(str(i),{}).get('name') or row.get('name') or '未确认姓名'+row['speaker']
            if current in mapping:resolved[str(i)]=dict(name=mapping[current],method=method,start=row['start'],end=row['end'],speaker=row['speaker'])
        from long_meeting import write_json
        write_json(job/f'name-resolutions-r{after["revision"]}.json',dict(version=1,record_id=after['id'],prefix_hash=prefix_hash(after['transcript']),source_hash=digest(after['transcript']),original_named_sha256=named_hash(job),segments=resolved))
        return ''
    except (OSError,ValueError,TypeError) as exc:return ' 姓名已保存在文字稿，但时间戳姓名修订未归档：'+str(exc)

def current_result(history,record,original=None):
    job=history.folder(record['id']);original=original or json.loads((job/'named.json').read_text(encoding='utf-8'));resolved=load_resolutions(history,record)
    if not resolved:return original
    result=copy.deepcopy(original)
    for i,row in enumerate(result.get('segments',[])):
        entry=resolved.get(str(i),{});name=entry.get('name');method=entry.get('method')
        comparison=entry.get('match',{})
        if method=='voiceprint' and not name and not row.get('name') and isinstance(comparison,dict) and comparison.get('accepted') is False and comparison.get('attempted') is True:
            row.update(reason=str(comparison.get('reason') or '声纹已比对，尚未确认姓名'),match=copy.deepcopy(comparison))
            continue
        if not isinstance(name,str) or not 1<=len(name)<=40 or re.search(r'[\r\n:：]',name) or method not in ['manual','voiceprint']:continue
        row.update(name=name,reason=('人工确认姓名：' if method=='manual' else '重新声纹匹配确认：')+name,match=dict(accepted=method=='voiceprint',manual_confirmation=method=='manual',scores=[]),name_resolution=method)
    from meeting_core import render_transcript
    result['transcript']=render_transcript(result['segments']);result['minutes_source']=record['transcript'];result['names_revised']=True
    return result

def display_result(identifier,result):
    """Completed task views use the same names as the versioned archive."""
    try:
        from meeting_history import History
        history=History();job=history.folder(identifier)
        if not any(job.glob('name-resolutions-r*.json')):
            record=history.open(identifier)
            if not load_resolutions(history,record):return result
        else:record=history.open(identifier)
        return current_result(history,record,result)
    except (OSError,ValueError,KeyError,TypeError):return result
