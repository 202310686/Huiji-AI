"""One parent-owned serial ASR/diarization/naming cache. No network listener."""
from pathlib import Path
import argparse,json,os,sys,time,traceback

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--parent',type=int,required=True);parser.add_argument('--created',type=float,required=True);parser.add_argument('--runtime',type=Path,required=True);args=parser.parse_args()
    root=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
    sys.path.insert(1,str(root))
    assets=Path(os.environ.get('HUIJI_FAST_ASSETS',root/'models/fast-local'))
    site=Path(os.environ.get('HUIJI_FAST_SITE',root/'desktop/fast-local-site'))
    sys.path.insert(0,str(site))
    from fast_local_client import alive
    from long_meeting import write_json,file_hash
    from trial_core import watch_parent
    watch_parent(args.parent)
    parent=dict(pid=args.parent,created=args.created)
    idle=time.monotonic();engine=None
    import msvcrt
    while alive(parent) and time.monotonic()-idle<600:
        pending=sorted(p for p in args.runtime.glob('*/request.json') if not (p.parent/'done.json').exists())
        for request in pending:
            directory=request.parent
            if (directory/'cancel').exists():write_json(directory/'done.json',dict(error='任务已取消。'));continue
            def progress(message):
                try:
                    write_json(directory/'progress.json',dict(message=message))
                except PermissionError as exc:
                    # Windows may block replacement while the desktop reads this
                    # optional progress snapshot. The transcript still must finish.
                    if exc.winerror not in (5,32,33):
                        raise
            try:
                payload=json.loads(request.read_text(encoding='utf-8'));job=Path(payload['job']).resolve()
                if job.parent!=(root/'results/meetings').resolve():raise ValueError('任务录音目录无效。')
                chunk=payload['chunk'];audio=(job/chunk['audio']).resolve();output=(job/chunk['output']).resolve()
                if not audio.is_relative_to(job/'chunks') or output.parent!=audio.parent or output.name!='named.json':raise ValueError('任务分段路径无效。')
                def stop():
                    if (directory/'cancel').exists() or (job/'stop.request').exists():raise InterruptedError('本机识别已暂停。')
                stop()
                with (root/'work/inference.lock').open('a+b') as lock:
                    lock.seek(0,2)
                    if not lock.tell():lock.write(b'0');lock.flush()
                    lock.seek(0)
                    try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                    except OSError:raise RuntimeError('已有语音或纪要任务运行，请完成或暂停后重试。')
                    try:
                        from minutes_runtime import release_for_speech
                        release_for_speech()
                        reused=engine is not None
                        progress('正在复用已加载模型' if reused else '首次加载本机轻量模型')
                        if engine is None:
                            from fast_local_engine import FastEngine
                            engine=FastEngine(assets)
                        result=engine.transcribe(audio,chunk['sha256'],progress);stop()
                        moss=audio.parent/'moss.json';write_json(moss,result)
                        progress('正在复用声纹模型匹配姓名' if reused else '正在加载声纹模型并匹配姓名')
                        from run_meeting_names import execute
                        named=execute(dict(audio=str(audio),sha256=chunk['sha256'],moss_result=str(moss),selected=payload['selected'],threshold=payload['threshold'],margin=payload['margin']))
                        stop()
                        # Preserve recovery provenance and the engine's timing/warnings.
                        named['fast_asr_seconds']=result['total_seconds'];named['model_reused']=result['model_reused']
                        write_json(output,named)
                        output.with_suffix('.txt').write_text(named['transcript'],encoding='utf-8-sig')
                    finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
                write_json(directory/'done.json',dict(ok=True));idle=time.monotonic()
            except Exception as exc:
                traceback.print_exc();write_json(directory/'done.json',dict(error=f'本机快速识别未完成：{exc}'));idle=time.monotonic()
        time.sleep(.15)

if __name__=='__main__':main()
