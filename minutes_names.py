"""Verify assignee names against this meeting's confirmed speaker roster."""
import copy,re
from minutes_core import source_units

UNKNOWN=re.compile(r'未明确|未确认|待确认|未知|分段|S\d+')
HEADERS={'会议主题','会议时间','会议地点','参会人员','记录人','议题','任务安排'}

def roster_names(source):
    names=[]
    for u in source_units(source):
        name=u['speaker']
        if name=='参会人员':
            names.extend(p.strip() for p in re.split(r'[，,、；;\s]+',u['text'].strip('。')) if p.strip())
        elif name and name not in HEADERS and not UNKNOWN.search(name):names.append(name)
    return list(dict.fromkeys(names))

def verify_names(sections,source):
    result=copy.deepcopy(sections);roster=roster_names(source);reviews=[]
    for action in result.get('actions',[]):
        owner=action.get('owner','')
        if not owner or UNKNOWN.search(owner) or owner in roster or (result.get('enterprise_rules') and all(n.strip() in roster for n in re.split(r'[、，,；;]',owner))):continue
        candidates=[n for n in roster if len(n)==len(owner) and n[:1]==owner[:1]]
        review=dict(original_name=owner,confirmed_speaker_names=roster,possible_names=candidates,source_ids=action.get('source_ids',[]),reason='转写中的负责人姓名未在本场已确认发言人或显式参会名单中核实，请核对；没有自动猜测同音姓名。')
        reviews.append(review)
        action['name_review_required']=True
    result['name_check']=dict(confirmed_speaker_names=roster,unverified_names=reviews,status='needs_review' if reviews else 'checked')
    if reviews:
        result.setdefault('review_items',[]).extend(dict(kind='owner_name',candidate=r,reason=r['reason']) for r in reviews)
        result['summary']=''
    return result
