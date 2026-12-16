"""Serialized CPU naming refresh; never runs speech recognition."""
import argparse,json,os,sys,time,traceback
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent));sys.path.insert(1,str(ROOT))
def main():
    import msvcrt
    from trial_core import watch_parent
    from meeting_name_sync import match_saved_meeting
    parser=argparse.ArgumentParser();parser.add_argument('--request',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--parent-pid',type=int,required=True);args=parser.parse_args();watch_parent(args.parent_pid)
    request=json.loads(args.request.read_text(encoding='utf-8'));start=time.monotonic()
    with (ROOT/'work/inference.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        try:
            result=match_saved_meeting(request['record_id'],request['source'],args.output.parent,lambda text:print(json.dumps(dict(progress=text),ensure_ascii=False),flush=True),threshold=request.get('threshold'),margin=request.get('margin'))
            result['naming_seconds']=time.monotonic()-start;args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
