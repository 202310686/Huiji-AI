"""Fresh local regeneration with immutable revision baselines for comparison."""
import hashlib,json,re,time
from pathlib import Path
from meeting_history import History,digest,now
from long_meeting import write_json
MODEL='qwen3:8b-q4_K_M'

def reference(record):return record['id']+':'+str(record['revision'])

def pipeline_stamp(root=None):
    root=Path(root or Path(__file__).resolve().parent)
    names=['run_minutes.py','minutes_ui.py','long_meeting.py','meeting_boundaries.py','run_meeting_names.py','meeting_speaker_anchors.py']
    paths=sorted(set(root.glob('minutes*.py'))|{root/n for n in names})
    return hashlib.sha256(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()},sort_keys=True).encode()).hexdigest()

def snapshot(history,ref):
    if not isinstance(ref,str) or not re.fullmatch('[a-f0-9]{32}:[1-9][0-9]*',ref):raise ValueError('请选择有效的纪要版本。')
    identifier,version=ref.split(':');history.folder(identifier)
    with history.connection() as c:r=c.execute('SELECT payload FROM revisions WHERE id=? AND revision=?',(identifier,int(version))).fetchone()
    if not r:raise ValueError('该版本不存在，请刷新版本列表。')
    d=json.loads(r['payload'])
    if d.get('id')!=identifier or d.get('revision')!=int(version):raise ValueError('版本记录来源不符。')
    return d

def origins(history,identifier):
    job=history.folder(identifier);allowed={identifier};baseline=None
    path=job/'regeneration-origin.json'
    if path.is_file():
        try:
            d=json.loads(path.read_text(encoding='utf-8'));base=snapshot(history,d['baseline_ref'])
            if d.get('version')==1 and d.get('target_id')==identifier:allowed.add(base['id']);baseline=reference(base)
        except (OSError,ValueError,KeyError,TypeError):pass
    return allowed,baseline

def versions(history,identifier):
    allowed,origin=origins(history,identifier);current=history.open(identifier);items=[]
    for mid in sorted(allowed):
        with history.connection() as c:rows=c.execute('SELECT payload FROM revisions WHERE id=? ORDER BY revision DESC LIMIT 200',(mid,)).fetchall()
        for row in rows:
            d=json.loads(row['payload'])
            if d.get('minutes','').strip():items.append(d)
    items.sort(key=lambda d:(d['updated'],d['id']==identifier,d['revision']),reverse=True)
    right=reference(current) if current['minutes'].strip() else (reference(items[0]) if items else None)
    recent=history.folder(identifier)/f'regeneration-r{current["revision"]}.json'
    if recent.is_file():
        try:origin=json.loads(recent.read_text(encoding='utf-8'))['baseline_ref']
        except (OSError,ValueError,KeyError,TypeError):pass
    refs={reference(d) for d in items}
    left=origin if origin in refs else next((reference(d) for d in items if reference(d)!=right),right)
    return items,left,right

def minutes_input(history,record):
    """A draft edit may leave older minutes; show their actual saved input."""
    result=dict(record);key=record.get('minutes_hash')
    if not key or key==digest(record['transcript']):return result,False
    with history.connection() as c:rows=c.execute('SELECT payload FROM revisions WHERE id=? AND revision<=? ORDER BY revision DESC',(record['id'],record['revision'])).fetchall()
    for row in rows:
        previous=json.loads(row['payload'])
        if digest(previous['transcript'])==key:
            result['transcript']=previous['transcript'];return result,True
    result['transcript']='未找到这份旧纪要对应的输入文字；当前修订稿不作为它的生成依据。'
    return result,True

def compare(history,identifier,left,right):
    allowed,_=origins(history,identifier);a=snapshot(history,left);b=snapshot(history,right)
    if a['id'] not in allowed or b['id'] not in allowed:raise ValueError('只能对比本场会议及其重新处理前的来源会议。')
    a,a_stale=minutes_input(history,a);b,b_stale=minutes_input(history,b)
    same_source=digest(a['transcript'])==digest(b['transcript']);same_minutes=digest(a['minutes'])==digest(b['minutes'])
    label=('两版使用相同会议文字，可比较纪要整理效果。' if same_source else '两版会议文字不同，对比同时包含转写、认人或文字修订的变化。')
    if a_stale or b_stale:label+=' 部分版本曾修改文字，这里显示的是纪要生成时保存的文字。'
    label+=(' 两版纪要内容相同。' if same_minutes else ' 两版纪要内容有变化。')
    return dict(left=a,right=b,same_source=same_source,same_minutes=same_minutes,description=label)

