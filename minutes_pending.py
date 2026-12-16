"""Separate explicit unresolved business matters from ordinary research questions."""
import re
UNRESOLVED=re.compile(r'待定|未定|未明确|没定|未确定|下次再|以后再|另行|暂不决定|尚未|还没决定|无法确定|不能确定|有待|待确认')
def explicit_pending(item):
    # Match only the cited original evidence, never the generated candidate.
    return bool(UNRESOLVED.search(''.join(q for q in item.get('evidence',[]) if isinstance(q,str))))
def screen_pending(sections):
    import copy
    sections=copy.deepcopy(sections);kept=[];audit=[]
    for item in sections.get('pending',[]):
        if explicit_pending(item):kept.append(item)
        else:audit.append(dict(kind='pending',candidate=item,reason='原句仅是提问或偏好，未明确延期或尚待决定；保留原文供核对。'))
    sections['pending']=kept;sections.setdefault('review_items',[]).extend(audit)
    return sections
