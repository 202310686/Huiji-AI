"""Bounded, literal acceptance and same-turn task continuations."""
import copy,re
from minutes_core import source_units,explicit_owner,explicit_deadline

UNKNOWN=re.compile(r'未知|未确认|未明确|分段|S\d+')
LIMITED=re.compile(r'如果|假如|要是|除非|可能|争取|尽量|不保证|不能保证|不一定|但是|不过|建议|提议|转述|据说|听说|看情况|原则上|需要确认|待确认|得问|要问|先问|[“”「」"]')

def literal_extensions(unit,owner):
    """Only conjunctive work in the SAME explicit first-person pledge."""
    text=unit['text']
    if unit['speaker']!=owner or UNKNOWN.search(owner) or LIMITED.search(text) or re.search(r'[？?]',text):return []
    clauses=re.split(r'[，；。]',text);seen=False;found=[]
    for index,clause in enumerate(clauses):
        if re.match(r'^我(?:负责|来|会)',clause) and explicit_owner(clause,owner)==owner:seen=True;continue
        if not seen:continue
        if re.match(r'^(?:再|并且|并|同时|还)(?:给.{1,12})?(?:整理|准备|配|附|记录|检查|提交|提供|收集|补充|核对|制作|制定)',clause):
            if re.search(r'不|没|未|由|负责|交给|再让',clause):break
            if re.search(r'(?:一[份件]|[份件])(?:呃|嗯)?$',clause) and index+1<len(clauses):
                noun=clauses[index+1]
                if 2<=len(noun)<=20 and not re.search(r'我|你|他|她|不|没|未|如果|建议|负责|提交|完成',noun) and clause+'，'+noun in text:clause+='，'+noun
            if 5<=len(clause)<=100:found.append(clause)
        else:break
    return found

def enrich_dialogue(sections,source):
    result=copy.deepcopy(sections);units=source_units(source);by_id={u['id']:u for u in units};audit=[]
    for a in result.get('actions',[]):
        from minutes_context import continued_pledge
        continued=continued_pledge(a,units)
        if continued:
            a['task']=continued['task']
            a['utterance_continuation']=continued['parts']
            audit.append(dict(operation='same_speaker_literal_utterance_continuation',source_ids=[p['source_id'] for p in continued['parts']]))
        extensions=[]
        for identifier in a.get('source_ids',[]):
            u=by_id.get(identifier)
            if not u:continue
            for text in literal_extensions(u,a['owner']):
                if text not in a['task']:
                    a['task']+='；'+text
                    extensions.append(dict(source_id=identifier,quote=text))
        if extensions:
            a['literal_extensions']=extensions
            audit.append(dict(operation='same_turn_explicit_task_continuation',source_ids=sorted({p['source_id'] for p in extensions})))
        # A dated "一起提交" can refer to the literal noun phrase in this
        # same known speaker's immediately preceding utterance.
        date=a.get('deadline','未明确')
        if date!='未明确' and re.fullmatch(r'(?:我)?'+re.escape(date)+r'(?:一起)?(?:提交|交付)[。]?',a['task']):
            ids=a.get('source_ids',[]);u=by_id.get(min(ids)) if ids else None;previous=by_id.get(u['id']-1) if u else None
            if previous and previous['speaker']==a['owner'] and u['speaker']==a['owner'] and not UNKNOWN.search(a['owner']) and u['turn']-previous['turn']<=1:
                match=re.fullmatch(r'(?:可以[，,])?([^。；，]{4,70})[。]?',previous['text'])
                if match and re.search(r'录音|稿|报告|资料|清单|文档|文件|材料',match[1]) and not LIMITED.search(match[1]) and not re.search(r'我|你|他|她|不|没|未|负责|[？?]',match[1]):
                    obj=match[1];a['task']=re.sub(r'一起(?=提交|交付)','',a['task']).rstrip('。')+obj
                    a['source_ids']=sorted(set(ids+[previous['id']]))
                    a['evidence']=list(dict.fromkeys(a['evidence']+[previous['text']]))
                    a.setdefault('literal_extensions',[]).append(dict(source_id=previous['id'],quote=obj,kind='delivery_object'))
                    audit.append(dict(operation='same_speaker_explicit_delivery_object',source_ids=[previous['id'],u['id']]))
    for q,answer in zip(units,units[1:]):
        if not q['speaker'] or not answer['speaker'] or q['speaker']==answer['speaker'] or UNKNOWN.search(q['speaker']+answer['speaker']):continue
        date=explicit_deadline(q['text'])
        if date=='未明确' or LIMITED.search(q['text']+answer['text']):continue
        # An explicit deadline question followed by a direct affirmative reply.
        if not re.search(r'(?:准备好|整理好|提交|交付|完成)(?:可以吗|行吗|能做到吗)[？?]$',q['text']):continue
        if not re.match(r'^(?:可以|没问题|好的|行|确认)(?:[，。；]|$)',answer['text']):continue
        if re.search(r'不|没(?!问题)|未|晚点|再说|再定|再讨论|不同意|[？?]',answer['text']):continue
        # Never borrow a date through an unrelated topic or ambiguous task list.
        candidates=[a for a in result.get('actions',[]) if a.get('owner')==answer['speaker'] and a.get('source_ids') and 0<q['id']-max(a['source_ids'])<=3]
        if len(candidates)!=1:continue
        a=candidates[0]
        if a.get('deadline') not in ['未明确',date]:continue
        deictic=bool(re.match(r'^(?:那)?(?:这份|那份|这些|这批)(?:材料|文件|录音|文字稿|报告|资料)你?',q['text']))
        task=re.sub(r'符合(?:这个)?要求的|对应的|[，；。\s]','',a['task'])
        question=re.sub(r'[，；。\s]','',q['text'])
        literal=any(task[i:i+4] in question for i in range(max(0,len(task)-3)))
        if not deictic and not literal:continue
        # A later qualification in the same answer invalidates bare acceptance.
        following=by_id.get(answer['id']+1)
        if following and following['speaker']==answer['speaker'] and following['turn']<=answer['turn']+1 and (LIMITED.search(following['text']) or re.search(r'不接|不能|不行|不可以',following['text'])):continue
        otherdate=explicit_deadline(answer['text'])
        if otherdate not in ['未明确',date]:continue
        a['deadline']=date;a['source_ids']=sorted(set(a['source_ids']+[q['id'],answer['id']]))
        a['evidence']=list(dict.fromkeys(a.get('evidence',[])+[q['text'],answer['text']]))
        a['deadline_acceptance']=dict(question_id=q['id'],answer_id=answer['id'],deadline=date,question=q['text'],answer=answer['text'])
        audit.append(dict(operation='adjacent_explicit_deadline_acceptance',owner=a['owner'],source_ids=[q['id'],answer['id']]))
    result['dialogue_audit']=audit
    return result
