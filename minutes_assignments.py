"""Split literal multi-person assignments without inventing task ownership."""
import copy,re,hashlib
from minutes_core import source_units,explicit_owner

def assignment_clauses(unit):
    from minutes_fact_guard import uncertain_assignment
    from minutes_readability import has_deferral
    text=unit['text']
    if uncertain_assignment(text) or has_deferral(text) or re.search(r'如果|假如|要是|只有|除非|假设|举例|例如|比如|[“”「」"]',text):return []
    result=[]
    for clause in re.split(r'[，；。]',text):
        clause=clause.strip();owner=explicit_owner(clause,unit['speaker'])
        if owner=='未明确' or re.search(r'未确认|未知|分段|S\d+',owner):continue
        if not re.search(r'负责|承担',clause):continue
        result.append(dict(owner=owner,quote=clause,source_id=unit['id']))
    return result if len({p['owner'] for p in result})>1 else []

def split_multi_assignments(sections,source):
    result=copy.deepcopy(sections);units=source_units(source);audit=[]
    for kind in ['decisions','pending','actions']:
        kept=[]
        for item in result.get(kind,[]):
            ids=item.get('source_ids',[]);quotes=item.get('evidence',[]);found=[]
            if ids and quotes and all(isinstance(q,str) and q in source for q in quotes):
                for u in units:
                    if u['id'] not in ids:continue
                    for p in assignment_clauses(u):
                        if any(p['quote'] in q for q in quotes):found.append(p)
            if len({p['owner'] for p in found})<2:
                kept.append(item);continue
            replacements=[dict(task=p['quote'],owner=p['owner'],deadline='未明确',evidence=[p['quote']],source_ids=[p['source_id']],assignment_scope='literal_clause') for p in found]
            if kind=='actions':kept.extend(replacements)
            else:result.setdefault('actions',[]).extend(replacements)
            audit.append(dict(operation='split_literal_multi_owner_assignment',source_ids=sorted({p['source_id'] for p in found}),owners=[p['owner'] for p in found]))
        result[kind]=kept
    result['assignment_split_audit']=audit
    return result

def retain_discussion_excerpts(sections,source):
    """A labelled literal fallback; no rejected model sentence is reused."""
    result=copy.deepcopy(sections)
    if result.get('discussion_items'):return result
    selected=result.get('discussions',[]);items=[]
    for u in source_units(source):
        text=u['text'].strip()
        if not any(text in s for s in selected if isinstance(s,str)):continue
        if len(text)<10 or re.search(r'[？?]$',text) or re.search(r'大家先说说|会议结束|到此结束',text):continue
        if re.fullmatch(r'(?:今天|本次).{0,8}主要讨论.{0,60}',text):continue
        label=(u['speaker']+'：') if u['speaker'] and not re.search(r'未确认|未知|分段|S\d+',u['speaker']) else ''
        items.append(dict(text=label+text,source_ids=[u['id']],literal_excerpt=True))
    if items:
        result['discussion_items']=items[:6]
        result['discussion_fallback']='literal_source_excerpts'
    return result

def merge_assignment_replies(sections,source):
    """Attach a nearby, unambiguous acceptance to its owner's actual task."""
    result=copy.deepcopy(sections);actions=result.get('actions',[]);removed=set();audit=[]
    vague=re.compile(r'^(?:尽快|及时|继续|抓紧)?(?:推进|跟进|处理|落实|执行|反馈)[。； ]*$')
    reply=re.compile(r'^(?:没问题|好的|可以|收到)[，,]\s*(完成后)?我会((?:尽快|及时|继续|抓紧)?)(推进|跟进|处理|落实|执行|反馈)[。]?$')
    for u in source_units(source):
        match=reply.fullmatch(u['text']);owner=u['speaker']
        if not match or not owner or re.search(r'未确认|未知|分段|S\d+',owner):continue
        prior=[a for a in actions if a.get('owner')==owner and a.get('source_ids') and 0<u['id']-max(a['source_ids'])<=4 and not vague.fullmatch(a['task'])]
        if len(prior)!=1:continue
        target=prior[0]
        target.setdefault('acceptance_evidence',[]).append(dict(source_id=u['id'],quote=u['text']))
        target['source_ids']=sorted(set(target['source_ids']+[u['id']]))
        target['evidence']=list(dict.fromkeys(target.get('evidence',[])+[u['text']]))
        if match[1] and match[3]=='反馈':
            extension=match[1]+match[2]+match[3]
            if extension not in target['task']:target['task']+='；'+extension
            proof=target.setdefault('field_evidence',{}).setdefault('task',dict(source_ids=[],quotes=[],status='supported'))
            proof['source_ids']=sorted(set(proof['source_ids']+[u['id']]))
            proof['quotes']=list(dict.fromkeys(proof['quotes']+[u['text']]))
        for index,a in enumerate(actions):
            if a is not target and a.get('owner')==owner and a.get('source_ids')==[u['id']] and vague.fullmatch(a['task']) and a.get('deadline')=='未明确':removed.add(index)
        target['fact_id']=hashlib.sha256((source+'\0'+owner+'|'+target['task']+'|'+str(target['source_ids'])).encode()).hexdigest()[:20]
        audit.append(dict(operation='merge_explicit_assignment_acceptance',owner=owner,source_id=u['id']))
    result['actions']=[a for i,a in enumerate(actions) if i not in removed]
    result['assignment_reply_audit']=audit
    if audit:
        from minutes_digest import summarize_verified
        result=summarize_verified(result,source)
    return result
