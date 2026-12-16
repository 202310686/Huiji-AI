"""Focused minutes workspace; loading history never overwrites a meeting."""
import gradio as gr

from minutes_models import choices,default_model


def list_sources():
    from history_ui import refresh_history
    return refresh_history('')


def load_source(identifier,history=None):
    from meeting_history import History
    try:
        record=(history if history is not None else History()).open(identifier)
        return f'已载入「{record["title"]}」的转写副本，可以直接生成纪要。',record['transcript']
    except (OSError,ValueError) as exc:
        return f'未载入：{exc}',gr.skip()


def _run_minutes(source,model=None):
    from minutes_ui import generate_minutes
    source=str(source or '').strip()
    if not source:
        yield '请先粘贴会议文字，或载入一条已有转写记录。','',{},[],''
        return
    yield '正在生成纪要。若同一份文字上次未完成，将复用已核验的分段。','',{},[],''
    for status,minutes,metrics,files in generate_minutes(source,model or default_model(),force_refresh=True,resume_failed=True):
        yield status,minutes,metrics,files,source if minutes else ''


def source_changed(source,generated_source):
    if generated_source and str(source or '').strip()!=generated_source:
        return '输入文字已修改，当前显示的是上一份纪要，请重新生成。',[]
    return gr.skip(),gr.skip()


def build_minutes_tab(gr):
    with gr.Tab('会议纪要') as minutes_tab:
        gr.HTML('<div class="page-heading"><span class="eyebrow">文字整理</span><h1>生成会议纪要</h1><p>粘贴会议文字，或载入已有记录的副本。</p></div>')
        with gr.Row(elem_classes=['workspace-shell']):
            with gr.Column(scale=1,min_width=300,elem_classes=['workspace-controls']):
                with gr.Accordion('从已有会议载入文字（可选）',open=False):
                    selection=gr.Dropdown(label='选择已有转写记录',choices=[])
                    with gr.Row():
                        refresh=gr.Button('刷新记录',size='sm')
                        load=gr.Button('载入文字',size='sm')
                    gr.Markdown('载入的是副本；本页生成不会覆盖原会议记录。')
                source=gr.Textbox(label='会议文字',placeholder='把转写内容粘贴到这里。建议保留“姓名：发言”的格式。',lines=10,max_lines=18)
                from meeting_processing import selection_view,initial_view
                from gpu_backend import settings as backend_settings
                from minutes_preload import initial_selection
                initial_mode,preferred_model=initial_selection(backend_settings()['mode'],default_model())
                compute_mode=gr.Radio(choices=[('Linux主机显卡（推荐）','gpu'),('Windows本机CPU','cpu')],value=initial_mode,label='处理设备')
                initial_model,initial_note=initial_view(initial_mode,preferred_model)
                model=gr.Dropdown(choices=initial_model.get('choices',[]),value=initial_model.get('value'),label='本地模型',allow_custom_value=False)
                compute_note=gr.Markdown(initial_note)
                from minutes_preload import bind_preload,prepare_chosen_model
                preload_status=bind_preload(gr,compute_mode,model)
                refresh_models=gr.Button('刷新可用模型',size='sm')
                changed_device=compute_mode.input(selection_view,[compute_mode,model],[model,compute_note],queue=False,api_name='minutes_page_processing_choices')
                changed_device.then(prepare_chosen_model,[compute_mode,model],[preload_status],concurrency_id='voiceprint',concurrency_limit=1,api_name=False,show_progress='hidden')
                refresh_models.click(selection_view,[compute_mode,model],[model,compute_note],queue=False,api_name='minutes_page_processing_refresh')
                generate=gr.Button('生成会议纪要',variant='primary')
                from minutes_control import build_buttons
                build_buttons(gr,'minutes_page')
                status=gr.Textbox(label='处理进度',value='等待输入会议文字。',interactive=False,lines=2)
                with gr.Accordion('更多设置',open=False):
                    gr.Markdown('选择已配置的本地模型。重新生成使用当前文字。同一份文字上次未完成时，会复用已核验的分段。')
            with gr.Column(scale=2,min_width=360,elem_classes=['workspace-result']):
                gr.Markdown('### 生成结果')
                from minutes_presentation import build_minutes_view
                minutes=build_minutes_view(gr,'纪要文本',lines=12)
                downloads=gr.File(label='下载纪要 · TXT / JSON',file_count='multiple',interactive=False,height=110)
                with gr.Accordion('查看依据与运行指标',open=False):
                    metrics=gr.JSON(label='原文依据与检查结果')
        generated_source=gr.State('')
        refresh.click(list_sources,[],[selection,status],queue=False,api_name='minutes_page_list_sources')
        load.click(load_source,[selection],[status,source],queue=False,api_name='minutes_page_load_source')
        generate.click(run_minutes,[source,model,compute_mode],[status,minutes,metrics,downloads,generated_source],concurrency_id='voiceprint',concurrency_limit=1,api_name='minutes_page_generate',trigger_mode='once')
        source.change(source_changed,[source,generated_source],[status,downloads],queue=False,api_name=False)
        generated_source.change(source_changed,[source,generated_source],[status,downloads],queue=False,api_name=False)
    return compute_mode,model,compute_note


def run_minutes(source,model,compute_mode,request:gr.Request):
    from meeting_processing import validate,run_selected
    from minutes_control import run
    try:options=validate(compute_mode,model,minutes_only=True,minutes_source=source)
    except Exception as exc:
        yield f'未开始生成：{exc}',gr.skip(),{},[],gr.skip();return
    yield from run_selected(run(_run_minutes(source,model),request,'minutes_page'),options)
