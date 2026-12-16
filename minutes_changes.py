"""Resolve explicit, literal later changes; not unrestricted semantic reasoning."""
import copy,re
from minutes_core import source_units,explicit_deadline
from minutes_fact_guard import uncertain_assignment

VERBS=r'(?:整理|准备|完成|编写|制作|排查|处理|检查|生成|提交|验证|审核|执行)'

def change_context_allowed(text):
    return not (uncertain_assignment(text) or re.search(r'如果|假如|要是|只有|除非|可能|似乎|预计|不取消|未取消|不停止|(?:尚未|还没)(?:决定|确认|取消|停止)|(?:只是|仅是|是我的|是个|作为).{0,8}(?:建议|提议)|(?:说|表示|转述|听说|据说|声称)[，：“"「]|[“”「」"]|不代表|暂定',text))

def change_events(source):
    events=[]
    for u in source_units(source):
        text=u['text']
        if not change_context_allowed(text):continue
        for clause in re.split(r'[，；。]',text):
            found=None
            m=re.fullmatch(r'(.{2,40}?)改由([\u4e00-\u9fff]{2,4})负责(?:.*)',clause)
            if m:found=dict(kind='reassign',topic=m[1],owner=m[2])
            if not found:
                m=re.fullmatch(r'(.{2,40}?)(?:任务)?(?:取消|停止)(?:了)?',clause) or re.fullmatch(r'(?:取消|停止)(.{2,40})',clause)
                if m:found=dict(kind='cancel',topic=m[1])
            if not found:
                m=re.fullmatch(r'(.{2,40}?)(?:改到|改为|延期到|推迟到|提前到)(.+)',clause)
                if m:
                    deadline=explicit_deadline(m[2])
                    if deadline!='未明确':found=dict(kind='reschedule',topic=m[1],deadline=deadline)
            if found:
                found['topic']=re.sub(r'^(?:今天|现在|本次|最后|会议)?(?:明确决定|决定|确认)[：:]?','',found['topic'])
                found['topic']=re.sub(r'^(?:这个|那个|这项|该项|本次的|本次)','',found['topic']).strip()
                events.append(dict(found,id=u['id'],quote=text,clause=clause,speaker=u['speaker']))
    return events

def task_keys(text,names):
    keys=[]
    for clause in re.split(r'[，；。]',text):
        clause=re.sub(r'\s+','',clause)
        for name in sorted(names,key=len,reverse=True):
            clause=re.sub(r'^'+re.escape(name)+r'[：:]','',clause)
            clause=re.sub(r'^(?:由)?'+re.escape(name)+r'(?:来)?负责','',clause)
        clause=re.sub(r'^(?:今天|本次|最后)?(?:决定|确认)(?:要)?','',clause)
        clause=re.sub(r'^我(?:负责|来|会)','',clause)
        if clause:keys.append(clause)
    return keys

def matches_topic(text,topic,names):
    # Allow one literal activity prefix only for a bare object. Do not equate
    # "审核客户反馈" with a change explicitly scoped to "整理客户反馈".
    return any(key==topic or re.fullmatch(VERBS+re.escape(topic),key) for key in task_keys(text,names))

def reconcile_sections(sections,source):
    result=copy.deepcopy(sections);units=source_units(source);events=change_events(source)
    names={u['speaker'] for u in units if u['speaker']};audit=[]
    result.setdefault('review_items',[])
    for kind in ['actions','decisions']:
        kept=[]
        for item in result.get(kind,[]):
            positions=item.get('source_ids',[])[:]
            if not positions:
                for q in item.get('evidence',[]):
                    positions.extend(u['id'] for u in units if q in u['text'] or q in (u['speaker']+'：'+u['text']))
            # No timeline inference from a model paraphrase or missing evidence.
            if not positions:kept.append(item);continue
            field='task' if kind=='actions' else 'text'
            later=[e for e in events if (e['id']>max(positions) or kind=='actions' and e['id']==max(positions)) and matches_topic(item[field],e['topic'],names)]
            semantic=[e for e in later if e['kind'] in ['cancel','reassign']]
            last=semantic[-1] if semantic else None
            if last and (last['kind']=='cancel' or kind=='actions' and last['owner']!=item['owner']):
                reason='后文明确取消或改派，旧条目已移出正文；新分工须有自身原文依据。'
                result['review_items'].append(dict(kind=kind,candidate=item,reason=reason,change_evidence=last))
                audit.append(dict(operation='remove_superseded',original=item,change=last));continue
            dates=[e for e in later if e['kind']=='reschedule']
            if kind=='actions' and dates:
                e=dates[-1];previous=item['deadline'];item['deadline']=e['deadline']
                item['evidence']=list(dict.fromkeys(item.get('evidence',[])+[e['quote']]))
                audit.append(dict(operation='update_deadline',previous_deadline=previous,change=e))
            kept.append(item)
        result[kind]=kept
    # A source selector and literal recovery may select the same pledge twice.
    # Remove only identical source records before testing unique restatements.
    distinct=[];seen=set();source_dedup=[]
    for a in result.get('actions',[]):
        key=(a['task'],a['owner'],a['deadline'],tuple(a.get('source_ids',[])),tuple(a.get('evidence',[])))
        if key in seen:source_dedup.append(dict(operation='same_source_assignment_once',source_ids=a.get('source_ids',[])));continue
        seen.add(key);distinct.append(a)
    result['actions']=distinct;result['source_dedup_audit']=source_dedup
    aliases={}
    for item in result.get('actions',[]):
        owner=item.get('owner','未明确')
        m=re.fullmatch(r'(.{2,40}?)(?:改)?由'+re.escape(owner)+r'负责',item['task'])
        if m and owner!='未明确':aliases[id(item)]=m[1]
    final_actions=[]
    for item in result.get('actions',[]):
        if id(item) in aliases:
            targets=[a for a in result['actions'] if id(a) not in aliases and a['owner']==item['owner'] and (item['deadline']=='未明确' or item['deadline']==a['deadline']) and matches_topic(a['task'],aliases[id(item)],names)]
            if len(targets)==1:
                # Keep the pledge's timeline anchor. Restatements remain audit
                # evidence and must not shift the original deadline's position.
                targets[0].setdefault('assignment_restatements',[]).append(copy.deepcopy(item))
                audit.append(dict(operation='merge_assignment_restatement',original=item,retained_task=targets[0]['task']));continue
        final_actions.append(item)
    result['actions']=final_actions
    result['change_events']=events;result['change_audit']=audit
    result['global_change_check']='explicit_literal_changes_v1'
    if audit:
        summary=[i['text'] for i in result.get('decisions',[])]+[i['task'] for i in result.get('actions',[])]
        result['summary']='；'.join(dict.fromkeys(summary[:3]))
    return result
