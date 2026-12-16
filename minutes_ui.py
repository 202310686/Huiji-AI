"""Gradio callback for a short transcript CPU minutes trial."""
import json, os, subprocess, time
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from minutes_core import build_request
from trial_core import stop_process_tree
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
WORKER=Path(__file__).resolve().parent/'run_minutes.py'
PIPELINE_VERSION='minutes-cpu-long-evidence-20261120'

def generate_minutes(source,model=None,force_refresh=False,source_window=False,compose_file=None,*,resume_failed=None):
    from minutes_models import default_model
    model=model or default_model()
    from processing_time import duration
    from minutes_control import current
    control=current();paused_before=control.paused_seconds() if control else 0
    started=time.monotonic()
    for status,text,detail,files in _generate_minutes(source,model,force_refresh=force_refresh,source_window=source_window,compose_file=compose_file,resume_failed=resume_failed):
        detail=dict(detail or {});paused=(control.paused_seconds()-paused_before) if control else 0;elapsed=time.monotonic()-started-paused
        detail['paused_seconds']=paused
        detail['minutes_wall_seconds']=elapsed
        yield status+f'\n生成纪要耗时：{duration(elapsed)}',text,detail,files

def _generate_minutes(source,model=None,force_refresh=False,source_window=False,compose_file=None,*,resume_failed=None):
    from minutes_models import default_model
    model=model or default_model()
    from minutes_models import use_long_gpu
    from gpu_backend import enabled
    gpu=enabled()
    long_gpu=use_long_gpu('gpu' if gpu else 'cpu',model,source)
    compact_cpu=dense_cpu=long_cpu=False
    if not gpu and model=='qwen3:4b-instruct-2507-q4_K_M' and not source_window and compose_file is None:
        from minutes_cpu import fits
        compact_cpu=fits(source)
        if not compact_cpu:
            from minutes_cpu_dense import fits as dense_fits
            dense_cpu=dense_fits(source)
            long_cpu=not dense_cpu and isinstance(source,str) and len(source.strip())>1500
    whole_quality=long_gpu
    if model in ['qwen3:14b','qwen3:8b-q4_K_M']:
        from minutes_quality import fits_context
        whole_quality=long_gpu or fits_context(source)
    if compose_file is None and isinstance(source,str) and len(source.strip())>1500 and not whole_quality and not (compact_cpu or dense_cpu or long_cpu):
        from long_minutes import generate_long_minutes
        try:
            generate=lambda text,selected:generate_minutes(text,selected,force_refresh=force_refresh,source_window=model=='qwen3:4b-instruct-2507-q4_K_M')
            for status,text,detail,files in generate_long_minutes(source.strip(),model,generate,resume_failed=not force_refresh if resume_failed is None else resume_failed):
                if force_refresh:detail=dict(detail or {},force_refreshed=bool(files),cached_fact_result=False)
                yield status,text,detail,files
        except ValueError as exc:yield str(exc),'',{},[]
        return
    try:
        if compact_cpu:
            from minutes_cpu import build_request as validate
        elif dense_cpu:
            from minutes_cpu_dense import build_request as validate
        elif long_cpu:
            from minutes_cpu_long import build_request as validate
        elif long_gpu:
            from minutes_long_gpu import validate_source as validate
        elif model in ['qwen3:14b','qwen3:8b-q4_K_M']:
            from minutes_quality import build_request as validate
        elif model=='qwen3:4b-instruct-2507-q4_K_M':
            from minutes_candidate import build_request as validate
        elif model=='qwen3:1.7b':validate=build_request
        else:raise ValueError('请选择有效的纪要模型。')
        if compose_file is None:validate(source)
    except ValueError as exc:
        yield str(exc),'',{},[];return
    job=datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:6]+'-minutes'
    text_file=ROOT/'results'/(job+'-input.txt')
    output=ROOT/'results'/(job+'.json')
    logfile=ROOT/'results'/(job+'.log')
    text_file.write_text(source.strip(),encoding='utf-8')
    selected_worker=WORKER
    command=[str(ROOT/'env-qwen/Scripts/python.exe'),'-u',str(selected_worker),'--text-file',str(text_file),'--output',str(output),'--parent-pid',str(os.getpid()),'--model',model]
    from minutes_staged import repair_available
    if not repair_available():command.append('--no-task-repair')
    if force_refresh:command.append('--force-refresh')
    if source_window:command.append('--source-window')
    if compose_file is not None:command+=['--compose-file',str(compose_file)]
    if model in ['qwen3:14b','qwen3:8b-q4_K_M']:command.append('--refine-discussions')
    from meeting_processing import worker_environment as overrides
    env=dict(os.environ,**dict(overrides(),PYTHONUTF8='1',PYTHONIOENCODING='utf-8'))
    from minutes_control import current
    control=current()
    if control:control.active=True
    process=None;started=time.monotonic();partial='';failure={};paused_time=0.0
    from minutes_models import generation_budget
    time_limit=7200 if compose_file is not None else 1800 if model=='qwen3:4b-instruct-2507-q4_K_M' and not source_window else generation_budget('gpu',model,source)+60 if long_gpu else 600
    try:
        with logfile.open('w',encoding='utf-8') as log:
            process=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            while process.poll() is None:
                if control and control.requested.is_set():
                    pause_started=time.monotonic();control.begin_pause()
                    yield '正在暂停纪要并释放模型；已完成步骤会保留。',partial,dict(pausing=True),[]
                    stop_process_tree(process);process.wait(timeout=30)
                    release_paused_model(model)
                    while control.requested.is_set():
                        yield '纪要已暂停。点击“继续生成”后恢复；语音文字和旧纪要均保留。',partial,dict(paused=True),[]
                        time.sleep(.3)
                    control.end_pause();paused_time+=time.monotonic()-pause_started
                    output.with_suffix('.error.json').unlink(missing_ok=True)
                    resumed=command+['--resume-paused']
                    process=subprocess.Popen(resumed,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
                    yield '正在继续生成纪要，复用已完成步骤。',partial,dict(resuming=True),[]
                if time.monotonic()-started-paused_time>time_limit:raise RuntimeError('本次生成超过允许时间，已保留完成步骤和原纪要。')
                for line in logfile.read_text(encoding='utf-8',errors='replace').splitlines():
                    try:
                        item=json.loads(line)
                        if 'partial' in item:partial=item['partial']
                    except (ValueError,TypeError):pass
                progress=partial or ('正在筛选整场原文依据并整理议题。' if long_cpu else '') or (f'正在读取整场会议文字（{len(source.strip())}字）并准备整理。' if dense_cpu else '正在准备本地纪要模型。')
                yield f'{progress}\n已等待{int(time.monotonic()-started-paused_time)}秒。','',{},[]
                time.sleep(2)
        if process.returncode!=0 or not output.exists():
            log=logfile.read_text(encoding='utf-8',errors='replace')
            from minutes_failures import read_error
            failure=read_error(output,log)
            stage=failure.get('stage')
            raise RuntimeError((stage+'：' if stage else '')+failure['message'])
        data=json.loads(output.read_text(encoding='utf-8'))
        lifetime='模型将复用，空闲10分钟或内存不足时释放。' if data.get('model_retained') else '本次模型已释放。'
        status=('已达到输出长度上限，纪要可能不完整，请缩短原文重试。' if data['possibly_truncated'] else '已完成，'+lifetime+'请对照原文核对结论、责任人和日期。')
        semantic=data.get('semantic_summary',{}).get('status')
        if semantic=='source_grouped':status='已完成整场议题和原话依据整理，纪要已保存，可按发言标记回查。'
        elif semantic=='applied' and not data['possibly_truncated']:status='已完成语义概括，'+lifetime+'请核对人物、工作内容及日期。'
        elif semantic=='partial':status='语义纪要已生成，个别内容待核对，其他通过条目已保留。'
        elif semantic=='rejected':status='已生成保守草稿；本次语义改写未通过支持检查，没有采用错误改写，详情见依据与运行指标。'
        elif semantic=='skipped_change_audit':status+=' 存在明确变更，本次保留全局事实核验后的摘要。'
        if data.get('minutes_sections',{}).get('chapter_generation',{}).get('status')=='unavailable':
            status='纪要正文已生成并核验；章节概要未完成，可在文字记录中按时间戳查看。'
        if data.get('validation_warnings'):status+=' 存在需核对信息，详见运行指标中的校验提示。'
        if data.get('cached_result'):status='已读取匹配的缓存纪要，本次未重新推理。请对照原文核对。'
        metrics={k:v for k,v in data.items() if k not in ['source_text','minutes','facts','raw_extraction']}
        from minutes_presentation import from_literal_facts
        metrics['evidence_details']=data.get('raw_extraction') if model in ['qwen3:4b-instruct-2507-q4_K_M','qwen3:14b','qwen3:8b-q4_K_M'] else data.get('facts',[])
        metrics['minutes_sections']=data.get('minutes_sections',data.get('raw_extraction',{})) if model in ['qwen3:4b-instruct-2507-q4_K_M','qwen3:14b','qwen3:8b-q4_K_M'] else from_literal_facts(data.get('facts',[]))
        yield status,data['minutes'],metrics,[str(output.with_suffix('.txt')),str(output)]
    except Exception as exc:
        from minutes_failures import reason
        failure=failure or dict(message=reason(exc),error_type=type(exc).__name__,possibly_truncated=False)
        yield f'生成失败：{exc}',partial,dict(failure=failure,possibly_truncated=bool(failure.get('possibly_truncated')),log_file=logfile.name),[]
    finally:
        if control:control.end_pause()
        if process is not None and process.poll() is None:
            stop_process_tree(process);process.wait(timeout=30)


def release_paused_model(model):
    """Release only while owning the same inference lock used by all workers."""
    import msvcrt
    from gpu_backend import enabled,base_url,session
    from ollama_server import local_session
    with (ROOT/'work/inference.lock').open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('模型仍在退出，暂未完成暂停，请稍后重试纪要。')
        try:
            url=base_url() if enabled() else 'http://127.0.0.1:11435'
            # Do not use import-time ollama_server.BASE: this UI handles both devices.
            with session() as client:
                response=client.post(url+'/api/chat',json=dict(model=model,messages=[],keep_alive=0),timeout=(5,30));response.raise_for_status()
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
