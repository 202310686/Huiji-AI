"""Prepare the selected CPU minutes model before generation, without inference."""
import json,os,time
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
MODELS={'qwen3:4b-instruct-2507-q4_K_M':4.2,'qwen3:8b-q4_K_M':7.0}
def initial_selection(default_mode,default_model):
    from meeting_processing import SUPPORTED
    try:
        saved=json.loads((ROOT/'work/minutes-selection.json').read_text(encoding='utf-8'))
        mode,model=saved['mode'],saved['model']
        if mode in SUPPORTED and model in SUPPORTED[mode]:return mode,model
    except (OSError,ValueError,KeyError,TypeError):pass
    return default_mode,default_model

def remember_selection(mode,model):
    from meeting_processing import SUPPORTED
    if mode not in SUPPORTED or model not in SUPPORTED[mode]:return
    from uuid import uuid4
    path=ROOT/'work/minutes-selection.json';temporary=path.with_suffix('.'+uuid4().hex+'.tmp')
    try:
        path.parent.mkdir(exist_ok=True)
        temporary.write_text(json.dumps(dict(mode=mode,model=model),ensure_ascii=False),encoding='utf-8')
        temporary.replace(path)
    except OSError:pass
    finally:
        try:temporary.unlink(missing_ok=True)
        except OSError:pass

def preload_plan(model,models,free_gib):
    if model not in MODELS:return 'unsupported'
    if models:
        same=len(models)==1 and (models[0].get('name')==model or models[0].get('model')==model)
        if not same or models[0].get('context_length')!=8192:return 'other_model'
        return 'ready' if free_gib>=1.5 else 'low_memory'
    return 'load' if free_gib>=MODELS[model] else 'low_memory'

def preload_payload(model):
    if model not in MODELS:raise ValueError('该模型不使用固定上下文预加载。')
    return dict(model=model,messages=[],stream=False,keep_alive='10m',
                options=dict(num_ctx=8192,num_thread=4,num_gpu=0))

def resident_for_minutes(model):
    """Read-only hint; generation checks again while owning inference.lock."""
    import msvcrt,psutil
    from minutes_runtime import _owned_cpu_server,_session,_models
    if model not in MODELS or not _owned_cpu_server():return False
    try:
        with (ROOT/'work/inference.lock').open('a+b') as lock:
            lock.seek(0)
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:return False
            try:
                with _session() as session:models=_models(session)
                return preload_plan(model,models,psutil.virtual_memory().available/2**30)=='ready'
            finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
    except Exception:return False

def preload_locked(model,parent_pid):
    """Caller owns inference.lock. Never replace an already loaded model."""
    import psutil
    from ollama_server import ensure_server
    from meeting_processing import installed_models
    from minutes_runtime import _owned_cpu_server,_session,_models,_release,start_idle_watch
    if model not in installed_models('cpu'):return dict(status='unavailable')
    owner=psutil.Process(parent_pid)
    ensure_server()
    if not _owned_cpu_server():raise RuntimeError('无法确认本程序的CPU模型服务。')
    loaded_here=False;retained=False;started=time.monotonic()
    with _session() as session:
        models=_models(session)
        plan=preload_plan(model,models,psutil.virtual_memory().available/2**30)
        if plan not in ('load','ready'):return dict(status=plan)
        try:
            if plan=='load':
                loaded_here=True
                response=session.post('http://127.0.0.1:11435/api/chat',json=preload_payload(model),timeout=(5,120))
                response.raise_for_status();reply=response.json()
                if reply.get('error') or not reply.get('done'):raise RuntimeError(reply.get('error') or '模型未准备完成。')
            models=_models(session)
            if preload_plan(model,models,psutil.virtual_memory().available/2**30)!='ready':return dict(status='low_memory')
            if not owner.is_running():raise RuntimeError('操作窗口已退出，释放预加载模型。')
            retained=start_idle_watch(parent_pid,model)
            if not retained:raise RuntimeError('操作窗口已退出，未保留预加载模型。')
            return dict(status='ready',model=model,context_length=8192,reused=plan=='ready',seconds=time.monotonic()-started)
        finally:
            if loaded_here and not retained:
                own=[m for m in _models(session) if m.get('name')==model or m.get('model')==model]
                if own:_release(session,own)

