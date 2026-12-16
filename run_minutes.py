"""Short-lived minutes worker serialized with the existing speech workers."""
import argparse, hashlib, json, os, sys, time, traceback
from pathlib import Path
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
sys.path.insert(1,str(ROOT))
os.environ['TEMP']=os.environ['TMP']=str(ROOT/'temp')

def chat_completion(payload,started,stage='提取原文依据',*,time_limit=540):
    from ollama_server import BASE,local_session
    import requests
    from gpu_backend import enabled
    from minutes_runtime import KEEP_ALIVE
    payload=dict(payload,keep_alive='15s' if enabled() else KEEP_ALIVE)
    if not enabled():payload['options']=dict(payload.get('options',{}),num_gpu=0)
    content='';final={};last=0
    remaining=time_limit-(time.monotonic()-started)
    if remaining<=0:raise RuntimeError('纪要生成超过允许时间，未启动新的推理请求；完成步骤和原纪要已保留。')
    try:
        with local_session() as session,session.post(BASE+'/api/chat',json=payload,stream=True,timeout=(min(10,remaining),min(120 if enabled() else 300,remaining))) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if time.monotonic()-started>time_limit:raise RuntimeError('纪要生成超过允许时间，已停止；完成步骤和原纪要已保留。')
                if not line:continue
                item=json.loads(line)
                if 'error' in item:raise RuntimeError(item['error'])
                content+=item.get('message',{}).get('content','')
                if time.monotonic()-last>2:
                    print(json.dumps({'partial':f'正在{stage}，已生成{len(content)}个字符；检查完成后显示纪要。'},ensure_ascii=False),flush=True);last=time.monotonic()
                if item.get('done'):final=item
    except requests.RequestException as exc:raise RuntimeError(f'本地模型请求失败：{exc}') from exc
    return content,final

