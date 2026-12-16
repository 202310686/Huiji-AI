"""Short meeting experiment: sequential MOSS -> voiceprints -> optional minutes."""
from speaker_policy import DEFAULT_THRESHOLD
import hashlib,json,os,subprocess,time
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parent

def worker_environment():
    # Transformers 5.21 supports synchronous materialization for low-memory
    # loads. Scope to our child process; leave system and other services alone.
    from meeting_processing import worker_environment as overrides
    return dict(os.environ,**dict(overrides(),PYTHONUTF8='1',PYTHONIOENCODING='utf-8',HF_DEACTIVATE_ASYNC_LOAD='1'))

def meeting_trial(audio,scope='all',selected=None,threshold=DEFAULT_THRESHOLD,margin=.10):
    from trial_core import decode_audio,stop_process_tree
    from gpu_backend import backend_label
    from voiceprint_core import resolve_candidates,list_profiles
    process=None
    started=time.monotonic()
    try:
        if not audio or not Path(audio).is_file():raise ValueError('请先录音或上传3~30秒的会议录音。')
        from meeting_resources import check_meeting_memory
        check_meeting_memory()
        if scope=='all':
            selected=resolve_candidates(None) if list_profiles() else []
        elif scope=='manual':selected=resolve_candidates(selected)
        else:raise ValueError('请选择有效的匹配范围。')
        import soundfile as sf
        samples=decode_audio(audio,31)
        seconds=len(samples)/16000
        if not 3<=seconds<=30:raise ValueError(f'本轮只接受3~30秒录音，当前为{seconds:.2f}秒或更长，请先裁剪。')
        job=ROOT/'results/meetings'/uuid4().hex
        job.mkdir(parents=True,exist_ok=False)
        snapshot=job/'audio.wav';sf.write(str(snapshot),samples,16000,subtype='PCM_16')
        sha=hashlib.sha256(snapshot.read_bytes()).hexdigest()
        moss_output=job/'moss.json';named_output=job/'named.json';request=job/'request.json'
        payload=dict(audio=str(snapshot),sha256=sha,moss_result=str(moss_output),selected=selected,threshold=threshold,margin=margin)
        request.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
        python=lambda env:str(ROOT/env/'Scripts/python.exe')
        stages=[('分离说话人与转写',600,[python('env-moss'),'-u',str(ROOT/'run_meeting_moss.py'),'--audio',str(snapshot),'--output',str(moss_output),'--parent-pid',str(os.getpid())]),
                ('匹配已登记姓名',180,[python('env-qwen'),'-u',str(ROOT/'run_meeting_names.py'),'--request',str(request),'--output',str(named_output),'--parent-pid',str(os.getpid())])]
        for index,(label,timeout,command) in enumerate(stages):
            stage_start=time.monotonic();logfile=job/f'stage-{index+1}.log'
            with logfile.open('w',encoding='utf-8') as log:
                process=subprocess.Popen(command,cwd=ROOT,env=worker_environment(),stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
                while process.poll() is None:
                    if time.monotonic()-stage_start>timeout:raise RuntimeError(f'{label}超过{timeout//60}分钟，已停止。请缩短录音重试。')
                    yield f'第{index+1}/2步：{label}；已等待{int(time.monotonic()-started)}秒。当前使用{backend_label()}。',[], '',{},None
                    time.sleep(2)
            if process.returncode!=0:
                lines=logfile.read_text(encoding='utf-8',errors='replace').strip().splitlines()
                last=lines[-1] if lines else '处理失败。'
                raise RuntimeError((last.split(': ',1)[-1] if last.startswith(('ValueError:','RuntimeError:')) else last)+f'（进程退出码{process.returncode}）')
        result=json.loads(named_output.read_text(encoding='utf-8'))
        from meeting_core import naming_explanation
        rows=[[r['start'],r['end'],r['speaker'],r['name'] or '未确认',r['text'],naming_explanation(r)] for r in result['segments']]
        status='转写及姓名匹配已完成；请核对后生成纪要。'
        if result['possibly_truncated']:status='转写可能被截断；请缩短音频重试，勿当作完整记录。'
        if not result['segments']:status='没有解析出有效时间片段；下方保留原始输出，请核对录音。'
        yield status,rows,result['minutes_source'],result,[str(named_output),str(named_output.with_suffix('.txt'))]
    except Exception as exc:yield f'未完成：{exc}',[],'',{},None
    finally:
        if process is not None and process.poll() is None:
            stop_process_tree(process);process.wait(timeout=10)

def current_meeting_minutes(source,model,details=None):
    """Attach successful new minutes without overwriting a revised archive."""
    from minutes_ui import generate_minutes
    from meeting_history import History
    history=History();record=None;warning=''
    source=str(source or '').strip()
    if details:
        try:
            path=Path(details['audio']).resolve()
            record=history.open(path.parent.name)
            if path!=Path(record['audio']).resolve():raise ValueError('录音来源不匹配。')
            if record['revision']!=1:raise ValueError('历史记录已有保存版本，请到第5页重新生成，避免覆盖已编辑内容。')
            if record['transcript']!=source:
                record=history.save_transcript(record['id'],record['title'],source,record['revision'])
        except (KeyError,TypeError,OSError,ValueError) as exc:
            record=None;warning=f' 未自动保存到会议记录：{exc}'
    for status,minutes,metrics,files in generate_minutes(source,model):
        if files and record:
            try:
                record=history.save_minutes(record['id'],minutes,source,record['revision'])
                from minutes_presentation import save_evidence
                status+=' 已保存到会议记录。'+save_evidence(history,record,metrics)
            except (OSError,ValueError) as exc:warning=f' 未自动保存到会议记录：{exc}'
        yield status+(warning if files else ''),minutes,metrics,files

def build_meeting_tab(gr):
    from voiceprint_core import list_profiles
    with gr.Tab('4. 多人录音与纪要'):
        gr.Markdown('## 多人短录音 → 带姓名转写 → 纪要\n本轮接受3~30秒录音，先用2~3人轮流讲话测试。CPU处理可能需要数分钟；模型依次运行。姓名来自声纹匹配，仍需核对。')
        recording=gr.Audio(sources=['microphone','upload'],type='filepath',format=None,label='会议录音（3~30秒）')
        scope=gr.Radio(choices=[('全部已登记人员（自动）','all'),('手动筛选参会人员','manual')],value='all',label='姓名匹配范围')
        with gr.Group(visible=False) as manual_group:
            selected=gr.CheckboxGroup(label='参会人员')
            refresh=gr.Button('刷新可选人员')
            refresh.click(lambda:gr.update(choices=[(p['name'],p['id']) for p in list_profiles()],value=[]),[],[selected],concurrency_id='voiceprint',concurrency_limit=1)
        scope.change(lambda value:gr.update(visible=value=='manual'),[scope],[manual_group],queue=False,api_name=False)
        with gr.Accordion('声纹实验参数',open=False):
            threshold=gr.Slider(-1,1,value=DEFAULT_THRESHOLD,step=.01,label='最低余弦相似度（不是概率）')
            margin=gr.Slider(0,1,value=.10,step=.01,label='前两名最小分差')
        button=gr.Button('生成带姓名的转写稿',variant='primary')
        status=gr.Textbox(label='处理状态',interactive=False)
        rows=gr.Dataframe(headers=['开始（秒）','结束（秒）','原说话人标签','匹配姓名','文字','匹配说明'],interactive=False)
        transcript=gr.Textbox(label='转写草稿（可修改，再生成纪要）',lines=8)
        with gr.Accordion('匹配详情及运行指标',open=False):details=gr.JSON(label='结果')
        downloads=gr.File(label='下载转写TXT / JSON',file_count='multiple',interactive=False)
        gr.Markdown('短于约3.2秒、时间无效或已标出的重叠片段不填写姓名；未标出的混音仍可能误认。快照和结果保留在 results\\meetings。超过30秒请进入第6页“长录音处理”。')
        button.click(meeting_trial,[recording,scope,selected,threshold,margin],[status,rows,transcript,details,downloads],concurrency_id='voiceprint',concurrency_limit=1,api_name='meeting_transcribe')
        gr.Markdown('### 生成会议纪要\n先核对姓名和文字。14B在容量允许时整场整理，超出容量时分段处理；长会议的遗漏、取消和改期仍需核对。原文上限5万字，不会自动截断。')
        from minutes_models import choices,default_model
        model=gr.Dropdown(choices=choices(),value=default_model(),label='纪要模型')
        minutes_button=gr.Button('根据上方转写生成纪要')
        minutes_status=gr.Textbox(label='纪要状态',interactive=False)
        from minutes_presentation import build_minutes_view
        minutes=build_minutes_view(gr,'会议纪要（需核对）',lines=10)
        with gr.Accordion('查看依据与运行指标',open=False):minutes_metrics=gr.JSON()
        minutes_files=gr.File(label='下载纪要TXT / JSON',file_count='multiple',interactive=False)
        minutes_button.click(current_meeting_minutes,[transcript,model,details],[minutes_status,minutes,minutes_metrics,minutes_files],concurrency_id='voiceprint',concurrency_limit=1,api_name='meeting_minutes')
