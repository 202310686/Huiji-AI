"""Desktop presentation rules. No model imports or destructive operations."""
from speaker_policy import DEFAULT_THRESHOLD
import json,re
from pathlib import Path
from datetime import datetime
from meeting_history import History,ROOT,TZ
from meeting_labels import short_title

def meeting_title(value):
    value=str(value or '').strip() or '会议 '+datetime.now(TZ).strftime('%m月%d日 %H:%M')
    if len(value)>120 or any(ord(ch)<32 for ch in value):raise ValueError('会议名称最多120字，不能含换行或控制字符。')
    return value

def task_running(job,task):
    if task.get('state')!='running':return False
    if task.get('runner'):
        from fast_local_client import alive
        if not alive(task['runner']):return False
    import msvcrt
    path=Path(job)/'task.lock'
    if not path.exists():return False
    with path.open('r+b') as lock:
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return True
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
    return False

def pending_tasks(root=ROOT):
    root=Path(root).resolve();rows=[]
    if not root.exists():return rows
    states=dict(ready='待处理',running='处理中或待恢复',paused='已暂停',failed='需重试',complete='结果待检查')
    for job in root.iterdir():
        if not job.is_dir() or not re.fullmatch('[0-9a-f]{32}',job.name) or job.resolve().parent!=root or (job/'named.json').exists():continue
        try:
            task=json.loads((job/'task.json').read_text(encoding='utf-8'))
            if task['id']!=job.name:continue
            title=short_title(meeting_title(task.get('title') or '未命名录音'))
            state='处理中' if task_running(job,task) else '已中断，可继续' if task.get('state')=='running' else states.get(task.get('state'),'待检查')
            label=f'{title} · {state} · {task.get("completed",0)}/{len(task["chunks"])}段'
            rows.append(dict(id=job.name,label=label,modified=(job/'task.json').stat().st_mtime))
        except (OSError,ValueError,KeyError,TypeError):continue
    return sorted(rows,key=lambda r:r['modified'],reverse=True)

def attach_title(identifier,root=ROOT):
    history=History(root);task=json.loads((history.folder(identifier)/'task.json').read_text(encoding='utf-8'))
    if not task.get('title'):return
    title=meeting_title(task['title']);record=history.open(identifier)
    if record['revision']==1:history.update(identifier,1,dict(title=title))

def named_events(events,title=None):
    """Persist a title before inference starts; apply it once to new history."""
    from long_meeting import folder,load_task,write_json
    initialized=False
    for event in events:
        values=list(event);identifier=values[0]
        if identifier and title and not initialized:
            task=load_task(identifier);task['title']=title;write_json(folder(identifier)/'task.json',task);initialized=True
        values[1]=values[1].replace('请保存任务ID。','可从未完成会议列表恢复。').replace('请保留任务ID，稍后点击“恢复任务”。','稍后从未完成会议列表继续。').replace('第5页','“会议记录”页面')
        if values[5]:
            try:attach_title(identifier)
            except (ValueError,OSError) as exc:values[1]+=f' 会议已完成，但名称未自动保存：{exc}'
        yield tuple(values)

def create_meeting(title,audio,scope='all',selected=None,threshold=DEFAULT_THRESHOLD,margin=.1):
    from long_meeting_ui import create_task,display
    try:title=meeting_title(title)
    except ValueError as exc:yield display('',str(exc));return
    yield from named_events(create_task(audio,scope,selected,threshold,margin),title)

def resume_meeting(identifier):
    from long_meeting_ui import process_task
    yield from named_events(process_task(identifier))
