"""Template-backed writing and literal task-state provenance (stdlib only)."""
import copy,json,re
from pathlib import Path
from minutes_core import source_units,explicit_owner

FILLER=re.compile(r'^(?:(?:嗯|啊|呃|哦|好|好的|行|可以|对|是的|明白|我的话|让我想一下|让我想想|我想一下|那个|这个|然后|就是)[，,\s]*)+[。！!]*$')
def usable_units(source):
    return [u for u in source_units(source) if not FILLER.fullmatch(u['text']) and u['speaker'] not in ['会议主题','会议时间','会议地点','参会人员','记录人']]

def template_instructions():
    path=Path(__file__).resolve().parent/'templates/meeting_zh.json'
    try:
        value=json.loads(path.read_text(encoding='utf-8'));sections=value['sections']
        if not isinstance(sections,list) or not 1<=len(sections)<=8:raise ValueError()
        return '\n'.join(str(s['title'])+'：'+str(s['instruction']) for s in sections)
    except (OSError,ValueError,KeyError,TypeError):
        return '会议讨论内容：按议题概括现状、问题、方案、建议。会议决议：只列明确确定的结论。待办事项：任务、负责人、完成时间、状态均须有依据。待确认事项：保留尚未确定的事项。'

def spoken_context(units):
    """One immutable ID per line. Omit filler; never renumber real evidence."""
    lines=[]
    for u in units:
        if FILLER.fullmatch(u['text']):continue
        name=u['speaker']
        if re.search(r'未确认|未知|分段|S\d+',name):name='未确认发言者'
        lines.append('['+str(u['id'])+'] '+(name+'：' if name else '')+u['text'])
    return '\n'.join(lines)

def attach_task_status(sections,source):
    result=copy.deepcopy(sections);units=source_units(source)
    for action in result.get('actions',[]):
        action['status']='待确认';found=[]
        task=re.sub(r'^我(?:负责|来|会)|[。；，\s]','',action.get('task',''))
        components=[p.strip('。；， ') for p in re.split(r'；|，并|，',action.get('task','')) if len(p.strip('。；， '))>=4]
        def component_in_progress(clause):
            if len(components)<2:return False
            for part in components:
                key=re.sub(r'^完成','',part)
                if len(key)<4:continue
                if re.fullmatch(re.escape(key)+r'(?:目前|当前|现在)?(?:正在进行|进行中|已经开始|已开始)',clause.strip()):return True
                if re.fullmatch(r'(?:我)?(?:目前)?正在(?:进行|做|开展)?'+re.escape(key),clause.strip()):return True
            return False
        for u in units:
            # The assignment is verified upstream. State must explicitly repeat
            # this task in the owner's speech or in a literal named statement.
            for clause in re.split(r'[，；。]',u['text']):
                full_match=len(task)>=2 and task in clause
                ongoing_component=component_in_progress(clause)
                if not full_match and not ongoing_component:continue
                if u['speaker']!=action.get('owner') and explicit_owner(clause,u['speaker'])!=action.get('owner'):continue
                if re.search(r'[？?]|如果|假如|要是|可能|预计|争取|据说|听说|建议|否认|不是|并非|不保证',clause):continue
                state=None
                if re.search(r'尚未开始|还没开始|未开始|尚未启动|还未开始',clause):state='待开始'
                elif re.search(r'正在|进行中|已经开始|已开始',clause):state='进行中'
                elif re.search(r'已(?:经)?完成|已经做完|已做完',clause) and not re.search(r'没有完成|未完成|还没完成|不(?:算|是|能)',clause):state='已完成'
                if state and (full_match or state=='进行中' and ongoing_component):found.append((u['id'],clause,state))
        if found:
            latest=found[-1];action['status']=latest[2]
            action.setdefault('field_evidence',{})['status']=dict(source_ids=[latest[0]],quotes=[latest[1]],status='supported')
        else:action.setdefault('field_evidence',{})['status']=dict(source_ids=[],quotes=[],status='not_stated')
    return result
