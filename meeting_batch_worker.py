"""CPU phases remain serial; LAN GPU ASR can overlap one CPU naming worker."""
import argparse,json,os,sys,time,traceback
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent));sys.path.insert(1,str(ROOT))

def reusable_moss(job,chunk):
    from long_meeting import file_hash
    path=job/chunk['audio'];result_path=path.parent/'moss.json'
    try:
        d=json.loads(result_path.read_text(encoding='utf-8'));seconds=(chunk['end']-chunk['start'])/16000
        if d.get('model')!='moss' or d.get('dtype')!='float32' or d.get('possibly_truncated') or Path(d.get('input','')).resolve()!=path.resolve() or abs(d.get('processed_seconds',-1)-seconds)>.002 or not isinstance(d.get('segments'),list):return False
        from asr_hotwords import checked_snapshot,fingerprint
        hpath=job/'asr-hotwords.json';expected=checked_snapshot(json.loads(hpath.read_text(encoding='utf-8')))['sha256'] if hpath.exists() else fingerprint([])
        if d.get('hotwords_sha256',fingerprint([]))!=expected:return False
        if d.get('audio_sha256',chunk['sha256'])!=chunk['sha256'] or file_hash(path)!=chunk['sha256']:return False
        from moss_retry import validate_recovery
        return validate_recovery(d,path)
    except (ValueError,OSError,TypeError):return False

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--mode',choices=['moss','names'],required=True);parser.add_argument('--job',type=Path,required=True);parser.add_argument('--parent-pid',type=int,required=True);parser.add_argument('--attempt',required=True);args=parser.parse_args()
    from trial_core import watch_parent
    watch_parent(args.parent_pid)
    from long_meeting import load_task,write_json,verified_result,silence_result
    job=args.job.resolve();assert job.parent==(ROOT/'results/meetings').resolve(),'Invalid meeting folder'
    task=load_task(job.name,job.parent);progress=job/'batch-progress.json'
    def stop():
        if (job/'stop.request').exists():raise InterruptedError('已暂停')
    def update(phase,index=0,**fields):write_json(progress,dict(attempt=args.attempt,mode=args.mode,phase=phase,chunk=index,total_chunks=len(task['chunks']),**fields))
    import msvcrt
    with (ROOT/'work/inference.lock').open('a+b') as lock:
        lock.seek(0,2)
        if not lock.tell():lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('已有语音或纪要任务运行，请稍后重试。')
        session=None
        try:
            from minutes_runtime import release_for_speech
            from gpu_backend import enabled
            if not enabled():release_for_speech(force=args.mode=='moss')
            from asr_hotwords import for_job
            hotwords=for_job(job)
            pending=[(i,c) for i,c in enumerate(task['chunks'],1) if verified_result(job,c) is None]
            session=None
            naming_environment=Path(__import__('run_meeting_names').__file__).resolve().parent/'env-qwen'
            if args.mode=='moss' and enabled() and Path(sys.prefix).resolve()==naming_environment.resolve():
                from gpu_speech_pipeline import run
                run(task,job,pending,hotwords,stop,update,reusable_moss)
                update('complete',len(task['chunks']),parallel_names=True)
                return
            for index,chunk in pending:
                stop();directory=(job/chunk['audio']).parent
                silent=silence_result(job,chunk)
                if silent is not None:write_json(job/chunk['output'],silent);continue
                if args.mode=='moss':
                    if reusable_moss(job,chunk):continue
                    if session is None:
                        update('loading',index)
                        from moss_session import MossSession
                        session=MossSession(stop,hotwords_snapshot=hotwords)
                    update('transcribing',index)
                    from moss_retry import transcribe_complete
                    result=transcribe_complete(session,job/chunk['audio'],chunk['sha256'],stop,lambda depth:update('retrying_output_limit',index));stop()
                    write_json(directory/'moss.json',result)
                    if result['possibly_truncated']:raise RuntimeError('分段识别可能被截断，未发布完整会议。')
                else:
                    if not reusable_moss(job,chunk):raise RuntimeError('分段识别结果缺失或来源不一致。')
                    update('naming',index)
                    from run_meeting_names import execute
                    request=dict(audio=str(job/chunk['audio']),sha256=chunk['sha256'],moss_result=str(directory/'moss.json'),selected=task['selected'],threshold=task['threshold'],margin=task['margin'])
                    write_json(directory/'request.json',request);result=execute(request);stop()
                    write_json(job/chunk['output'],result)
                    (job/chunk['output']).with_suffix('.txt').write_text(result['transcript']+'\n\n说明：'+'；'.join(result['warnings']),encoding='utf-8-sig')
            if args.mode=='names':
                stop();update('naming',len(task['chunks']))
                from meeting_speaker_anchors import finish
                finish(job,task,[verified_result(job,c) for c in task['chunks']],stop)
            update('complete',len(task['chunks']))
        finally:
            if args.mode=='moss' and session is not None and getattr(session,'remote',None) is not None:session.remote.close()
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
