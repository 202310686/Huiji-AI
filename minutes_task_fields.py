"""Field-level literal provenance, independent of model-written identities."""
import copy,hashlib,re
from minutes_core import source_units,explicit_owner

def concise_task(text,names):
    parts=[]
    for clause in text.split('；'):
        clause=re.sub(r'^我(?:负责|来|会)','',clause).strip('。；， ')
        for name in sorted(names,key=len,reverse=True):
            clause=re.sub(r'^(?:由)?'+re.escape(name)+r'(?:来)?负责','',clause)
        parts.append(clause)
    return '；'.join(dict.fromkeys(parts))

def bind_task_fields(sections,source):
    from minutes_changes import change_events,matches_topic
    result=copy.deepcopy(sections);units=source_units(source);names={u['speaker'] for u in units if u['speaker']}
    changes=change_events(source)
    def proof(records,status='supported'):
        return dict(source_ids=sorted({i for i,_ in records}),quotes=list(dict.fromkeys(q for _,q in records)),status=status if records else 'not_stated')
    for a in result.get('actions',[]):
        records=[]
        for u in units:
            for q in a.get('evidence',[]):
                labelled=(u['speaker']+'：' if u['speaker'] else '')+u['text']
                if q not in u['text'] and q not in labelled:continue
                if u['id'] not in a.get('source_ids',[]) and not any(e['id']==u['id'] and e['kind']=='reschedule' and e['quote']==q and e['deadline']==a['deadline'] and matches_topic(a['task'],e['topic'],names) for e in changes):continue
                records.append((u,q))
        owners=[];tasks=[];dates=[];scopes=[];unknown_owners=[]
        for u,q in records:
            unknown=re.search(r'(?:负责人|责任人)(?:和(?:截止|完成)?时间)?下次再定',u['text'])
            if unknown:
                if a['owner']=='未明确':unknown_owners.append((u['id'],unknown[0]))
                if a['deadline']=='未明确' and '时间' in unknown[0]:dates.append((u['id'],unknown[0]))
            for clause in re.split(r'[，；。]',q):
                if explicit_owner(clause,u['speaker'])==a['owner'] and a['owner']!='未明确':
                    owners.append((u['id'],clause));tasks.append((u['id'],clause))
                if a['deadline']!='未明确' and a['deadline'] in clause and not re.search(r'不|没|未|可能|预计|争取',clause):
                    dates.append((u['id'],clause))
                    tail=clause.split(a['deadline'],1)[1]
                    if re.fullmatch(r'(?:提交|提供|给出|交付).{2,80}',tail):scopes.append((u['id'],tail))
                elif a['deadline']=='未明确' and re.search(r'(?:时间|日期).{0,8}(?:未定|不定|不能确定|无法确定|不确定)',clause):dates.append((u['id'],clause))
        from minutes_context import continued_pledge
        continued=continued_pledge(a,units)
        if continued:
            tasks.extend((p['source_id'],p['quote']) for p in continued['parts'])
        for extension in a.get('literal_extensions',[]):
            u=next((u for u in units if u['id']==extension.get('source_id')),None);quote=extension.get('quote')
            if u and isinstance(quote,str) and quote in u['text'] and quote in a['task'] and (explicit_owner(u['text'],u['speaker'])==a['owner'] or extension.get('kind')=='delivery_object' and u['speaker']==a['owner'] and owners):tasks.append((u['id'],quote))
        acceptance=a.get('deadline_acceptance',{})
        if acceptance.get('deadline')==a['deadline']:
            for key,textkey in [('question_id','question'),('answer_id','answer')]:
                u=next((u for u in units if u['id']==acceptance.get(key)),None)
                if u and u['text']==acceptance.get(textkey):dates.append((u['id'],u['text']))
        original=a['task'];a['task']=concise_task(original,names|{a['owner']})
        if scopes:
            a['deadline_scope']='；'.join(dict.fromkeys(q for _,q in scopes))
            if a['deadline_scope'] not in a['task']:a['task']+='；'+a['deadline_scope']
            tasks.extend(scopes)
        a['field_evidence']=dict(task=proof(tasks or [(u['id'],q) for u,q in records]),owner=proof(unknown_owners,'explicitly_unknown') if unknown_owners else proof(owners),deadline=proof(dates,'explicitly_unknown' if a['deadline']=='未明确' else 'supported'))
        anchor=','.join(map(str,a.get('source_ids',[])))+'|'+a['owner']+'|'+a['task']
        a['fact_id']=hashlib.sha256((source+'\0'+anchor).encode('utf8')).hexdigest()[:20]
    seen=set();unique=[]
    for a in result.get('actions',[]):
        if a['fact_id'] in seen:continue
        seen.add(a['fact_id']);unique.append(a)
    result['actions']=unique
    return result