def main():
    import msvcrt, psutil, requests
    from trial_core import watch_parent
    from minutes_core import build_request, finish_result
    from ollama_server import ensure_server, BASE, local_session,wait_for_unload
    from minutes_models import default_model
    parser=argparse.ArgumentParser()
    parser.add_argument('--text-file',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--parent-pid',type=int)
    # A user clicking Generate expects a new model run; cache reuse is explicit opt-in.
    cache_mode=parser.add_mutually_exclusive_group()
    cache_mode.add_argument('--force-refresh',dest='force_refresh',action='store_true',help='Recompute extraction and summary without reading cached results (default)')
    cache_mode.add_argument('--use-cache',dest='force_refresh',action='store_false',help='Explicitly allow reuse of matching extraction and summary results')
    parser.set_defaults(force_refresh=True)
    parser.add_argument('--refine-discussions',action='store_true',help='Classify existing discussions to remove repeated assignments and acknowledgments before the final source audit')
    parser.add_argument('--model',choices=['qwen3:1.7b','qwen3:4b-instruct-2507-q4_K_M','qwen3:14b','qwen3:8b-q4_K_M'],default=default_model())
    parser.add_argument('--resume-paused',action='store_true',help='Replay completed matching stages after an explicit pause')
    parser.add_argument('--no-task-repair',action='store_true')
    parser.add_argument('--source-window',action='store_true')
    parser.add_argument('--compose-file',type=Path)
    args=parser.parse_args()
    if args.compose_file is not None:
        from minutes_concise_worker import main as compose_main
        return compose_main(args)
    from minutes_failures import StageJournal
    completion=StageJournal(args.output,chat_completion,resume=args.resume_paused)
    if args.model in ['qwen3:14b','qwen3:8b-q4_K_M']:
        from minutes_quality import build_request,finish_result
        from functools import partial
        build_request=partial(build_request,model=args.model,enterprise=True)
        finish_result=partial(finish_result,model=args.model,enterprise=True)
    elif args.model=='qwen3:4b-instruct-2507-q4_K_M':
        from minutes_candidate import build_request,finish_result
    if args.parent_pid:watch_parent(args.parent_pid)
    read_started=time.monotonic()
    source=args.text_file.read_text(encoding='utf-8')
    source_read_seconds=time.monotonic()-read_started
    request_started=time.monotonic()
    from gpu_backend import enabled,MODEL as GPU_MODEL
    if enabled() and args.model not in [GPU_MODEL,'qwen3:14b','qwen3:8b-q4_K_M']:raise ValueError('Linux GPU支持14B、8B或4B纪要模型；1.7B请切换为本机CPU。')
    if args.model=='qwen3:14b' and not enabled():raise ValueError('14B仅支持Linux显卡，请选择Windows已安装的8B、4B或1.7B。')
    from minutes_skill import bind_profile
    skill_profile=bind_profile(args.model,ROOT,enterprise=args.model in ['qwen3:14b','qwen3:8b-q4_K_M'])
    from minutes_runtime import right_size,prepare_cpu_model,retain_after_success,release_cpu_models,start_idle_watch
    from minutes_models import use_long_gpu
    long_gpu=use_long_gpu('gpu' if enabled() else 'cpu',args.model,source)
    compact_cpu=dense_cpu=long_cpu=False
    if not enabled() and not args.source_window and args.model=='qwen3:4b-instruct-2507-q4_K_M':
        import minutes_cpu
        compact_cpu=minutes_cpu.fits(source)
        if not compact_cpu:
            import minutes_cpu_dense
            dense_cpu=minutes_cpu_dense.fits(source)
            long_cpu=not dense_cpu and len(source.strip())>1500
            if long_cpu:
                import minutes_cpu_long
    if long_gpu:
        from functools import partial
        from minutes_models import generation_budget
        completion.invoke=partial(chat_completion,time_limit=generation_budget('gpu',args.model,source))
    if long_gpu:
        from minutes_long_gpu import extraction_request,windows
        payload=extraction_request(windows(source)[0],args.model)
    elif compact_cpu:payload=minutes_cpu.build_request(source)
    elif dense_cpu:payload=minutes_cpu_dense.build_request(source)
    elif long_cpu:payload=minutes_cpu_long.build_request(source)
    else:payload=right_size(build_request(source),cpu=not enabled())
    source_editorial=long_cpu and payload.get('source_editorial',False)
    request_seconds=time.monotonic()-request_started
    with open(ROOT/'work'/'inference.lock','a+b') as lock:
        lock.seek(0,2)
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('另一个语音或纪要任务正在运行，请完成后再试。')
        server_ready=False;prepared_model=False;retain_model=False;model_reused=False
        try:
            cache_started=time.monotonic()
            if not source_editorial:
                ensure_server();server_ready=True
            from minutes_cache import model_digest,cache_key,load_result,save_result
            if source_editorial:
                digest='source-editorial'
            else:
                with local_session() as session:digest=model_digest(session,BASE,args.model)
            cache_request=dict(payload,discussion_refinement=args.refine_discussions,
                worker_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
            if long_gpu:
                import minutes_long_gpu
                cache_request['long_gpu_sha256']=hashlib.sha256(Path(minutes_long_gpu.__file__).read_bytes()).hexdigest()
            if compact_cpu or long_cpu:
                cpu_modules=['minutes_cpu.py','minutes_cpu_bindings.py','minutes_cpu_editorial.py','minutes_unconfirmed.py','minutes_task_evidence.py','minutes_tasks.py','minutes_quality.py','minutes_enterprise.py',
                             'minutes_concise.py','minutes_metadata.py','minutes_format.py','minutes_template.py','minutes_source_catalog.py',
                             'minutes_changes.py','meeting_detail.py']
                if long_cpu:cpu_modules.extend(['minutes_cpu_long.py','minutes_cpu_dense.py','minutes_names.py','minutes_report_editorial.py','minutes_english_editorial.py','minutes_agenda_editorial.py','minutes_project_editorial.py','minutes_zh_long_editorial.py','minutes_zh_long_actions.py','minutes_zh_long_practical.py','minutes_zh_contract.py','minutes_zh_project_topics.py','minutes_zh_project_milestones.py'])
                cache_request['cpu_evidence_sha256']={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in cpu_modules}
            if dense_cpu:
                cache_request['cpu_dense_sha256']=hashlib.sha256(Path(minutes_cpu_dense.__file__).read_bytes()).hexdigest()
            if args.model in ['qwen3:14b','qwen3:8b-q4_K_M']:
                import minutes_quality
                cache_request['quality_sha256']=hashlib.sha256(Path(minutes_quality.__file__).read_bytes()).hexdigest()
                import minutes_format
                cache_request['format_sha256']=hashlib.sha256(Path(minutes_format.__file__).read_bytes()).hexdigest()
                import minutes_metadata
                cache_request['metadata_sha256']=hashlib.sha256(Path(minutes_metadata.__file__).read_bytes()).hexdigest()
                import minutes_editorial,minutes_deadlines
                cache_request['editorial_sha256']=hashlib.sha256(Path(minutes_editorial.__file__).read_bytes()).hexdigest()
                cache_request['deadlines_sha256']=hashlib.sha256(Path(minutes_deadlines.__file__).read_bytes()).hexdigest()
                import minutes_task_evidence,meeting_detail
                cache_request['task_evidence_sha256']=hashlib.sha256(Path(minutes_task_evidence.__file__).read_bytes()).hexdigest()
                cache_request['report_sha256']=hashlib.sha256(Path(meeting_detail.__file__).read_bytes()).hexdigest()
                if args.model in ['qwen3:14b','qwen3:8b-q4_K_M']:
                    import minutes_enterprise
                    cache_request['enterprise_sha256']=hashlib.sha256(Path(minutes_enterprise.__file__).read_bytes()).hexdigest()
            if skill_profile:
                import minutes_skill
                cache_request['skill_sha256']=skill_profile['sha256']
                cache_request['skill_loader_sha256']=hashlib.sha256(Path(minutes_skill.__file__).read_bytes()).hexdigest()
            key=cache_key(ROOT,cache_request,digest)
            cached=None if args.force_refresh else load_result(ROOT,key,source)
            if cached is not None:
                cached['cached_result']=True;cached['original_wall_seconds']=cached.get('wall_seconds')
                cached['wall_seconds']=time.monotonic()-cache_started
                args.output.write_text(json.dumps(cached,ensure_ascii=False,indent=2),encoding='utf-8')
                args.output.with_suffix('.txt').write_text(cached['minutes'],encoding='utf-8-sig')
                print(json.dumps(dict(complete=True,cache_hit=True,seconds=cached['wall_seconds'])),flush=True)
                return
            if not source_editorial:
                if enabled():wait_for_unload()
                else:model_reused=prepare_cpu_model(payload)
                prepared_model=True
                available=psutil.virtual_memory().available/2**30
                minimum=7.0 if args.model=='qwen3:8b-q4_K_M' else 4.2 if args.model.startswith('qwen3:4b') else 2.5
                if model_reused:minimum=1.0
                if not enabled() and available<minimum:raise RuntimeError(f'当前可用内存{available:.2f}GiB，本模型建议至少{minimum}GiB可用；请关闭不用的软件后重试。')
                print(f'{"Linux GPU" if enabled() else "CPU"}纪要生成，模型{payload["model"]}，原文{len(source.strip())}字，可用内存{available:.2f}GiB。',flush=True)
            else:
                print('CPU 按原文核对议题、决定及待办。',flush=True)
            started=time.monotonic()
            if long_gpu:
                from minutes_long_gpu import generate_result
                result=generate_result(source,args.model,lambda request,stage:completion(request,started,stage))
            elif compact_cpu:
                result=minutes_cpu.generate(source,payload,lambda request,stage:completion(request,started,stage))
            elif dense_cpu:
                result=minutes_cpu_dense.generate(source,payload,lambda request,stage:completion(request,started,stage))
            elif long_cpu:
                result=minutes_cpu_long.generate(source,payload,lambda request,stage:completion(request,started,stage))
            else:
                from minutes_cache import load_facts,save_facts
                cached_facts=None if args.force_refresh else load_facts(ROOT,key,source)
                if cached_facts is not None:
                    try:
                        content,final=cached_facts['content'],cached_facts['final']
                        checked=finish_result(source,content,final)
                        if checked.get('possibly_truncated'):cached_facts=None
                    except (ValueError,KeyError,TypeError):cached_facts=None
                if cached_facts is None:content,final=completion(payload,started)
                # Preserve the actual model answer even when source-ID validation
                # refuses it, so failures can be diagnosed without another inference.
                args.output.with_suffix('.raw.json').write_text(json.dumps(dict(source_text=source,content=content,final=final),ensure_ascii=False,indent=2),encoding='utf-8')
                result=finish_result(source,content,final)
                save_facts(ROOT,key,source,content,final,result)
                result['cached_fact_result']=cached_facts is not None
                if cached_facts is not None:
                    result['original_fact_metrics']={k:result.get(k) for k in ['load_seconds','generation_seconds','total_seconds']}
                    result.update(load_seconds=0,generation_seconds=0,total_seconds=0)
                if args.model in ['qwen3:14b','qwen3:8b-q4_K_M']:
                    from minutes_quality import finalize_result
                    result=finalize_result(result,lambda request:completion(request,started,'提取计划并逐项核对语义纪要'),refine_discussions=args.refine_discussions)
                    result['semantic_summary']['wall_seconds']=time.monotonic()-started
                elif __import__('minutes_models').pipeline_policy(args.model)['staged_tasks']:
                    from minutes_staged import finalize as enrich_summary
                    semantic_started=time.monotonic()
                    result=enrich_summary(result,lambda request:completion(request,started,'专项提取待办并核对原文'),repair=not args.no_task_repair)
                    if not args.source_window:
                        from minutes_concise import compose
                        result=compose(result,completion)
                    result['semantic_summary']['wall_seconds']=time.monotonic()-semantic_started
                    args.output.with_suffix('.semantic.raw.json').write_text(json.dumps(result['semantic_summary'],ensure_ascii=False,indent=2),encoding='utf-8')
            from minutes_source_catalog import catalogue
            result['source_catalogue']=catalogue(source)
            result['generation_steps']=completion.steps
            if skill_profile:result['minutes_skill']=dict(skill_profile,applied=True)
            result['force_refreshed']=args.force_refresh
            result['device']='cuda-remote' if enabled() else 'cpu'
            result['backend']='Linux GPU' if enabled() else 'Windows CPU'
            result['wall_seconds']=time.monotonic()-started
            retain_model=prepared_model and not enabled() and retain_after_success(not result.get('possibly_truncated'),psutil.virtual_memory().available/2**30)
            if retain_model:retain_model=start_idle_watch(args.parent_pid or os.getppid(),args.model)
            result['model_reused']=model_reused
            result['model_retained']=retain_model
            result['idle_release_seconds']=600 if retain_model else 0
            result['context_length']=payload['options'].get('num_ctx')
            save_started=time.monotonic()
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            args.output.with_suffix('.txt').write_text(result['minutes'],encoding='utf-8-sig')
            save_result(ROOT,key,result)
            save_seconds=time.monotonic()-save_started
            print(json.dumps(dict(complete=True,seconds=result['wall_seconds'],truncated=result['possibly_truncated'],
                                  phases=dict(source_read=source_read_seconds,route_and_request=request_seconds,
                                              worker=result['wall_seconds'],save=save_seconds)),ensure_ascii=False),flush=True)
        except Exception as exc:
            retain_model=False
            completion.error(exc)
            raise
        finally:
            try:
                if server_ready and enabled():
                    # Keep weights only within the locked job, then release them
                    # explicitly so the next speech job has its full memory.
                    with local_session() as session:
                        response=session.post(BASE+'/api/chat',json=dict(model=args.model,messages=[],keep_alive=0),timeout=(5,30))
                        response.raise_for_status()
                    wait_for_unload()
                elif prepared_model and not retain_model:
                    release_cpu_models()
            finally:
                lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
