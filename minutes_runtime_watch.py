"""Release this session's idle CPU model on low RAM or UI exit."""
import argparse,os,sys,time
from pathlib import Path
root=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent));sys.path.insert(1,str(root))

def main():
    import psutil,msvcrt
    from minutes_runtime import ROOT,_owned_cpu_server,_session,_models,_release,idle_action
    parser=argparse.ArgumentParser();parser.add_argument('--parent',type=int,required=True);parser.add_argument('--created',type=float,required=True);parser.add_argument('--model',required=True);args=parser.parse_args()
    parent_dead_since=None
    while _owned_cpu_server():
        try:parent=psutil.Process(args.parent);alive=abs(parent.create_time()-args.created)<.01 and parent.is_running()
        except psutil.Error:alive=False
        if not alive:
            parent_dead_since=parent_dead_since or time.monotonic()
            if time.monotonic()-parent_dead_since>30:return
        with _session() as client:
            models=[m for m in _models(client) if m.get('name')==args.model or m.get('model')==args.model]
        action=idle_action(bool(models),psutil.virtual_memory().available/2**30,alive)
        if action=='exit':return
        if action=='release':
            with (ROOT/'work/inference.lock').open('a+b') as lock:
                lock.seek(0)
                try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                except OSError:time.sleep(2);continue
                try:
                    with _session() as client:
                        models=[m for m in _models(client) if m.get('name')==args.model or m.get('model')==args.model]
                        if models:_release(client,models)
                    return
                finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
        time.sleep(2)

if __name__=='__main__':main()
