"""Meeting sample review; expensive work runs in the serialized voice worker."""
import gradio as gr
from voiceprint_app import run,learning_people

def scan(identifier):
    if not identifier:
        yield '请先打开一场会议。',gr.update(choices=[],value=None),None,{}
        return
    for status,result in run('meeting_candidates',None,record_id=identifier):
        if 'candidates' not in result:
            yield status,gr.skip(),gr.skip(),result;continue
        choices=[(c['suggested_name']+'（建议，需试听确认） · '+f'{c["seconds"]:.1f}秒',c['id']) for c in result['candidates']]
        yield f'自动挑选了{len(choices)}组清晰长发言。请选片段试听，再明确选择真实人员；尚未写入声纹。',gr.update(choices=choices,value=None),None,result

def preview(identifier,cid):
    try:
        from meeting_learning import candidate
        _,path,entry,_=candidate(identifier,cid)
        intervals='、'.join(f'{a/16000:.2f}–{b/16000:.2f}秒' for a,b in entry['intervals'])
        return str(path),'本片段来自原录音：'+intervals+'。建议姓名为'+entry['suggested_name']+'，请以试听核对为准。',False,gr.update(value=None)
    except Exception as exc:return None,str(exc),False,gr.update(value=None)

def learn(identifier,cid,pid,consent):
    from voiceprint_core import list_profiles
    people={p['id']:p['name'] for p in list_profiles()}
    if pid not in people:
        yield '请选择你确认的真实人员。',{};return
    yield from run('meeting_learn',None,consent=consent,record_id=identifier,candidate_id=cid,profile_id=pid,confirmed_name=people[pid])

def build(gr,identifier):
    with gr.Accordion('从本场会议补充声纹（先试听，确认后学习）',open=False):
        gr.Markdown('自动挑选清晰、较长、没有时间重叠的发言；建议姓名可能有误，请试听后选择实际说话人。每人每场最多补充一次，最多保留5场，保留原始声纹并支持撤回。')
        refresh=gr.Button('重新筛选本场可学习片段')
        choices=gr.Dropdown(label='待确认的声音片段')
        audio=gr.Audio(label='候选声音试听（可能合并同一人的多次长发言）',interactive=False,type='filepath')
        note=gr.Textbox(label='片段来源',interactive=False)
        person=gr.Dropdown(label='我确认实际说话人是（请明确选择）')
        people=gr.Button('刷新已有人员')
        consent=gr.Checkbox(label='我已试听并核对姓名，确认这些片段只有所选本人讲话，且本人同意补充声纹',value=False)
        confirm=gr.Button('确认本人并将片段加入声纹档案',variant='primary')
        status=gr.Textbox(label='会议声纹学习状态',interactive=False)
        with gr.Accordion('学习依据与版本信息',open=False):details=gr.JSON()
        refresh.click(scan,[identifier],[status,choices,audio,details],concurrency_id='voiceprint',concurrency_limit=1,api_name='meeting_learning_scan')
        choices.change(preview,[identifier,choices],[audio,note,consent,person],queue=False,api_name=False)
        people.click(learning_people,[],[person],queue=False,api_name=False)
        confirm.click(learn,[identifier,choices,person,consent],[status,details],concurrency_id='voiceprint',concurrency_limit=1,api_name='meeting_learning_confirm')
    return scan,[identifier],[status,choices,audio,details],person
