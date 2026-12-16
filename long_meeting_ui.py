"""Serial long-recording task orchestration; existing short workers stay unchanged."""
from speaker_policy import DEFAULT_THRESHOLD
import json,os,subprocess,time
from pathlib import Path
from contextlib import contextmanager
from long_meeting import ROOT,RATE,prepare,folder,load_task,write_json,verified_result,silence_result,merge
APP=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))

@contextmanager
def task_lock(job):
    import msvcrt
    with (job/'task.lock').open('a+b') as f:
        f.seek(0,2)
        if not f.tell():f.write(b'0');f.flush()
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('此任务正在其他页面处理，请勿重复启动。')
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def request_stop(identifier,root=ROOT):
    try:
        job=folder(identifier,root)
        if not (job/'task.json').is_file():raise ValueError('任务不存在。')
        if (job/'named.json').is_file():return '此任务已经完成。'
        (job/'stop.request').write_text('stop',encoding='ascii')
        return '已请求暂停；当前工作进程退出后，完成的分段会保留。'
    except (OSError,ValueError) as exc:return str(exc)

def run_chunk(task,chunk,job):
    from meeting_processing import asr_engine
    if asr_engine()=='fast':
        from fast_local_client import run_chunk as run_fast
        yield from run_fast(task,chunk,job)
        return
    from meeting_ui import worker_environment
    from meeting_resources import check_meeting_memory
    from trial_core import stop_process_tree
    from voiceprint_core import resolve_candidates
    check_meeting_memory()
    if task['selected']:resolve_candidates(task['selected'])
    audio=job/chunk['audio'];directory=audio.parent;moss=directory/'moss.json';output=job/chunk['output']
    request=directory/'request.json'
    write_json(request,dict(audio=str(audio),sha256=chunk['sha256'],moss_result=str(moss),selected=task['selected'],threshold=task['threshold'],margin=task['margin']))
    python=lambda env:str(APP/env/'Scripts/python.exe')
    stages=[('MOSS转写',600,[python('env-moss'),'-u',str(APP/'run_meeting_moss.py'),'--audio',str(audio),'--output',str(moss),'--parent-pid',str(os.getpid())]),
            ('声纹匹配',180,[python('env-qwen'),'-u',str(APP/'run_meeting_names.py'),'--request',str(request),'--output',str(output),'--parent-pid',str(os.getpid())])]
    process=None
    try:
        for index,(label,timeout,command) in enumerate(stages):
            if (job/'stop.request').exists():raise InterruptedError('已暂停')
            started=time.monotonic();logfile=directory/f'stage-{index+1}.log'
            with logfile.open('w',encoding='utf-8') as log:
                process=subprocess.Popen(command,cwd=APP,env=worker_environment(),stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
                while process.poll() is None:
                    if (job/'stop.request').exists():raise InterruptedError('已暂停')
                    if time.monotonic()-started>timeout:raise RuntimeError(f'{label}超时，进度已保留，可稍后恢复。')
                    yield f'{label}，已等待{int(time.monotonic()-started)}秒。'
                    time.sleep(2)
            if process.returncode!=0:
                lines=logfile.read_text(encoding='utf-8',errors='replace').strip().splitlines()
                raise RuntimeError((lines[-1] if lines else '分段处理失败')+f'（退出码{process.returncode}）')
    finally:
        if process is not None and process.poll() is None:stop_process_tree(process);process.wait(timeout=10)

def display(identifier,status,result=None,files=None):
    from meeting_core import naming_explanation
    result=result or {}
    if identifier and result.get('segments'):
        from meeting_name_resolutions import display_result
        result=display_result(identifier,result)
    rows=[[r['start'],r['end'],r['speaker'],r.get('name') or '未确认',r['text'],naming_explanation(r)] for r in result.get('segments',[])]
    return identifier,status,rows,result.get('minutes_source',''),result,files

def check_resume_engine(job,engine):
    for path in Path(job).glob('chunks/*/named.json'):
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('verified_digital_silence'):continue
        saved='fast' if data.get('transcription_engine')=='sensevoice-int8-diarized-v1' else 'moss'
        if saved!=engine:raise ValueError('此会议已有其他转写方式保存的分段，请选择原来的转写方式继续，避免混用不同模型结果。')

def check_stop(job):
    if (job/'stop.request').exists():raise InterruptedError('已暂停')

def process_task(identifier,root=ROOT,stage=run_chunk):
    job=None;task=None;locked=False
    try:
        job=folder(identifier,root)
        with task_lock(job):
            locked=True;task=load_task(identifier,root)
            if (job/'named.json').is_file():
                result=json.loads((job/'named.json').read_text(encoding='utf-8'))
                yield display(identifier,'此任务已完成，已读取保存结果。',result,[str(job/'named.txt'),str(job/'named.json')]);return
            from meeting_processing import persist,asr_engine
            check_resume_engine(job,asr_engine())
            persist(job)
            (job/'stop.request').unlink(missing_ok=True)
            import psutil
            runner=psutil.Process()
            task['state']='running';task['runner']=dict(pid=runner.pid,created=runner.create_time());write_json(job/'task.json',task)
            results=[]
            from meeting_processing import asr_engine
            if stage is run_chunk and len(task['chunks'])>1 and asr_engine()!='fast':
                from meeting_batch import run_task_batch
                for progress in run_task_batch(task,job):
                    yield display(identifier,progress)
            for index,chunk in enumerate(task['chunks']):
                if (job/'stop.request').exists():raise InterruptedError('已暂停')
                result=verified_result(job,chunk)
                if result is None:
                    result=silence_result(job,chunk)
                    if result is not None:write_json(job/chunk['output'],result)
                if result is None:
                    yield display(identifier,f'第{index+1}/{len(task["chunks"])}段待处理；已完成{len(results)}段。')
                    for progress in stage(task,chunk,job):
                        if (job/'stop.request').exists():raise InterruptedError('已暂停')
                        yield display(identifier,f'第{index+1}/{len(task["chunks"])}段：{progress}')
                    result=verified_result(job,chunk)
                    if result is None:raise ValueError(f'第{index+1}段未完成或可能被截断，暂不发布完整会议。')
                results.append(result)
                task['completed']=len(results);write_json(job/'task.json',task)
                yield display(identifier,f'已保存{len(results)}/{len(task["chunks"])}段；暂停后可以恢复。')
            if (job/'stop.request').exists():raise InterruptedError('已暂停')
            if asr_engine()=='fast':
                from fast_local_audit import candidates, run as audit_scope
                disputed=[index for index,result in enumerate(results)
                          if any(next(candidates(row['text']),None) for row in result['segments'])]
                if disputed:
                    from fast_local_client import release_idle_worker
                    release_idle_worker()
                    for index in disputed:
                        audit=audit_scope(job,task['chunks'][index],results[index])
                        try:
                            while True:yield display(identifier,f'第{index+1}/{len(results)}段：'+next(audit))
                        except StopIteration as completed:
                            results[index]=completed.value
                        finally:audit.close()
            if asr_engine()=='fast' and task['selected'] and len(results)>1:
                yield display(identifier,'正在用本场清晰长发言独立复核短句姓名。')
                import msvcrt
                with (APP/'work/inference.lock').open('a+b') as identity_lock:
                    identity_lock.seek(0);msvcrt.locking(identity_lock.fileno(),msvcrt.LK_NBLCK,1)
                    try:
                        from meeting_speaker_anchors import finish
                        finish(job,task,results,lambda:check_stop(job))
                    finally:identity_lock.seek(0);msvcrt.locking(identity_lock.fileno(),msvcrt.LK_UNLCK,1)
            result=merge(task,results,job/'audio.wav')
            # Publish only after a complete, validated merge.
            (job/'named.txt').write_text(result['transcript']+'\n\n说明：'+'；'.join(result['warnings']),encoding='utf-8-sig')
            write_json(job/'named.json',result)
            task['state']='complete';write_json(job/'task.json',task)
            yield display(identifier,('录音已处理完，含'+str(len(result['unrecognized_audio_intervals']))+'处声音未识别出文字，请按标记时间回听。' if result.get('unrecognized_audio_intervals') else '整段录音的分段处理已完成，可在第5页打开、修订和生成纪要；姓名与边界文字仍需核对。'),result,[str(job/'named.txt'),str(job/'named.json')])
    except Exception as exc:
        if task and locked:
            task['state']='paused' if isinstance(exc,InterruptedError) else 'failed';task['error']=str(exc)
            write_json(job/'task.json',task)
        yield display(identifier,('已暂停；完成的分段已保留。' if isinstance(exc,InterruptedError) else f'未完成：{exc}')+' 请保留任务ID，稍后点击“恢复任务”。')

def create_task(audio,scope='all',selected=None,threshold=DEFAULT_THRESHOLD,margin=.1):
    try:
        from voiceprint_core import resolve_candidates,list_profiles
        if scope=='all':selected=resolve_candidates(None) if list_profiles() else []
        elif scope=='manual':selected=resolve_candidates(selected)
        else:raise ValueError('请选择有效的姓名匹配范围。')
        yield display('','正在转换录音并准备分段，不会自动截取前30秒。')
        task=prepare(audio,selected,threshold,margin)
        from meeting_processing import persist
        persist(folder(task['id']))
    except Exception as exc:
        yield display('',f'未创建：{exc}');return
    yield display(task['id'],f'已准备{task["frames"]/RATE:.1f}秒录音、{len(task["chunks"])}段。请保存任务ID。')
    yield from process_task(task['id'])

def resume_task(identifier):
    yield from process_task(identifier)

def stop_task(identifier):
    return request_stop(identifier)

def load_public_sample():
    """Load only the bundled public clip; never start inference or enrollment."""
    path=APP/'audio/clear-meeting-30s-alimeeting.wav'
    if not path.is_file():
        import gradio as gr
        raise gr.Error('30秒测试录音不存在，请检查 项目 audio 文件夹。')
    return str(path)

def build_long_meeting_tab(gr,product=False):
    from voiceprint_core import list_profiles
    with gr.Tab('新建会议' if product else '6. 长录音处理'):
        gr.HTML('<div class="page-heading"><span class="eyebrow">录音与转写</span><h1>新建会议</h1><p>录制或上传录音，一次完成转写、人物匹配与纪要保存。</p></div>')
        with gr.Row(elem_classes=['workspace-shell'],elem_id='white-recording-layout' if product else None):
            with gr.Column(scale=1,min_width=290,elem_classes=['workspace-controls']):
                gr.HTML('<div class="panel-title"><span class="step-number">01</span><h3>会议录音</h3></div>')
                if product:title=gr.Textbox(label='会议名称',placeholder='例如：产品项目周会（可留空）',max_lines=1)
                audio=gr.Audio(sources=['upload','microphone'],type='filepath',format=None,label='上传或录制会议音频',elem_id='meeting-input-audio')
                from recording_metadata import build_capture,capture_events
                capture=build_capture(gr,audio)
                start=gr.Button('开始转写并生成纪要',variant='primary',elem_id='meeting-start')
                from meeting_processing import selection_view,initial_view
                from gpu_backend import settings as backend_settings
                from minutes_models import default_model
                compute_mode=gr.Radio(choices=[('Linux主机显卡（推荐）','gpu'),('Windows本机CPU','cpu')],value=backend_settings()['mode'],label='处理设备')
                asr_method=gr.Radio(choices=[('快速转写＋姓名匹配（推荐）','fast'),('原版MOSS多人转写','moss')],value='fast',label='本机转写方式',visible=backend_settings()['mode']=='cpu')
                asr_note=gr.Markdown('快速模式保留已登记人员姓名匹配；重叠发言或证据不足时显示未确认。首次加载后复用模型，空闲10分钟释放；暂不应用热词。',visible=backend_settings()['mode']=='cpu')
                compute_mode.input(lambda mode:(gr.update(visible=mode=='cpu'),gr.update(visible=mode=='cpu')),[compute_mode],[asr_method,asr_note],queue=False,api_name=False)
                initial_model,initial_note=initial_view(backend_settings()['mode'],default_model())
                minutes_model=gr.Dropdown(choices=initial_model.get('choices',[]),value=initial_model.get('value'),label='纪要模型',allow_custom_value=False)
                compute_note=gr.Markdown(initial_note)
                refresh_models=gr.Button('刷新可用模型',size='sm')
                compute_mode.input(selection_view,[compute_mode,minutes_model],[minutes_model,compute_note],queue=False,api_name='meeting_processing_choices')
                refresh_models.click(selection_view,[compute_mode,minutes_model],[minutes_model,compute_note],queue=False,api_name='meeting_processing_refresh')
                gr.Markdown('设备同时用于语音转文字和纪要。语音识别继续使用MOSS；此处切换纪要模型。开始后本次设置固定，恢复或重试时可重新选择。',elem_classes=['muted-note'])
                from minutes_control import build_buttons,run as controlled
                build_buttons(gr,'new')
                gr.Markdown('支持3秒至2小时录音，完成后自动保存。',elem_classes=['muted-note'])
                with gr.Accordion('人员匹配与高级设置',open=False):
                    scope=gr.Radio(choices=[('全部已登记人员（自动）','all'),('手动筛选参会人员','manual')],value='all',label='姓名匹配范围')
                    with gr.Group(visible=False) as manual:
                        selected=gr.CheckboxGroup(label='本场参会人员')
                        refresh=gr.Button('刷新参会人员',size='sm')
                        refresh.click(lambda:gr.update(choices=[(p['name'],p['id']) for p in list_profiles()],value=[]),[],[selected],queue=False,api_name=False)
                    scope.change(lambda value:gr.update(visible=value=='manual'),[scope],[manual],queue=False,api_name=False)
                    threshold=gr.Slider(-1,1,value=DEFAULT_THRESHOLD,step=.01,label='最低相似度（不是准确率，0.65更保守）')
                    margin=gr.Slider(0,1,value=.10,step=.01,label='前两名最小分差')
                identifier=gr.Textbox(label='任务ID',visible=not product)
                with gr.Accordion('继续未完成会议',open=False):
                    if product:
                        pending=gr.Dropdown(label='选择未完成的会议')
                        pending_refresh=gr.Button('刷新未完成会议',size='sm')
                        def refresh_pending():
                            from desktop_core import pending_tasks
                            return gr.update(choices=[(r['label'],r['id']) for r in pending_tasks()],value=None)
                        pending_refresh.click(refresh_pending,[],[pending],concurrency_id='voiceprint',concurrency_limit=1,api_name='desktop_pending')
                    resume=gr.Button('继续所选会议' if product else '恢复任务',size='sm')
                if product:
                    with gr.Accordion('先试一段示例录音',open=False):
                        sample=gr.Button('载入30秒测试录音',size='sm')
                        gr.Markdown('公开中文会议片段，可先试听，再开始处理。')
                        sample.click(load_public_sample,[],[audio],queue=False,api_name='desktop_load_public_sample')
                stop=gr.Button('暂停转写',size='sm')
                gr.Markdown('暂停会保留已完成部分；纪要生成阶段不受此按钮影响。',elem_classes=['muted-note'])
            with gr.Column(scale=2,min_width=360,elem_classes=['workspace-result']):
                gr.HTML('<div class="panel-title"><span class="step-number">02</span><h3>文字与纪要</h3><span class="panel-caption">完成后自动保存</span></div>')
                from processing_time import timing_panel
                with gr.Row(elem_classes=['processing-summary']):
                    status=gr.Textbox(label='处理进度',value='等待导入录音。完成转写后，可以先阅读文字。',interactive=False,lines=3,max_lines=5,scale=2,min_width=200,elem_classes=['status-panel'])
                    phase_times=gr.Textbox(label='本次耗时',value=timing_panel(None),interactive=False,lines=3,scale=1,min_width=180,elem_classes=['timing-panel'])
                detail_context=gr.State({})
                detail_audio=gr.Audio(label='录音回放',interactive=False,type='filepath',elem_id='new-detail-audio')
                from meeting_detail import build_seek
                build_seek(gr,detail_audio,'new-detail-audio')
                with gr.Tabs(elem_id='meeting-reader'):
                    with gr.Tab('会议纪要',id='minutes'):
                        from minutes_presentation import build_minutes_view
                        minutes=build_minutes_view(gr,'会议纪要文本',lines=14,preview=False)
                        from meeting_detail import build_report
                        detail_report=build_report(gr,detail_context,minutes,'new-detail-audio','new-detail-report')
                        retry=gr.Button('生成未完成？重试纪要',size='sm')
                    with gr.Tab('文字记录',id='transcript'):
                        from meeting_detail import build_transcript
                        raw_view,raw_page,raw_speaker=build_transcript(gr,detail_context,'new-detail-audio','new-detail-transcript')
                        with gr.Accordion('纪要使用的合并文字与匹配详情',open=False):
                            gr.Markdown('以下合并文字用于纪要生成；ASR原始片段在上方独立保留。姓名需要修订时，到会议记录中打开本场会议。',elem_classes=['muted-note'])
                            text=gr.Textbox(label='纪要使用的合并文字',lines=12,max_lines=30,interactive=False,buttons=['copy'],elem_id='meeting-transcript')
                            from timeline_view import build_timeline
                            rows=build_timeline(gr,['开始（整场秒数）','结束（整场秒数）','分段说话人标签','匹配姓名','文字','匹配说明（分数不是概率）'])
                files=gr.File(label='下载纪要与文字 · TXT / JSON',file_count='multiple',interactive=False,height=100)
                with gr.Accordion('依据与运行详情',open=False):
                    minutes_metrics=gr.JSON(label='纪要依据与运行指标')
                    details=gr.JSON(label='转写与人物匹配详情')
                from meeting_detail import live_context
                status.change(live_context,[identifier,details,minutes,minutes_metrics,detail_context],[detail_context,detail_audio,detail_report,raw_view,raw_page,raw_speaker],queue=False,trigger_mode='always_last',api_name=False)
                minutes_metrics.change(timing_panel,[minutes_metrics],[phase_times],queue=False,api_name=False)
        outputs=[identifier,status,rows,text,details,files]
        from automatic_minutes import create_automatic_meeting,resume_automatic_meeting,create_trial_meeting
        auto_outputs=outputs+[minutes,minutes_metrics]
        def controlled_resume(identifier,compute_mode,model,asr_method,request:gr.Request):
            yield from controlled(resume_automatic_meeting(identifier,compute_mode,model,asr_method),request,'new')
        if product:
            from desktop_core import create_meeting,resume_meeting
            inputs=[title,audio,scope,selected,threshold,margin]
            def captured_meeting(title,audio,scope,selected,threshold,margin,captured,compute_mode,model,asr_method,request:gr.Request):
                yield from controlled(capture_events(create_automatic_meeting(title,audio,scope,selected,threshold,margin,compute_mode,model,asr_method),captured,audio),request,'new')
            start.click(captured_meeting,inputs+[capture,compute_mode,minutes_model,asr_method],auto_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='desktop_meeting_auto')
            resume.click(controlled_resume,[pending,compute_mode,minutes_model,asr_method],auto_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='desktop_meeting_auto_resume')
            gr.Button(visible=False).click(create_meeting,inputs,outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='desktop_meeting_start')
            gr.Button(visible=False).click(resume_meeting,[pending],outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='desktop_meeting_resume')
        else:
            inputs=[audio,scope,selected,threshold,margin]
            def captured_trial(audio,scope,selected,threshold,margin,captured,compute_mode,model,asr_method,request:gr.Request):
                yield from controlled(capture_events(create_trial_meeting(audio,scope,selected,threshold,margin,compute_mode,model,asr_method),captured,audio),request,'new')
            start.click(captured_trial,inputs+[capture,compute_mode,minutes_model,asr_method],auto_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='long_meeting_auto')
            resume.click(controlled_resume,[identifier,compute_mode,minutes_model,asr_method],auto_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='long_meeting_auto_resume')
            gr.Button(visible=False).click(create_task,inputs,outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='long_meeting_start')
            gr.Button(visible=False).click(resume_task,[identifier],outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='long_meeting_resume')
        retry.click(controlled_resume,[identifier,compute_mode,minutes_model,asr_method],auto_outputs,concurrency_id='voiceprint',concurrency_limit=1,api_name='meeting_minutes_retry')
        stop.click(stop_task,[identifier],[status],queue=False,api_name='long_meeting_stop')
