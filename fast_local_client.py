"""Desktop-session worker reuse with explicit progress, cancellation and liveness."""
from pathlib import Path
import json,os,subprocess,sys,threading,time
from uuid import uuid4
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
_LOCK=threading.Lock()

def alive(record):
    import psutil
    try:
        p=psutil.Process(int(record['pid']))
        return abs(p.create_time()-float(record['created']))<.01 and p.is_running()
    except (psutil.Error,ValueError,TypeError,KeyError):return False

def release_idle_worker():
    """Free only our session's cached models after all requests have completed."""
    import psutil
    from trial_core import stop_process_tree
    with _LOCK:
        parent=psutil.Process()
        runtime=ROOT/'work/fast-local-runtime'/f'{parent.pid}-{int(parent.create_time()*100)}'
        try:record=json.loads((runtime/'worker.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):return False
        if not alive(record) or any(not (p.parent/'done.json').exists() for p in runtime.glob('*/request.json')):return False
        try:stop_process_tree(psutil.Process(record['pid']))
        except psutil.NoSuchProcess:return False
        return True

def run_chunk(task,chunk,job):
    from long_meeting import write_json
    import psutil
    if not _LOCK.acquire(blocking=False):raise RuntimeError('本机快速转写正在处理另一条录音，请稍后再试。')
    try:
        parent=psutil.Process();runtime=ROOT/'work/fast-local-runtime'/f'{parent.pid}-{int(parent.create_time()*100)}'
        runtime.mkdir(parents=True,exist_ok=True);state_path=runtime/'worker.json'
        try:record=json.loads(state_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):record={}
        if not alive(record):
            python=ROOT/'env-qwen/Scripts/python.exe'
            script=Path(__file__).with_name('fast_local_service.py')
            with (runtime/'worker.log').open('a',encoding='utf-8') as log:
                process=subprocess.Popen([str(python),'-u',str(script),'--parent',str(parent.pid),'--created',str(parent.create_time()),'--runtime',str(runtime)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8'))
            child=psutil.Process(process.pid);record=dict(pid=child.pid,created=child.create_time())
            write_json(state_path,record)
        request_dir=runtime/uuid4().hex;request_dir.mkdir()
        payload=dict(job=str(Path(job).resolve()),chunk=chunk,selected=task['selected'],threshold=task['threshold'],margin=task['margin'])
        write_json(request_dir/'request.json',payload)
        started=time.monotonic();last=None;last_emitted=-5
        try:
            while True:
                if (Path(job)/'stop.request').exists():
                    (request_dir/'cancel').touch()
                    raise InterruptedError('已暂停本机转写；录音和已完成分段已保留。')
                if (request_dir/'done.json').exists():
                    result=json.loads((request_dir/'done.json').read_text(encoding='utf-8'))
                    if result.get('error'):raise RuntimeError(result['error'])
                    return
                if not alive(record):raise RuntimeError('本机识别进程已中断；录音已保留，请点击继续或重试。')
                if time.monotonic()-started>180:
                    (request_dir/'cancel').touch();raise RuntimeError('本机识别超过180秒，已停止；录音已保留，可重试或使用原版/GPU模式。')
                try:message=json.loads((request_dir/'progress.json').read_text(encoding='utf-8'))['message']
                except (OSError,ValueError,KeyError):message='正在启动本机快速识别进程'
                elapsed=time.monotonic()-started
                if message!=last or elapsed-last_emitted>=5:
                    yield message+f'，已等待{int(elapsed)}秒。';last=message;last_emitted=elapsed
                time.sleep(.25)
        finally:
            if not (request_dir/'done.json').exists():
                (request_dir/'cancel').touch()
                if alive(record):
                    from trial_core import stop_process_tree
                    stop_process_tree(psutil.Process(record['pid']))
    finally:_LOCK.release()