def _save_run(history,record,before,mode,metrics):
    report=dict(version=1,mode=mode,baseline_ref=reference(before),result_ref=reference(record),created=now(),force_refresh=True,pipeline_sha256=pipeline_stamp(),source_hash=digest(record['transcript']),minutes_hash=digest(record['minutes']),timing=metrics.get('timing'),minutes_seconds=metrics.get('minutes_wall_seconds'))
    from meeting_processing import current
    if current():
        report['processing_options']=dict(current());metrics['processing_options']=dict(current())
    metrics['regeneration']=report
    warning=''
    try:write_json(history.folder(record['id'])/f'regeneration-r{record["revision"]}.json',report)
    except (OSError,ValueError,TypeError) as exc:warning=' 对比标记未写入，历史版本仍保留：'+str(exc)
    from minutes_presentation import save_evidence
    return warning+save_evidence(history,record,metrics)

def regenerate(identifier,title,source,revision,mode='text',model=MODEL,history=None,generate=None,audio_runner=None):
    history=history or History()
    from minutes_ui import generate_minutes
    generate=generate or generate_minutes
    before=None;record=None;started=time.monotonic()
    try:
        before=history.open(identifier);record=before
        if before['revision']!=revision:raise ValueError('记录已更新，请重新打开后再生成，避免覆盖其他修改。')
        if mode not in ['text','audio']:raise ValueError('请选择重新生成的方式。')
        if mode=='text':
            source=str(source or '').strip()
            if source!=before['transcript'] or title!=before['title']:record=history.save_transcript(identifier,title,source,revision)
            expected=record['revision'];last=None
            yield dict(status='正在用当前优化重新生成纪要；原纪要保留，不读取旧生成缓存。',record=record,metrics={},files=[])
            for status,minutes,metrics,files in generate(source,model,force_refresh=True):
                last=(status,minutes,dict(metrics or {}),files)
                yield dict(status=status+'；原纪要仍保留。',record=record,metrics=last[2],files=[])
            if last is None or not last[3] or not last[1].strip() or last[2].get('possibly_truncated'):raise ValueError('新纪要未完成或被截断，原纪要没有被替换。'+(' '+last[0] if last else ''))
            record=history.save_minutes(identifier,last[1],source,expected);metrics=last[2];metrics['regeneration_wall_seconds']=time.monotonic()-started
            warning=_save_run(history,record,before,mode,metrics)
            yield dict(status='新纪要已保存，优化前的纪要保留为版本 '+str(before['revision'])+'，可在下方对比。'+warning,record=record,metrics=metrics,files=history.exports(record))
        else:
            if model not in ['qwen3:14b','qwen3:8b-q4_K_M','qwen3:4b-instruct-2507-q4_K_M','qwen3:1.7b']:raise ValueError('请选择当前设备可用的纪要模型。')
            if not before.get('audio') or not Path(before['audio']).is_file():raise ValueError('原录音不存在，仍可选择“只重新生成纪要”。')
            if audio_runner is None:
                from automatic_minutes import finish_meeting
                from desktop_core import create_meeting
                fresh=lambda text,_:generate(text,model,force_refresh=True)
                events=finish_meeting(create_meeting(before['title'][:105]+' · 优化后重新处理',before['audio'],'all',[],.60,.10),history=history,generate=fresh)
            else:events=audio_runner(before)
            last=None;target=None
            for event in events:
                last=event;target=event[0] or target
                if target and target!=before['id']:
                    from long_meeting import folder
                    path=folder(target,history.root)/'regeneration-origin.json'
                    if not path.exists():write_json(path,dict(version=1,target_id=target,baseline_ref=reference(before),created=now(),mode='audio'))
                yield dict(status='从原录音重新处理（原会议保留）：'+event[1],record=before,metrics=event[7],files=[])
            if last is None or not target or target==before['id'] or not last[5] or not last[6].strip() or last[7].get('possibly_truncated'):raise ValueError('原录音重新处理尚未完成，旧会议及旧纪要保留；可到会议列表查看新任务。')
            record=history.open(target)
            if not record['minutes'].strip() or record['minutes_stale']:raise ValueError('新纪要未完整保存，旧会议保留。')
            metrics=dict(last[7]);warning=_save_run(history,record,before,mode,metrics)
            yield dict(status='已按当前优化重新处理原录音，并另存一场会议。原会议及旧纪要保留，下方可直接对比。'+warning,record=record,metrics=metrics,files=history.exports(record))
    except Exception as exc:
        if record is not None:
            try:record=history.open(record['id'])
            except Exception:pass
        yield dict(status='重新生成未完成：'+str(exc),record=record,metrics={},files=[])
