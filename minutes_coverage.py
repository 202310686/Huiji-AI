"""Bounded recall of explicit source facts, never fuzzy relation completion."""
import re
from minutes_core import explicit_owner,dated_commitment,explicit_work_pledge
from minutes_fact_guard import uncertain_assignment
HEADER_LABELS={'会议主题','会议时间','会议地点','参会人员','记录人','议题','任务安排'}

def context_limited(units,unit):
    previous=[u for u in units if unit['id']-2<=u['id']<unit['id'] and u['speaker']==unit['speaker'] and (u['turn']==unit['turn'] or u['id']==unit['id']-1 and u['turn']+1==unit['turn'])]
    return any(re.search(r'如果|假如|只有|除非|假设|举例|例如|比如|(?:只是|作为|我的).{0,8}建议',u['text']) for u in previous)

def explicit_kind(unit):
    if unit['speaker'] in HEADER_LABELS:return None
    text=unit['text'];owner=explicit_owner(text,unit['speaker'])
    from minutes_assignments import assignment_clauses
    if assignment_clauses(unit):return 'action'
    # Literal deferrals and feature questions remain pending, including a
    # conditional offer explicitly not accepted as a task.
    from minutes_readability import has_deferral
    if has_deferral(text):return 'pending'
    if re.search(r'(?:要不要|是否)(?:支持|增加|新增|提供)',text):return 'pending'
    if re.match(r'^(?:今天|本次|现在)?(?:确定|确认)的(?:测试范围|工作范围|工作安排|要求)(?:就是|是)',text):return 'decision'
    if uncertain_assignment(text) or re.search(r'如果|假如|只有|除非|假设|举例|例如|比如|(?:只是|作为|我的).{0,8}建议',text):return None
    if re.match(r'^同意[^。？?]{4,}',text):return 'decision'
    if re.match(r'^(?:请|务必)',text):return 'action'
    if owner!='未明确' and not re.search(r'未确认|未知|分段|S\d+',owner) and (re.match(r'^(?:我负责|(?:由)?[\u4e00-\u9fff]{2,4}(?:来)?负责)',text) or dated_commitment(text) or explicit_work_pledge(text)):return 'action'
    if re.search(r'待确定|待确认|待定',text):return 'pending'
    if re.match(r'^(?:今天|现在|最后|本次|会议)?(?:明确决定|决定|确认)',text):return 'decision'
    if re.search(r'(?:负责人|完成时间|截止时间|上线日期|新的日期).{0,20}(?:下次再定|未定|待定|不能确定|不确定|不定)',text):return 'pending'
    return None

def recover_candidates(units,selected_kinds,limit=16):
    from minutes_changes import change_events
    # Cancellation matching needs original text for literal source and scope.
    source='\n'.join((u['speaker']+'：' if u['speaker'] else '')+u['text'] for u in units)
    cancellations={e['id'] for e in change_events(source) if e['kind']=='cancel'}
    candidates=[];attention=[]
    for u in units:
        kinds=selected_kinds.get(u['id'],set())
        needed={explicit_kind(u)}- {None}
        if u['id'] in cancellations:needed.add('decision')
        for kind in sorted(needed):
            if kind in kinds:continue
            if (kind in ['action','decision'] and context_limited(units,u)) or len(candidates)>=limit:
                attention.append(u['id']);continue
            candidates.append(dict(kind=kind,ids=[u['id']]))
    return candidates,attention
