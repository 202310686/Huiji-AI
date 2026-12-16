"""Conservative evidence gates; not a general semantic entailment classifier."""
import copy,re
from minutes_core import source_units,explicit_owner,explicit_deadline

def without_timing_uncertainty(text):
    # A confirmed assignment can have an unknown deadline. Keep other modal
    # language (if, not accepted, owner undecided) intact.
    return re.sub(r'(?:完成|提交|交付|截止)?(?:时间|日期|期限)(?:目前|暂时|现在|还)?(?:尚)?(?:未定|待定|还没定|不能确定|无法确定|不确定)(?!(?:的情况下|情况下|时|则|才))','',text)

def uncertain_assignment(text):
    # Check the whole located sentence so short citations cannot drop a
    # proposal/report prefix. "检查建议" remains a legitimate task object.
    return bool(re.search(r'[？?]|(?:^|[，；。：])\s*(?:我)?(?:建议|提议|考虑|希望|打算)|(?:说|表示|提到|转述|声称|听说|据说).{0,24}(?:我|由|负责|承担)',text))

def guard_sections(sections,source,warnings,bound_source_ids=False):
    from minutes_readability import has_deferral
    from minutes_assignments import split_multi_assignments
    result=split_multi_assignments(sections,source) if bound_source_ids else copy.deepcopy(sections)
    review=[];units=source_units(source);discussion_excerpts=[]
    def quarantine(kind,item,reason):
        review.append(dict(kind=kind,candidate=item,reason=reason))
        warnings.append(reason)
    def valid(item):return all(q in source for q in item['evidence'])
    def context(item):
        found=[]
        for q in item['evidence']:
            for u in units:
                if bound_source_ids and u['id'] not in item.get('source_ids',[]):continue
                labelled=(u['speaker']+'：' if u['speaker'] else '')+u['text']
                if q in u['text'] or q in labelled:found.append(u)
        return found
    tentative=r'待确定|待确认|下次再(?:定|讨论)|下一版再讨论|今天不(?:决定|确定)|先作为建议|尚未确定|还没定|未定|待定|如果|假如|要是'
    # Classification errors must not hide an explicit pledge in a non-task
    # section. Promote only literal pledges, then apply the same action gate.
    for section in ['decisions','pending']:
        remaining=[]
        for item in result.get(section,[]):
            owners=set()
            if valid(item):
                for u in context(item):
                    if re.search(tentative,without_timing_uncertainty(u['text'])) or uncertain_assignment(u['text']) or has_deferral(u['text']):continue
                    for q in item['evidence']:
                        labelled=(u['speaker']+'：' if u['speaker'] else '')+u['text']
                        if q not in u['text'] and q not in labelled:continue
                        literal=q[len(u['speaker'])+1:] if u['speaker'] and q.startswith(u['speaker']+'：') else q
                        owner=explicit_owner(literal,u['speaker'])
                        if owner!='未明确' and not re.search(r'未确认|未知|分段\d+|S\d+',owner):owners.add(owner)
            if len(owners)==1:
                promoted=dict(task='；'.join(item['evidence']),owner=next(iter(owners)),deadline=explicit_deadline('。'.join(item['evidence'])),evidence=item['evidence'])
                if bound_source_ids:promoted['source_ids']=item['source_ids']
                result['actions'].append(promoted)
                warnings.append('一项明确分工原句从非任务分类恢复到待办，并重新校验责任人。')
            else:remaining.append(item)
        result[section]=remaining
    for key in ['decisions','actions','pending']:
        accepted=[]
        for item in result.get(key,[]):
            if not valid(item):
                quarantine(key,item,'引用与原文不匹配，候选未纳入正文。');continue
            quotes='。'.join(item['evidence']);ctx=context(item)
            if bound_source_ids and key in ['actions','decisions']:
                from minutes_coverage import context_limited,HEADER_LABELS
                if any(u['speaker'] in HEADER_LABELS for u in ctx):
                    quarantine(key,item,'会议属性不是说话人，不能据此确认责任或决定。');continue
                if any(context_limited(units,u) for u in ctx):
                    quarantine(key,item,'前文含条件、举例或建议限定，不能独立视为明确承诺。');continue
                if key=='actions' and re.search(r'(?:负责|承担)的(?:不是|并非)',quotes):
                    quarantine(key,item,'原文对任务内容作了否定修正，需核对实际任务，未发布截断半句。');continue
            # Inspect full located sentences, not only a short fragment chosen
            # by the model, which may have dropped a preceding condition.
            surrounding='。'.join(u['text'] for u in ctx)
            if key=='decisions':
                # A pending item cannot become a decision merely because it
                # contains the character sequence 确定. Preserve its evidence.
                if re.search(r'待确定|待确认|待定|下次再定',surrounding):
                    pending=copy.deepcopy(item)
                    if not any(p.get('evidence')==pending.get('evidence') for p in result['pending']):result['pending'].append(pending)
                    warnings.append('一项待定事项从明确结论移至待确认，保留原文依据。')
                    continue
                from minutes_context import review_description
                preceding=[u['text'] for u in units for current in ctx if current['id']-2<=u['id']<current['id'] and u['speaker']==current['speaker'] and (u['turn']==current['turn'] or current['turn']-2<=u['turn']<current['turn'])]
                fragment=bool(re.fullmatch(r'(?:今天|本次|已经|已)?(?:确定|决定|确认)的.{1,12}[。]?',quotes))
                new_decision=bool(re.match(r'^(?:今天|现在|本次|会议)?(?:明确决定|决定|确认)(?!的)',surrounding))
                if review_description(surrounding) or (not new_decision and any(review_description(t) for t in preceding)) or fragment:
                    quarantine(key,item,'检查说明、引用的决定用语或不完整标题不能独立确认为会议结论。');continue
                from minutes_changes import change_events
                cancellations=[e for e in change_events(source) if e['kind']=='cancel' and e['id'] in {u['id'] for u in ctx} and e['clause'] in quotes]
                if cancellations:
                    item=copy.deepcopy(item);item['evidence']=list(dict.fromkeys(e['clause'] for e in cancellations));item['text']='；'.join(item['evidence'])
                else:
                    affirmative=r'决定|确认|同意|确定|(?:表决|审议|审核|一致)(?:一致)?通过|通过(?:该|此|本|这项)?(?:方案|议案|决议|预算|计划|申请)|暂不(?:采购|购买)|先不买|不采购'
                    denied=r'(?:不|未|没|无法|不能|尚未).{0,3}(?:决定|确认|确定|通过|同意)'
                    if not ctx or uncertain_assignment(surrounding) or re.search(tentative+r'|[？?]|是否|要不要|建议|'+denied,surrounding) or has_deferral(surrounding) or (not re.search(affirmative,quotes) and not (bound_source_ids and item.get('source_requirement'))):
                        quarantine(key,item,'缺少明确已决定的原文依据，候选结论待核对。');continue
                    item=copy.deepcopy(item);item['text']='；'.join(item['evidence'])
            elif key=='pending':
                time_unknown=r'(?:时间|日期).{0,8}(?:不定|没定)'
                if not (has_deferral(quotes) or re.search(tentative+r'|[？?]|是否|要不要|待讨论|未明确|不能确定|不确定|'+time_unknown,quotes)):
                    quarantine(key,item,'引用未明确表达未定事项或可能是残句，候选待核对。');continue
                item=copy.deepcopy(item);item['text']='；'.join(item['evidence'])
                if re.search(time_unknown,quotes):
                    clauses=[c for q in item['evidence'] for c in re.split(r'[，；。]',q) if re.search(time_unknown,c)]
                    if clauses:item['text']='；'.join(clauses);item['evidence']=clauses
            else:
                # First-person promises only bind the speaker of the matched turn.
                # A name being present in a speaker label is not a promise.
                owners=set();assignments=[]
                for q in item['evidence']:
                    for u in ctx:
                        labelled=(u['speaker']+'：' if u['speaker'] else '')+u['text']
                        if q not in u['text'] and q not in labelled:continue
                        if re.search(tentative,without_timing_uncertainty(u['text'])) or uncertain_assignment(u['text']) or has_deferral(u['text']):continue
                        literal=q
                        if u['speaker'] and literal.startswith(u['speaker']+'：'):literal=literal[len(u['speaker'])+1:]
                        # Only a commitment inside this quoted clause can bind
                        # its task. Do not borrow one from the rest of the turn.
                        for clause in re.split(r'[，；。]',literal):
                            owner=explicit_owner(clause,u['speaker'])
                            if owner!='未明确' and not re.search(r'未确认|未知|分段\d+|S\d+',owner):
                                owners.add(owner);assignments.append((owner,clause,literal))
                if not owners and len(item['task'].strip())>=4:
                    # Recover a short citation only when the proposed task is
                    # itself a literal substring of an explicit pledge clause
                    # in the same located sentence. No fuzzy task matching.
                    for u in ctx:
                        if re.search(tentative,without_timing_uncertainty(u['text'])) or uncertain_assignment(u['text']) or has_deferral(u['text']):continue
                        for clause in re.split(r'[，；。]',u['text']):
                            if item['task'].strip() not in clause:continue
                            owner=explicit_owner(clause,u['speaker'])
                            if owner!='未明确' and not re.search(r'未确认|未知|分段\d+|S\d+',owner):
                                owners.add(owner);assignments.append((owner,clause,clause))
                directive=bool(re.search(r'(?:^|[。；])\s*(?:[^：。]{1,24}：)?(?:请|务必|需要|安排)',quotes))
                if bound_source_ids and directive:
                    surrounding=re.sub(r'(?:负责人|责任人)(?:和(?:截止|完成)?时间)?下次再定','',surrounding)
                if re.search(tentative,without_timing_uncertainty(surrounding)) or uncertain_assignment(surrounding) or has_deferral(surrounding) or (not owners and not directive) or len(owners)>1:
                    for u in ctx:
                        if len(u['text'])>=12 and re.search(r'验证|检查|测试|整理|处理|讨论|准备|生成',u['text']) and not re.search(r'(?:这个|那个|以及|还有|和|并)[。！？!?]?$',u['text']):
                            discussion_excerpts.append((u['speaker']+'：' if u['speaker'] else '')+u['text'])
                    quarantine(key,item,'没有明确任务承诺或指派依据；发言人不能直接作为责任人。');continue
                expected=next(iter(owners)) if len(owners)==1 else '未明确'
                if item['owner']!=expected:
                    warnings.append(f'责任人“{item["owner"]}”缺少相符依据，已按明确原文标为“{expected}”。')
                    item=copy.deepcopy(item);item['owner']=expected
                else:item=copy.deepcopy(item)
                # Publish source wording, never unchecked model paraphrases.
                task_clauses=[c for owner,c,_ in assignments if owner==expected]
                item['task']='；'.join(dict.fromkeys(task_clauses)) if task_clauses else '；'.join(item['evidence'])
                confirmed='。'.join(dict.fromkeys(q for owner,_,q in assignments if owner==expected)) if assignments else quotes
                if bound_source_ids and len({u['turn'] for u in ctx})==1:
                    for q in item['evidence']:
                        date=explicit_deadline(q)
                        if date!='未明确' and re.fullmatch(r'[\s。；，]*(?:完成|提交|交付|截止)?[\s。；，]*',q.replace(date,'')):
                            confirmed+='。'+q
                if bound_source_ids:
                    from minutes_source_facts import source_deadline
                    item['deadline']=source_deadline(quotes)
                elif item['deadline']!='未明确' and (item['deadline'] not in confirmed or re.search(r'不|没|未|不能|无法',confirmed)):
                    item['deadline']=explicit_deadline(confirmed)
            accepted.append(item)
        result[key]=accepted
    # The free-form abstract can reintroduce wrong names or reverse a task.
    # Keep it in raw_extraction only; use verified source excerpts for display.
    summary=[i['text'] for i in result['decisions']]+[i['task'] for i in result['actions']]
    result['summary']='；'.join(dict.fromkeys(summary[:3]))
    if not result['summary'] and discussion_excerpts:
        result['summary']='原文讨论摘录（不代表已决定或已分工）：'+'；'.join(list(dict.fromkeys(discussion_excerpts))[:3])
    result['summary_method']='source_excerpt'
    result['review_items']=review
    return result
