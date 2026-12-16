"""Start the task-owned portable CPU service without changing user settings."""
import json, os, subprocess, time
from pathlib import Path
import psutil, requests

ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
from gpu_backend import enabled,base_url,check_health
BASE=base_url() if enabled() else 'http://127.0.0.1:11435'

def local_session():
    session=requests.Session()
    session.trust_env=False
    if enabled():
        from gpu_backend import settings
        session.headers['Authorization']='Bearer '+settings()['token']
    return session

def wait_for_unload(timeout=30):
    started=time.monotonic()
    with local_session() as session:
        while True:
            response=session.get(BASE+'/api/ps',timeout=5)
            response.raise_for_status()
            if not response.json().get('models'):return
            if time.monotonic()-started>=timeout:
                raise RuntimeError('上一模型尚未释放内存，请稍后重试；本次未启动并行推理。')
            time.sleep(.5)

def ensure_server():
    if enabled():check_health();return
    with local_session() as session:
        return _ensure_server(session)

def _ensure_server(session):
    dest=ROOT/'ollama'
    marker=ROOT/'work'/'ollama-server.json'
    exe=(dest/'ollama.exe').resolve()
    try:
        record=json.loads(marker.read_text(encoding='utf-8'))
        proc=psutil.Process(record['pid'])
        if Path(proc.exe()).resolve()==exe and 'serve' in proc.cmdline() and abs(proc.create_time()-record.get('created',0))<0.1:
            session.get(BASE+'/api/version',timeout=3).raise_for_status()
            return
    except (OSError,ValueError,KeyError,psutil.Error,requests.RequestException):pass
    # Never take over an unrelated service that occupies our private port.
    try:
        session.get(BASE+'/api/version',timeout=2)
    except requests.ConnectionError:pass
    else:raise RuntimeError('11435端口已被其他服务占用，请先检查。')
    env=dict(os.environ, OLLAMA_HOST='127.0.0.1:11435',OLLAMA_MODELS=str(dest/'models'),OLLAMA_NO_CLOUD='1',OLLAMA_VULKAN='0',OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',OLLAMA_CONTEXT_LENGTH='4096',OLLAMA_KEEP_ALIVE='0',USERPROFILE=str(dest/'home'),HOME=str(dest/'home'),LOCALAPPDATA=str(dest/'home/AppData/Local'),APPDATA=str(dest/'home/AppData/Roaming'),TEMP=str(dest/'temp'),TMP=str(dest/'temp'))
    with (ROOT/'work'/'ollama-server.log').open('ab') as log:
        child=subprocess.Popen([str(exe),'serve'],env=env,cwd=dest,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    marker.write_text(json.dumps({'pid':child.pid,'created':psutil.Process(child.pid).create_time(),'port':11435}),encoding='utf-8')
    try:
        for _ in range(45):
            if child.poll() is not None:raise RuntimeError('Ollama 启动失败，见 work/ollama-server.log')
            try:
                session.get(BASE+'/api/version',timeout=2).raise_for_status();return
            except requests.RequestException:time.sleep(1)
        raise RuntimeError('Ollama 启动超时')
    except BaseException:
        if child.poll() is None:
            child.terminate();child.wait(timeout=10)
        raise

if __name__=='__main__':
    ensure_server();print('Ollama CPU service ready',flush=True)
