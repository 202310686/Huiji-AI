"""Exact-input cache for checked summaries; lives only on the original host."""
import copy,hashlib,json
from pathlib import Path

def model_digest(session,base,model):
    try:
        response=session.get(base+'/api/tags',timeout=5);response.raise_for_status()
        return next((m.get('digest') for m in response.json().get('models',[]) if m.get('name')==model or m.get('model')==model),None)
    except Exception:return None

def cache_key(root,payload,digest):
    if not digest:return None
    root=Path(root)
    paths=sorted(set(root.glob('minutes*.py'))|set((root/'templates').glob('*.json'))|{root/'run_minutes.py',root/'ollama_server.py',root/'gpu-backend.json'})
    pipeline={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}
    signature=dict(version=1,model_digest=digest,pipeline=pipeline,request=payload)
    return hashlib.sha256(json.dumps(signature,sort_keys=True,ensure_ascii=False).encode('utf-8')).hexdigest()

def eligible(result):
    return (isinstance(result,dict) and not result.get('possibly_truncated') and isinstance(result.get('minutes'),str) and bool(result['minutes'].strip())
            and result.get('semantic_summary',{}).get('status') in ['applied','skipped_change_audit'])

def load_result(root,key,source):
    if not key:return None
    try:
        envelope=json.loads((Path(root)/'results/minutes-cache'/f'{key}.json').read_text(encoding='utf-8'))
        result=envelope['result'];encoded=json.dumps(result,sort_keys=True,ensure_ascii=False).encode('utf-8')
        if envelope.get('key')!=key or envelope.get('digest')!=hashlib.sha256(encoded).hexdigest():return None
        if result.get('source_text')!=source.strip() or not eligible(result):return None
        return copy.deepcopy(result)
    except (OSError,ValueError,KeyError,TypeError):return None

def save_result(root,key,result):
    if not key or not eligible(result):return False
    try:
        directory=Path(root)/'results/minutes-cache';directory.mkdir(exist_ok=True,parents=True)
        digest=hashlib.sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode('utf-8')).hexdigest()
        target=directory/f'{key}.json';temp=target.with_suffix('.json.tmp')
        temp.write_text(json.dumps(dict(key=key,digest=digest,result=result),ensure_ascii=False),encoding='utf-8');temp.replace(target)
        return True
    except (OSError,ValueError,TypeError):return False

def load_facts(root,key,source):
    if not key:return None
    try:
        envelope=json.loads((Path(root)/'results/minutes-cache'/f'{key}-facts.json').read_text(encoding='utf-8'))
        record=envelope['record'];encoded=json.dumps(record,sort_keys=True,ensure_ascii=False).encode('utf-8')
        if envelope.get('digest')!=hashlib.sha256(encoded).hexdigest() or record.get('source_hash')!=hashlib.sha256(source.encode('utf-8')).hexdigest():return None
        if not isinstance(record.get('content'),str) or not isinstance(record.get('final'),dict):return None
        return record
    except (OSError,ValueError,KeyError,TypeError):return None

def save_facts(root,key,source,content,final,checked):
    if not key or checked.get('possibly_truncated') or not final.get('done') or final.get('done_reason')=='length':return False
    try:
        directory=Path(root)/'results/minutes-cache';directory.mkdir(exist_ok=True,parents=True)
        record=dict(source_hash=hashlib.sha256(source.encode('utf-8')).hexdigest(),content=content,final=final)
        digest=hashlib.sha256(json.dumps(record,sort_keys=True,ensure_ascii=False).encode('utf-8')).hexdigest()
        target=directory/f'{key}-facts.json';temp=target.with_suffix('.json.tmp')
        temp.write_text(json.dumps(dict(digest=digest,record=record),ensure_ascii=False),encoding='utf-8');temp.replace(target);return True
    except (OSError,ValueError,TypeError):return False
