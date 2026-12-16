"""Separate local-only throwaway voiceprint experiment."""
from speaker_policy import DEFAULT_THRESHOLD
import json,os,subprocess,time
from pathlib import Path
from uuid import uuid4
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
os.environ['GRADIO_TEMP_DIR']=str(ROOT/'temp/voiceprint')
os.environ['GRADIO_ANALYTICS_ENABLED']='False'
os.environ['TEMP']=os.environ['TMP']=str(ROOT/'temp')
os.environ['HF_HUB_OFFLINE']='1'
import gradio as gr
from voiceprint_core import list_profiles,delete_profile,resolve_candidates

def profiles():
    rows=list_profiles()
    choices=[(p['name'],p['id']) for p in rows]
    return [[p['name'],p['created']] for p in rows],gr.update(choices=choices,value=[]),gr.update(choices=choices,value=None)

def run(action,audio,name='',consent=False,selected=None,threshold=DEFAULT_THRESHOLD,margin=.10,profile_id='',revision='',**extra):
    from trial_core import stop_process_tree
    process=None
    try:
        if action not in ['restore','meeting_candidates','meeting_learn'] and not audio:raise ValueError('请先录音或上传单人音频。')
        if action in ('enroll','supplement') and consent is not True:raise ValueError('请确认声音本人同意，并且是本人单独讲话。')
        if action=='enroll' and not str(name).strip():raise ValueError('请填写姓名。')
        if action=='supplement' and not profile_id:raise ValueError('请明确选择要补充声纹的人员。')
        if action=='restore' and not revision:raise ValueError('请先刷新并选择要撤回的补充记录。')
        if action=='identify':selected=resolve_candidates(selected)
        job=ROOT/'work'/('voiceprint-'+uuid4().hex)
        request=job.with_suffix('.request.json');output=job.with_suffix('.result.json');logfile=job.with_suffix('.log')
        request.write_text(json.dumps(dict(action=action,audio=audio,name=name,consent=consent,selected=selected,threshold=threshold,margin=margin,profile_id=profile_id,revision=revision,**extra),ensure_ascii=False),encoding='utf-8')
        command=[str(ROOT/'env-qwen/Scripts/python.exe'),'-u',str(ROOT/'run_voiceprint.py'),'--request',str(request),'--output',str(output),'--parent-pid',str(os.getpid())]
        started=time.monotonic()
        with logfile.open('w',encoding='utf-8') as log:
            process=subprocess.Popen(command,cwd=ROOT,env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf-8'),stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            while process.poll() is None:
                if time.monotonic()-started>180:raise RuntimeError('运行超过3分钟，已停止。')
                yield f'正在处理，已等待{int(time.monotonic()-started)}秒。',{}
                time.sleep(1)
        if process.returncode!=0:
            lines=logfile.read_text(encoding='utf-8',errors='replace').strip().splitlines()
            last=lines[-1] if lines else '运行失败，请查看项目 work目录中的voiceprint日志。'
            raise RuntimeError(last.split(': ',1)[-1] if last.startswith(('ValueError:','RuntimeError:')) else last)
        result=json.loads(output.read_text(encoding='utf-8'))
        if action=='meeting_candidates':text='本场候选片段已筛选，尚未写入任何声纹。'
        elif action=='meeting_learn':text=result['reason']+' 已生成会议可点击“更新姓名并重新生成纪要”。'
        elif action=='enroll':text=f'已录入：{result["name"]}。新人员会参与新的姓名比对。已生成会议请到“会议记录”打开会议，点击“更新姓名并重新生成纪要”。'
        elif action=='supplement':text=(f'此录音已为{result["name"]}补充过，未重复学习。' if result.get('already_applied') else f'已为{result["name"]}补充声纹。')+'旧版本保留，可在人员档案页面撤回。已生成会议请到“会议记录”打开会议，点击“更新姓名并重新生成纪要”。'
        elif action=='restore':text=result['reason']
        else:text=f'匹配结果：{result["name"]}。{result["reason"]}。本次比对{len(selected)}名已登记人员。'
        yield text,result
    except Exception as exc:yield f'未完成：{exc}',{}
    finally:
        if process is not None and process.poll() is None:stop_process_tree(process);process.wait(timeout=10)

def enroll(name,audio,consent):yield from run('enroll',audio,name,consent)

def learn_profile(identifier,audio,consent):
    yield from run('supplement',audio,consent=consent,profile_id=identifier)

def undo_learning(revision):yield from run('restore',None,revision=revision)

def learning_people():return gr.update(choices=[(p['name'],p['id']) for p in list_profiles()],value=None)

def learning_revisions():
    from voiceprint_enrollment import restorable_revisions
    rows=restorable_revisions()
    return gr.update(choices=[(r['name']+' · '+r['created']+' · '+r['id'][:6],r['id']) for r in rows],value=None),f'当前有{len(rows)}条可撤回补充记录；撤回后可再刷新。'
def identify(audio,selected,threshold,margin,scope='all'):
    if scope not in ('all','manual'):
        yield '未完成：请选择有效的匹配范围。',{}
        return
    yield from run('identify',audio,selected=None if scope=='all' else selected,threshold=threshold,margin=margin)
def remove(identifier):
    try:
        if not identifier:raise ValueError('请选择要删除的人员。')
        delete_profile(identifier)
        return '档案已删除；刷新列表查看。'
    except ValueError as exc:return str(exc)

def build_app(product=False):
    from contextlib import nullcontext
    with gr.Blocks(title='会记 · 本地会议助手' if product else '声纹与会议记录试验',fill_width=product) as demo:
        if product:
            gr.HTML('<div class="app-brand"><div class="brand-lockup"><span class="brand-icon"><svg viewBox="0 0 28 32" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" aria-hidden="true"><path d="M4 11v10M10 5v22M16 8v16M22 13v6"/></svg></span><div class="brand-name">会记<small>让每次讨论，有据可循</small></div></div><span class="local-badge"><i></i>本地会议工作台</span></div>')
            from minutes_preload import bind_startup
        else:
            gr.Markdown('# 声纹与会议记录试验\n先录入人员声音，再测试姓名。')
        with gr.Tabs(elem_id='huiji-navigation') as navigation:
            if product:
                from desktop_ui import build_home
                from desktop_white import refresh_library
                home_controls=build_home(gr)
                demo.load(refresh_library,[home_controls[3],home_controls[4]],list(home_controls[:3]),queue=False,show_progress='hidden',api_name=False)
                from long_meeting_ui import build_long_meeting_tab
                build_long_meeting_tab(gr,True)
                from history_ui import build_history_tab
                history_controls=build_history_tab(gr,'会议记录',True,library=home_controls,navigation=navigation)
            from minutes_page import build_minutes_tab
            minutes_controls=build_minutes_tab(gr)
            with gr.Tab('人员与声音') if product else nullcontext():
                with gr.Tabs(elem_id='huiji-people') if product else nullcontext():
                    with gr.Tab('人员录入' if product else '1. 录入人员'):
                        from voiceprint_enrollment import reading_example,SECOND_READING
                        gr.Markdown('### 新人员录入\n请自然讲话20~30秒，其中至少约10秒有足够音量。建议使用开会时的麦克风和距离，读到约25秒即可停止，不必刻意凑满30秒。只能录本人，不能有其他人同时讲话。')
                        name=gr.Textbox(label='姓名或测试化名')
                        example=gr.Textbox(value=reading_example(),label='朗读例句（填写姓名后自动更新，也可自然讲其他内容）',lines=4,interactive=False)
                        name.change(reading_example,[name],[example],queue=False,api_name=False)
                        recording=gr.Audio(sources=['microphone','upload'],type='filepath',format=None,label='本人单独讲话20~30秒的录音')
                        consent=gr.Checkbox(label='我确认声音本人同意录入，且录音只有本人讲话',value=False)
                        button=gr.Button('录入声纹',variant='primary')
                        status=gr.Textbox(label='录入状态')
                        with gr.Accordion('录入质量与运行指标',open=False):details=gr.JSON(label='运行指标')
                        button.click(enroll,[name,recording,consent],[status,details],concurrency_id='voiceprint',concurrency_limit=1)
                        with gr.Accordion('已有人员：确认身份后补充声纹（学习）',open=False):
                            gr.Markdown('明确选择录音本人，换一段话录20~30秒后再补充。不会根据系统预测的姓名自动学习，也不会降低识别阈值。音量检查不能自动排除多人混音；请本人或操作员核对。')
                            learning_person=gr.Dropdown(label='确认录音本人是谁（明确选择已有人员）')
                            learning_refresh=gr.Button('刷新已有人员（新录入后点击）')
                            gr.Textbox(value=SECOND_READING,label='补充录音参考（请换内容，不要重复原录音）',lines=4,interactive=False)
                            learning_audio=gr.Audio(sources=['microphone','upload'],type='filepath',format=None,label='补充本人单人录音（20~30秒）')
                            learning_consent=gr.Checkbox(label='我已人工核对所选姓名，确认录音只有该本人讲话，且本人同意补充声纹',value=False)
                            learning_button=gr.Button('确认本人并补充声纹',variant='primary')
                            learning_status=gr.Textbox(label='声纹补充状态',interactive=False)
                            with gr.Accordion('补充质量及版本信息',open=False):learning_details=gr.JSON()
                            learning_refresh.click(learning_people,[],[learning_person],concurrency_id='voiceprint',concurrency_limit=1,api_name='learning_people')
                            learning_button.click(learn_profile,[learning_person,learning_audio,learning_consent],[learning_status,learning_details],concurrency_id='voiceprint',concurrency_limit=1,api_name='voiceprint_learn')
                    with gr.Tab('姓名测试' if product else '2. 测试姓名'):
                        gr.Markdown('默认自动比对全部已登记人员，录入后可直接测试，不必刷新或逐个勾选。需要缩小范围时再手动筛选。请换一段话录制；用注册原录音测试不能说明识别准确率。')
                        scope=gr.Radio(choices=[('全部已登记人员（自动）','all'),('手动筛选参会人员','manual')],value='all',label='匹配范围')
                        with gr.Group(visible=False) as manual_group:
                            gr.Markdown('点击底部“刷新人员列表”后选择参会者；不选择任何人时不会自动扩大到全库。')
                            candidates=gr.CheckboxGroup(label='本场候选人员')
                        scope.change(lambda value:gr.update(visible=value=='manual'),[scope],[manual_group],queue=False,api_name=False)
                        test_audio=gr.Audio(sources=['microphone','upload'],type='filepath',format=None,label='新的单人测试录音')
                        with gr.Accordion('实验参数（尚未按你的会议室校准）',open=False):
                            threshold=gr.Slider(-1,1,value=DEFAULT_THRESHOLD,step=.01,label='最低余弦相似度，不是置信概率；0.65更保守')
                            margin=gr.Slider(0,1,value=.10,step=.01,label='前两名最小分差')
                        test=gr.Button('匹配姓名',variant='primary');result=gr.Textbox(label='结果');scores=gr.JSON(label='候选分数及指标')
                        test.click(identify,[test_audio,candidates,threshold,margin,scope],[result,scores],concurrency_id='voiceprint',concurrency_limit=1)
                    with gr.Tab('人员档案' if product else '3. 人员档案'):
                        table=gr.Dataframe(headers=['姓名','录入时间'],interactive=False)
                        delete=gr.Dropdown(label='选择要删除的档案')
                        delete_button=gr.Button('删除所选声纹档案');delete_status=gr.Textbox(label='删除结果')
                        delete_button.click(remove,[delete],[delete_status],concurrency_id='voiceprint',concurrency_limit=1)
                        gr.Markdown('### 撤回声纹补充\n选择要撤回的补充记录，恢复到补充前版本。只能撤回仍对应当前声纹的版本，避免覆盖后续修改。')
                        revision_choice=gr.Dropdown(label='可撤回的声纹补充记录')
                        revision_refresh=gr.Button('刷新可撤回记录')
                        revision_status=gr.Textbox(label='补充版本状态',interactive=False)
                        undo_button=gr.Button('撤回所选补充版本')
                        undo_details=gr.JSON(label='撤回结果')
                        revision_refresh.click(learning_revisions,[],[revision_choice,revision_status],concurrency_id='voiceprint',concurrency_limit=1,api_name='learning_versions')
                        undo_button.click(undo_learning,[revision_choice],[revision_status,undo_details],concurrency_id='voiceprint',concurrency_limit=1,api_name='voiceprint_undo_learning')
                        refresh=gr.Button('刷新人员列表（手动筛选及档案管理时使用）')
                        refresh.click(profiles,[],[table,candidates,delete],concurrency_id='voiceprint',concurrency_limit=1)
            if not product:
                from meeting_ui import build_meeting_tab
                build_meeting_tab(gr)
                from history_ui import build_history_tab
                build_history_tab(gr,'5. 会议记录',False)
                from long_meeting_ui import build_long_meeting_tab
                build_long_meeting_tab(gr,False)
            with gr.Tab('设置'):
                gr.Markdown('## 设置\n管理计算位置与转写热词。')
                from gpu_backend import build_controls
                build_controls(gr)
                with gr.Accordion('数据保存与使用说明',open=False):
                    gr.Markdown('使用Linux GPU时，录音和文字仅通过局域网在两台电脑间处理；声纹档案保存在Windows本机。姓名与纪要仍需人工核对。删除人员档案不会同时删除录音临时文件。')
        if product:bind_startup(demo,history_controls,minutes_controls)
        demo.load(profiles,[],[table,candidates,delete],queue=False)
        demo.load(learning_people,[],[learning_person],queue=False)
    return demo

def serve():
    demo=build_app()
    demo.queue(max_size=2).launch(server_name='127.0.0.1',server_port=7869,share=False,inbrowser=False,show_error=True,
        allowed_paths=[str(ROOT/'results/meetings')])

if __name__=='__main__':serve()