def worker(model,parent_pid):
    import msvcrt,psutil
    from meeting_processing import selected
    # A queued event can outlive its page, but never its owning UI process.
    if not psutil.pid_exists(parent_pid):return dict(status='parent_exited')
    (ROOT/'work').mkdir(exist_ok=True)
    with (ROOT/'work/inference.lock').open('a+b') as lock:
        lock.seek(0,2)
        if not lock.tell():lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return dict(status='busy')
        try:
            with selected(dict(mode='cpu',model=model)):return preload_locked(model,parent_pid)
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

def prepare_model(mode,model):
    """Gradio serial-queue callback. Only this worker's CPU service is touched."""
    if mode!='cpu':yield '使用Linux显卡，未预加载Windows模型。';return
    if model not in MODELS:yield '此模型按当前文字准备；生成后仍会自动复用。';return
    if resident_for_minutes(model):
        yield '所选模型已准备好，生成时可直接使用；空闲10分钟或内存不足时自动释放。';return
    import subprocess
    from uuid import uuid4
    path=ROOT/'work'/('minutes-preload-'+uuid4().hex+'.log')
    process=None;started=time.monotonic()
    yield '正在后台准备所选模型；可继续查看会议，点击生成后会接着使用。'
    try:
        with path.open('w',encoding='utf-8') as log:
            process=subprocess.Popen([str(ROOT/'env-qwen/Scripts/python.exe'),'-u',str(Path(__file__).resolve()),'--model',model,'--parent',str(os.getpid())],cwd=ROOT,
                env=dict(os.environ,ASR_APP_ROOT=str(ROOT),HUIJI_COMPUTE_MODE='cpu',PYTHONUTF8='1',PYTHONIOENCODING='utf-8'),
                stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            while process.poll() is None:
                if time.monotonic()-started>150:raise RuntimeError('预加载超时')
                yield f'后台准备模型中，已用{int(time.monotonic()-started)}秒；生成任务会等待准备完成。'
                time.sleep(1)
        rows=path.read_text(encoding='utf-8',errors='replace').splitlines()
        result=json.loads(rows[-1])
        if process.returncode or result.get('status')=='error':raise RuntimeError(result.get('message','预加载未完成'))
        status=result['status']
        if status=='ready':yield '所选模型已准备好，生成时可直接使用；空闲10分钟或内存不足时自动释放。'
        elif status=='busy':yield '正在处理其他任务，本次跳过预加载；生成时会正常准备。'
        elif status=='low_memory':yield '当前内存余量不足，未保留预加载；生成时会重新检查。'
        elif status=='other_model':yield '内存中已有其他模型，未替换；点击生成时再切换。'
        else:yield '本次未预加载；点击生成时会正常准备模型。'
    except Exception as exc:yield '预加载未完成：'+str(exc)+'。仍可正常点击生成。'
    finally:
        if process is not None and process.poll() is None:
            from trial_core import stop_process_tree
            stop_process_tree(process)

def bind_preload(gr,mode,model):
    status=gr.Markdown('选择本机模型后会提前准备，减少点击生成后的等待。')
    options=dict(fn=prepare_model,inputs=[mode,model],outputs=[status],concurrency_id='voiceprint',concurrency_limit=1,api_name=False,show_progress='hidden')
    # Hydration/refresh updates both dropdowns programmatically. Only explicit
    # input should schedule another preparation, not every value update.
    model.input(**options,trigger_mode='always_last')
    model.input(remember_selection,[mode,model],[],queue=False,api_name=False)
    return status

def prepare_chosen_model(mode,model):
    remember_selection(mode,model)
    yield from prepare_model(mode,model)

def refresh_selection():
    """Hydrate each client from current preferences before its startup load."""
    import gradio as gr
    from gpu_backend import settings
    from minutes_models import default_model
    from meeting_processing import initial_view
    mode,model=initial_selection(settings()['mode'],default_model())
    choice,note=initial_view(mode,model)
    return gr.update(value=mode),choice,note,gr.update(value=mode),choice,note

def bind_startup(demo,history_controls,minutes_controls):
    demo.load(refresh_selection,[],list(history_controls)+list(minutes_controls),queue=False,api_name=False,show_progress='hidden')

if __name__=='__main__':
    import argparse,sys
    sys.path.insert(1,str(ROOT))
    parser=argparse.ArgumentParser();parser.add_argument('--model',required=True);parser.add_argument('--parent',type=int,required=True);args=parser.parse_args()
    try:result=worker(args.model,args.parent)
    except Exception as exc:result=dict(status='error',message=str(exc))
    print(json.dumps(result,ensure_ascii=False),flush=True)
