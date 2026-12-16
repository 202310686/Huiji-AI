"""Bounded CPU model reuse. Call mutation helpers only while owning inference.lock."""
import copy,json,os,time
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
CPU_BASE='http://127.0.0.1:11435'
KEEP_ALIVE='10m'

def right_size(payload,cpu):
    result=copy.deepcopy(payload)
    # Larger models have several dynamically constructed stages. Keep their
    # established budgets; shrinking each stage could trigger repeated reloads.
    if not cpu or result.get('model')!='qwen3:1.7b':return result
    options=result['options'];original=options.get('num_ctx',8192)
    # UTF-8 byte count conservatively bounds byte-tokenized prompt tokens.
    # Include JSON schema, output reserve and chat-template overhead.
    prompt=json.dumps(result.get('messages',[]),ensure_ascii=False,separators=(',',':'))
    schema=json.dumps(result.get('format',{}),ensure_ascii=False,separators=(',',':'))
    needed=len(prompt.encode('utf-8'))+len(schema.encode('utf-8'))+options.get('num_predict',768)+512
    options['num_ctx']=next((size for size in (2048,4096,8192) if needed<=size<=original),original)
    return result

def model_plan(models,model,context,free_gib):
    if not models:return 'cold'
    same=len(models)==1 and (models[0].get('name')==model or models[0].get('model')==model)
    same=same and models[0].get('context_length')==context
    return 'reuse' if same and free_gib>=1.0 else 'release'

def retain_after_success(success,free_gib):return bool(success and free_gib>=1.5)

def idle_action(has_model,free_gib,parent_alive):
    if not has_model:return 'exit'
    return 'release' if not parent_alive or free_gib<1.5 else 'keep'

def start_idle_watch(parent_pid,model):
    """An idle watcher owns no model and never interrupts a locked inference."""
    import psutil,subprocess,hashlib
    from long_meeting import write_json
    try:
        parent=psutil.Process(parent_pid);created=parent.create_time()
        key=f'{parent_pid}-{int(created*100)}-'+hashlib.sha256(model.encode()).hexdigest()[:12]
        directory=ROOT/'work/minutes-runtime-watch';directory.mkdir(parents=True,exist_ok=True)
        marker=directory/(key+'.json')
        try:
            record=json.loads(marker.read_text(encoding='utf-8'));process=psutil.Process(record['pid'])
            if abs(process.create_time()-record['created'])<.01 and process.is_running():return True
        except (OSError,ValueError,KeyError,psutil.Error):pass
        script=Path(__file__).with_name('minutes_runtime_watch.py')
        with (directory/'watch.log').open('a',encoding='utf-8') as log:
            child=subprocess.Popen([str(ROOT/'env-qwen/Scripts/python.exe'),'-u',str(script),'--parent',str(parent_pid),'--created',str(created),'--model',model],cwd=ROOT,env=dict(os.environ,ASR_APP_ROOT=str(ROOT),HUIJI_COMPUTE_MODE='cpu',PYTHONUTF8='1'),stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        process=psutil.Process(child.pid);write_json(marker,dict(pid=child.pid,created=process.create_time()))
        return True
    except (OSError,ValueError,psutil.Error):return False

def _owned_cpu_server():
    import psutil
    try:
        record=json.loads((ROOT/'work/ollama-server.json').read_text(encoding='utf-8'))
        process=psutil.Process(record['pid'])
        return (Path(process.exe()).resolve()==(ROOT/'ollama/ollama.exe').resolve()
                and abs(process.create_time()-record['created'])<.1 and 'serve' in process.cmdline())
    except (OSError,ValueError,KeyError,TypeError,psutil.Error):return False

def _session():
    import requests
    session=requests.Session();session.trust_env=False
    return session

def _models(session):
    response=session.get(CPU_BASE+'/api/ps',timeout=(2,5));response.raise_for_status()
    return response.json().get('models',[])

def _release(session,models):
    for item in models:
        name=item.get('name') or item.get('model')
        if not name:raise RuntimeError('无法确认已加载模型，未发送卸载请求。')
        response=session.post(CPU_BASE+'/api/chat',json=dict(model=name,messages=[],keep_alive=0),timeout=(5,30));response.raise_for_status()
    deadline=time.monotonic()+30
    while _models(session):
        if time.monotonic()>deadline:raise RuntimeError('纪要模型尚未释放内存，请稍后重试。')
        time.sleep(.25)

def prepare_cpu_model(payload):
    import psutil
    if not _owned_cpu_server():raise RuntimeError('无法确认本程序的本机模型服务，未操作其他服务。')
    with _session() as session:
        models=_models(session)
        plan=model_plan(models,payload['model'],payload['options']['num_ctx'],psutil.virtual_memory().available/2**30)
        if plan=='release':_release(session,models)
    return plan=='reuse'

def release_cpu_models():
    if not _owned_cpu_server():return False
    with _session() as session:
        models=_models(session)
        if models:_release(session,models)
    return bool(models)

def release_for_speech(force=False):
    """Caller owns inference.lock. Fast speech can coexist when RAM permits."""
    import psutil
    if force or psutil.virtual_memory().available/2**30<3.0:
        return release_cpu_models()
    return False

def release_before_memory_check():
    """Preflight callers acquire the lock; workers already holding it skip this."""
    if not _owned_cpu_server():return
    import msvcrt
    with (ROOT/'work/inference.lock').open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return
        try:release_cpu_models()
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
