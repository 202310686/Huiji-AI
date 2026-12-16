"""One GPU worker owns a long meeting; release the model on every normal exit."""
from pathlib import Path
import argparse,json,os,sys,time,traceback
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent));sys.path.insert(1,str(ROOT))
def main():
    import msvcrt
    from trial_core import watch_parent
    from gpu_backend import enabled
    from ollama_server import ensure_server,local_session,BASE,wait_for_unload
    from minutes_failures import StageJournal
    from run_minutes import chat_completion
    from long_gpu_minutes import generate,MODEL,bounded
    p=argparse.ArgumentParser();p.add_argument('--text-file',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--parent-pid',type=int);p.add_argument('--model',default=MODEL);p.add_argument('--resume-paused',action='store_true');args,_=p.parse_known_args()
    if args.model!=MODEL or not enabled():raise ValueError('长会议显卡流水线仅用于已配置的千问8B显卡模式。')
    if args.parent_pid:watch_parent(args.parent_pid)
    source=args.text_file.read_text(encoding='utf-8');started=time.monotonic();last_call=started;limit=min(2400,max(600,240+len(source)/2600*90))
    runtime=dict(actual_model_calls=0,model_load_seconds=0.,prompt_seconds=0.,output_seconds=0.)
    def progress(message):print(json.dumps(dict(partial=message),ensure_ascii=False),flush=True)
    def invoke(payload,unused,stage):
        if time.monotonic()-started>limit:raise RuntimeError('整场处理超过允许时间，已保留完成步骤。')
        # Each request has its own existing 9-minute ceiling; whole run is also bounded.
        raw,final=chat_completion(bounded(payload),time.monotonic(),stage)
        runtime['actual_model_calls']+=1
        for target,key in [('model_load_seconds','load_duration'),('prompt_seconds','prompt_eval_duration'),('output_seconds','eval_duration')]:runtime[target]+=(final.get(key,0) or 0)/1e9
        return raw,final
    journal=StageJournal(args.output,invoke,resume=args.resume_paused)
    with (ROOT/'work/inference.lock').open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('另一个任务正在运行，请稍后重试。')
        ready=False
        try:
            ensure_server();wait_for_unload();ready=True
            from minutes_skill import bind_profile
            skill=bind_profile(args.model,ROOT,enterprise=True)
            result=generate(source,args.model,lambda payload:journal(payload,started,'长会议依据提取与整场核验'),progress)
            result.update(generation_steps=journal.steps,wall_seconds=time.monotonic()-started,minutes_wall_seconds=time.monotonic()-started,device='cuda-remote',backend='Linux GPU',force_refreshed=True,cached_result=False,cached_fact_result=False,model_retained=False,context_length=32768)
            result['long_processing']['runtime']=runtime
            if skill:result['minutes_skill']=dict(skill,applied=True)
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');args.output.with_suffix('.txt').write_text(result['minutes'],encoding='utf-8-sig')
            print(json.dumps(dict(complete=True,seconds=result['wall_seconds'],model_calls=len(journal.steps),long_pipeline=True)),flush=True)
        except BaseException as exc:journal.error(exc);raise
        finally:
            try:
                if ready:
                    with local_session() as s:s.post(BASE+'/api/chat',json=dict(model=args.model,messages=[],keep_alive=0),timeout=(5,30)).raise_for_status()
                    wait_for_unload()
            finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
