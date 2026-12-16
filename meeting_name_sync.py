"""Refresh only unnamed speaker prefixes from immutable cached ASR."""
import hashlib,json,os,re,math
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))

def unknown_labels(text):
    return set(m[1].strip() for m in re.finditer(r'^([^\r\n:：]{1,80})[:：]',text,re.M) if m[1].strip().startswith('未确认姓名'))

def apply_names(text,mapping):
    if not isinstance(mapping,dict):raise ValueError('姓名更新映射无效。')
    for old,new in mapping.items():
        if not isinstance(old,str) or not old.startswith('未确认姓名') or not isinstance(new,str) or not 1<=len(new)<=40 or re.search(r'[\r\n:：]',new):raise ValueError('姓名更新映射无效。')
    count=0
    def replace(m):
        nonlocal count
        new=mapping.get(m[1].strip())
        if not new:return m[0]
        count+=1;return new+'：'
    return re.sub(r'^([^\r\n:：]{1,80})[:：]',replace,text,flags=re.M),count

def confirmed_mappings(original,predicted,targets):
    """Every unnamed row in a local label must agree; never relabel known rows."""
    groups={}
    if len(original)!=len(predicted):raise ValueError('姓名匹配片段数量与原转写不一致。')
    for old,new in zip(original,predicted):
        if old['speaker']!=new['speaker'] or old['text']!=new['text'] or any(abs(old[k]-new[k])>1e-6 for k in ['start','end']):raise ValueError('姓名匹配改变了原转写或时间范围，未采用。')
        label='未确认姓名'+old['speaker']
        if label not in targets:continue
        group=groups.setdefault(label,dict(known=set(),names=set(),unresolved=False,unknown_count=0))
        if old.get('name'):group['known'].add(old['name']);continue
        group['unknown_count']+=1
        if new.get('name') and new.get('match',{}).get('accepted'):group['names'].add(new['name'])
        else:group['unresolved']=True
    mapping={};unresolved=[]
    for label,g in groups.items():
        if g['unknown_count'] and not g['unresolved'] and len(g['names'])==1 and g['known']<=g['names']:mapping[label]=next(iter(g['names']))
        elif g['unknown_count']:unresolved.append(label)
    return mapping,unresolved

def file_hash(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def library_token(db):
    p=Path(db);h=hashlib.sha256()
    for suffix in ['', '-wal']:
        f=Path(str(p)+suffix)
        if f.exists():h.update(suffix.encode());h.update(file_hash(f).encode())
    return h.hexdigest()

def match_saved_meeting(identifier,source,output_dir,progress=lambda text:None,threshold=None,margin=None):
    from meeting_history import History,digest
    from voiceprint_core import resolve_candidates,DB
    from run_meeting_names import execute
    from long_meeting import load_task
    from meeting_batch_worker import reusable_moss
    history=History();job=history.folder(identifier);output_dir=Path(output_dir)
    if output_dir.resolve().parent!=(job/'name-sync').resolve() or output_dir.resolve().parent.parent!=job.resolve():raise ValueError('姓名更新输出路径无效。')
    targets=unknown_labels(source)
    if not targets:return dict(record_id=identifier,source_hash=digest(source),mapping={},unresolved=[],asr_reused=True)
    for value,low,high in [(threshold,-1,1),(margin,0,1)]:
        if value is not None and (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high):raise ValueError('姓名匹配参数无效。')
    selected=resolve_candidates(None);library=library_token(DB)
    original=json.loads((job/'named.json').read_text(encoding='utf-8'));original_rows=original['segments'];predicted=[dict(r) for r in original_rows]
    protected={job/'named.json':file_hash(job/'named.json'),job/'audio.wav':file_hash(job/'audio.wav')};work=[]
    if (job/'task.json').exists():
        task=load_task(identifier)
        for index,chunk in enumerate(task['chunks'],1):
            if not any(r.get('chunk')==index and '未确认姓名'+r['speaker'] in targets and not r.get('name') for r in original_rows):continue
            if not reusable_moss(job,chunk):raise ValueError('原转写缓存缺失或已改变，请先恢复原文件；没有自动重新转写。')
            audio=job/chunk['audio'];moss=audio.with_name('moss.json')
            work.append((index,audio,moss,chunk['sha256'],chunk['start']/16000,task['threshold'],task['margin']))
    else:
        request=json.loads((job/'request.json').read_text(encoding='utf-8'));audio=job/'audio.wav';moss=job/'moss.json'
        if Path(request['audio']).resolve()!=audio.resolve() or Path(request['moss_result']).resolve()!=moss.resolve():raise ValueError('原会议录音来源不匹配。')
        work.append((None,audio,moss,request['sha256'],0.,request['threshold'],request['margin']))
    used=[]
    for number,(index,audio,moss,sha,offset,old_threshold,old_margin) in enumerate(work,1):
        progress(f'重新匹配姓名（{number}/{len(work)}段），复用原语音转文字结果。')
        protected[moss]=file_hash(moss)
        cutoff=old_threshold if threshold is None else threshold;gap=old_margin if margin is None else margin
        result=execute(dict(audio=str(audio),sha256=sha,moss_result=str(moss),selected=selected,threshold=cutoff,margin=gap));used.append(dict(threshold=cutoff,margin=gap))
        (output_dir/f'chunk-{index or 1:04d}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        old_indices=[i for i,r in enumerate(original_rows) if index is None or r.get('chunk')==index]
        if len(old_indices)!=len(result['segments']):raise ValueError('缓存片段与会议原始记录不一致。')
        for position,row in zip(old_indices,result['segments']):
            scoped=f'分段{index:04d}/'+row['speaker'] if index is not None else row['speaker']
            predicted[position]=dict(row,start=row['start']+offset,end=row['end']+offset,speaker=scoped)
    if library_token(DB)!=library:raise ValueError('匹配期间人员声纹库发生变化，请重新更新姓名。')
    if any(file_hash(p)!=sha for p,sha in protected.items()):raise ValueError('匹配期间原转写发生变化，未采用姓名更新。')
    mapping,unresolved=confirmed_mappings(original_rows,predicted,targets)
    return dict(record_id=identifier,source_hash=digest(source),mapping=mapping,unresolved=unresolved,asr_reused=True,matched_chunks=len(work),candidate_count=len(selected),matching_settings=used)
