"""Serialized, pausable composition of an existing source-bound result."""
from pathlib import Path
import os,json,time,hashlib
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))

def main(args):
    import msvcrt,psutil
    from trial_core import watch_parent
    from gpu_backend import enabled
    from ollama_server import ensure_server,local_session,BASE,wait_for_unload
    from run_minutes import chat_completion
    from minutes_concise import compose,MODEL
    from minutes_failures import StageJournal
    from minutes_runtime import prepare_cpu_model,retain_after_success,release_cpu_models,start_idle_watch
    if args.model!=MODEL:raise ValueError('精简依据纪要仅用于当前4B模式。')
    if args.parent_pid:watch_parent(args.parent_pid)
    result=json.loads(args.compose_file.read_text(encoding='utf-8'))
    source=args.text_file.read_text(encoding='utf-8')
    if result.get('source_text')!=source or result.get('model')!=args.model:raise ValueError('精简输入与本次会议或模型不一致。')
    started=time.monotonic();runtime=dict(calls=0,load_seconds=0.,prompt_seconds=0.,decode_seconds=0.)
    def execute(payload,when,stage):
        raw,final=chat_completion(payload,when,stage);runtime['calls']+=1
        for key,field in [('load_seconds','load_duration'),('prompt_seconds','prompt_eval_duration'),('decode_seconds','eval_duration')]:runtime[key]+=(final.get(field) or 0)/1e9
        return raw,final
    journal=StageJournal(args.output,execute,resume=args.resume_paused)
    def invoke(payload,when,stage):return journal(payload,when,stage)
    ready=False;prepared=False;retained=False
    with (ROOT/'work/inference.lock').open('a+b') as lock:
        lock.seek(0,2)
        if not lock.tell():lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('另一个任务正在运行，请完成或暂停后继续。')
        try:
            ensure_server();ready=True
            if not enabled():
                reused=prepare_cpu_model(dict(model=args.model,options=dict(num_ctx=8192)));prepared=True
                if psutil.virtual_memory().available/2**30<(1.0 if reused else 4.2):raise RuntimeError('当前内存不足以安全生成4B精简纪要。')
            protected={k:json.dumps(result['minutes_sections'].get(k,[]),ensure_ascii=False,sort_keys=True) for k in ['actions','decisions','pending']}
            result=compose(result,invoke)
            runtime.update(steps=len(journal.steps),resumed_steps=len(journal.steps)-runtime['calls'])
            assert all(json.dumps(result['minutes_sections'].get(k,[]),ensure_ascii=False,sort_keys=True)==v for k,v in protected.items())
            result.update(device='cuda-remote' if enabled() else 'cpu',backend='Linux GPU' if enabled() else 'Windows CPU',force_refreshed=True,cached_result=False,generation_steps=journal.steps,compose_wall_seconds=time.monotonic()-started,compose_runtime=runtime)
            result['source_sha256']=hashlib.sha256(source.encode()).hexdigest()
            if not enabled():
                retained=retain_after_success(True,psutil.virtual_memory().available/2**30)
                if retained:retained=start_idle_watch(args.parent_pid or os.getppid(),args.model)
            result['model_retained']=retained
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            args.output.with_suffix('.txt').write_text(result['minutes'],encoding='utf-8-sig')
            print(json.dumps(dict(complete=True,seconds=result['compose_wall_seconds'],characters=len(result['minutes']),calls=runtime['calls'])),flush=True)
        except Exception as exc:
            journal.error(exc);raise
        finally:
            try:
                if ready and enabled():
                    with local_session() as client:client.post(BASE+'/api/chat',json=dict(model=args.model,messages=[],keep_alive=0),timeout=(5,30)).raise_for_status()
                    wait_for_unload()
                elif prepared and not retained:release_cpu_models()
            finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
