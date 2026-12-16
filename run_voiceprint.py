"""Bounded worker, serialized with existing ASR/minutes workers."""
import argparse,json,time,traceback,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--request',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--parent-pid',type=int,required=True)
    args=parser.parse_args()
    from trial_core import watch_parent
    watch_parent(args.parent_pid)
    request=json.loads(args.request.read_text(encoding='utf-8'))
    import msvcrt,psutil
    with open(ROOT/'work/inference.lock','a+b') as lock:
        lock.seek(0,2)
        if not lock.tell():lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('已有语音或纪要任务运行，请完成后再试。')
        try:
            if psutil.virtual_memory().available<2*2**30:raise RuntimeError('可用内存不足2GiB，请关闭不用的软件。')
            started=time.perf_counter()
            from voiceprint_enrollment import execute
            result=execute(request)
            if request['action']=='identify':result['candidate_count']=len(request['selected'])
            result['seconds']=time.perf_counter()-started
            result['peak_process_memory_gib']=getattr(psutil.Process().memory_info(),'peak_wset',0)/2**30
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        finally:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
