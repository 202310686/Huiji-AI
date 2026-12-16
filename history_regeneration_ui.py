"""Read-only side-by-side saved minutes; inference stays in worker processes."""
import gradio as gr

def _history():
    from history_ui import HISTORY
    return HISTORY

def display_versions(identifier):
    try:
        from history_regeneration import versions,reference,compare
        h=_history();items,left,right=versions(h,identifier)
        choices=[(('当前会议' if d['id']==identifier else '重新处理前')+' · 版本 '+str(d['revision'])+' · '+d['updated'][:19],reference(d)) for d in items]
        if not choices:return gr.update(choices=[],value=None),gr.update(choices=[],value=None),'本场还没有已保存的纪要版本。','','','',''
        result=compare(h,identifier,left,right)
        return gr.update(choices=choices,value=left),gr.update(choices=choices,value=right),result['description'],result['left']['minutes'],result['right']['minutes'],result['left']['transcript'],result['right']['transcript']
    except Exception as exc:return gr.skip(),gr.skip(),'未读取版本：'+str(exc),gr.skip(),gr.skip(),gr.skip(),gr.skip()

def display_comparison(identifier,left,right):
    if not left or not right:return (gr.skip(),)*5
    try:
        from history_regeneration import compare
        r=compare(_history(),identifier,left,right)
        return r['description'],r['left']['minutes'],r['right']['minutes'],r['left']['transcript'],r['right']['transcript']
    except Exception as exc:return '未对比：'+str(exc),gr.skip(),gr.skip(),gr.skip(),gr.skip()

def build(gr,identifier):
    with gr.Accordion('优化前后纪要对比（历史版本保留）',open=True):
        gr.Markdown('重新生成完成后自动展示前后两版，也可选择其他已保存版本。左、右版本都只读，不会覆盖当前会议。')
        refresh=gr.Button('刷新纪要版本')
        with gr.Row():
            left=gr.Dropdown(label='左侧：优化前 / 历史版本')
            right=gr.Dropdown(label='右侧：优化后 / 当前版本')
        description=gr.Textbox(label='对比说明',interactive=False)
        from minutes_presentation import build_minutes_view
        with gr.Row():
            with gr.Column():
                gr.Markdown('### 左侧纪要');left_minutes=build_minutes_view(gr,'左侧纪要文本',lines=10)
                with gr.Accordion('左侧使用的会议文字',open=False):left_source=gr.Textbox(lines=6,interactive=False)
            with gr.Column():
                gr.Markdown('### 右侧纪要');right_minutes=build_minutes_view(gr,'右侧纪要文本',lines=10)
                with gr.Accordion('右侧使用的会议文字',open=False):right_source=gr.Textbox(lines=6,interactive=False)
        outputs=[description,left_minutes,right_minutes,left_source,right_source]
        refresh.click(display_versions,[identifier],[left,right]+outputs,queue=False,api_name='history_minutes_versions')
        left.input(display_comparison,[identifier,left,right],outputs,queue=False,api_name='history_minutes_compare')
        right.input(display_comparison,[identifier,left,right],outputs,queue=False,api_name=False)
    return display_versions,[identifier],[left,right]+outputs
