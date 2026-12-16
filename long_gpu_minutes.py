"""Evidence-first long GPU minutes, with one final whole-meeting organization."""
import copy,json,math,re,time
VERSION='long-gpu-evidence-v2-20261109'
MODEL='qwen3:8b-q4_K_M'
CONTEXT=32768

class UnsupportedPoint(ValueError):
    pass

def applies(source,model,gpu):
    if not gpu or model!=MODEL or not isinstance(source,str):return False
    from minutes_quality import fits_context
    return not fits_context(source)
def normalize(source):
    from minutes_source_catalog import catalogue
    if not isinstance(source,str) or not source.strip() or len(source)>50000:raise ValueError('会议原文需为1至50000字，不会截断。')
    rows=catalogue(source)
    return '\n'.join((r['speaker']+'：' if r['speaker'] else '')+r['text'] for r in rows)
def windows(source,limit=2600):
    import minutes_quality as q
    rows=q.source_rows(source);out=[];first=0
    while first<len(rows):
        last=first
        while last<len(rows) and sum(len(r['line'])+1 for r in rows[first:last+1])<=limit:last+=1
        if last==first:raise ValueError('存在超长单句，未静默截断；请补充分句后重试。')
        a=max(0,first-2);b=min(len(rows),last+2);group=rows[a:b]
        out.append(dict(source='\n'.join(r['line'] for r in group),mapping={i+1:r['id'] for i,r in enumerate(group)},primary=list(range(first+1,last+1))))
        first=last
    if [i for w in out for i in w['primary']]!=list(range(1,len(rows)+1)):raise ValueError('原文覆盖检查失败。')
    return out

def rebase(value,mapping):
    if isinstance(value,dict):
        for key,child in value.items():
            if key in {'source_ids','quality_source_refs','refs','time_refs','summary_source_ids','metadata_refs','quality_refs'} and isinstance(child,list) and all(type(i) is int for i in child):
                if any(i not in mapping for i in child):raise ValueError('窗口引用无法映射到整场原文。')
                value[key]=[mapping[i] for i in child]
            elif key in {'focus_ref','start_ref','end_ref'} and type(child) is int:
                if child not in mapping:raise ValueError('窗口定位引用无效。')
                value[key]=mapping[child]
            else:rebase(child,mapping)
    elif isinstance(value,list):
        for child in value:rebase(child,mapping)

def token_estimate(text):
    # Conservative multilingual estimate, used before requests, never truncation.
    cjk=sum(ord(c)>127 for c in text)
    return int(cjk*1.5+(len(text)-cjk)/3)+128

def bounded(payload):
    payload=copy.deepcopy(payload);payload.setdefault('options',{})['num_ctx']=CONTEXT
    payload['huiji_long_meeting']=True
    prompt=json.dumps(payload.get('messages',[]),ensure_ascii=False)+json.dumps(payload.get('format',{}),ensure_ascii=False)
    if token_estimate(prompt)+payload['options'].get('num_predict',4096)+512>CONTEXT:
        raise ValueError('当前整理请求超出安全上下文预算，已保留完成步骤；未截断原文或候选。')
    return payload

def unique(items,fields):
    result=[];seen={}
    for original in items:
        item=copy.deepcopy(original);key=tuple(re.sub(r'[\s，,。；;]','',str(item.get(f,''))) for f in fields)
        if key in seen:
            old=seen[key]
            for f in ['source_ids','quality_source_refs','refs','evidence']:
                old[f]=list(dict.fromkeys(old.get(f,[])+item.get(f,[])))
        else:seen[key]=item;result.append(item)
    return result

def dedupe_commitments(items):
    seen={};out=[]
    for original in items:
        item=copy.deepcopy(original);quote=re.sub(r'^[^：:]{1,20}[：:]', '',item.get('task_quote','')).strip()
        quote=re.sub(r'^(?:可以|好的)[，,]?','',quote)
        key=(re.sub(r'[\s，,。；;]','',quote),re.sub(r'[\s，,。；;]','',item.get('task','')),item.get('owner'),item.get('deadline'),item.get('status'))
        if not key[0] or key not in seen:seen[key]=item;out.append(item);continue
        old=seen[key]
        old['all_commitment_refs']=list(dict.fromkeys(old.get('all_commitment_refs',old.get('refs',[]))+item.get('refs',[])))
    def key(item):
        text=item.get('task','');owner=item.get('owner','')
        text=re.sub(r'^'+re.escape(owner)+r'(?:[：:]|将|会|继续)?','',text)
        text=re.sub(r'^(?:我(?:会|负责|将|来)|继续|先)','',text)
        return re.sub(r'[\s，,。；;]','',text)
    removed=set()
    for a,small in enumerate(out):
        x=key(small)
        if len(x)<7:continue
        for b,large in enumerate(out):
            y=key(large)
            if a==b or b in removed or not x or x==y or x not in y:continue
            if all(small.get(k)==large.get(k) for k in ['owner','deadline','status']):
                large.setdefault('subsumed_task_candidates',[]).append(small);removed.add(a);break
    return [item for i,item in enumerate(out) if i not in removed]

def dedupe_decisions(items):
    seen={};out=[]
    for original in items:
        item=copy.deepcopy(original);quote=re.sub(r'^[^：:]{1,20}[：:]', '',item.get('quote','')).strip()
        quote=re.sub(r'^(?:可以|好的)[，,]?','',quote)
        key=(re.sub(r'[\s，,。；;]','',quote),item.get('decision_category'))
        if key[0] and key in seen:
            kept=seen[key]
            # Keep every original fact when the same source sentence carries
            # several decisions. The complete literal quote preserves their
            # scope; the normal independent source auditor still checks it.
            if re.sub(r'[\s，,。；;]','',kept.get('text',''))!=re.sub(r'[\s，,。；;]','',item.get('text','')):
                kept.setdefault('combined_source_decisions',[]).append(copy.deepcopy(item))
                kept['text']='；'.join(dict.fromkeys([kept['text'].strip('。；; '),item['text'].strip('。；; ')]))
            for field in ['refs','quality_source_refs','source_ids']:
                kept[field]=list(dict.fromkeys(kept.get(field,[])+item.get(field,[])))[:8]
            continue
        seen[key]=item;out.append(item)
    return out

def harmonize_decisions(result,call):
    items=result['minutes_sections']['decisions']
    groups=[(index,item) for index,item in enumerate(items) if item.get('combined_source_decisions')]
    if not groups:return items
    ids=[index for index,item in groups]
    props=dict(id=dict(type='integer',enum=ids),text=dict(type='string',minLength=1,maxLength=600))
    payload=dict(model=result['model'],messages=[dict(role='system',content='将同一原句的多种决议改写去重，保留不同决定、条件、范围及限制。每个id恰好返回一次。只能依据输入原句和候选内容，不能增加事实。不得只输出“这个必须做”“这个规则”等失去指代对象的短句，应保留候选中明确的对象。重复同义表达合为一句，不同事实完整保留。不要改变暂缓、否决或条件。'),dict(role='user',content=json.dumps([dict(id=index,quote=item['quote'],candidate=item['text']) for index,item in groups],ensure_ascii=False))],format=dict(type='object',properties=dict(items=dict(type='array',minItems=len(ids),maxItems=len(ids),items=dict(type='object',properties=props,required=list(props),additionalProperties=False))),required=['items'],additionalProperties=False),think=False,stream=True,options=dict(num_predict=4096,temperature=0,seed=0))
    raw,final=call(bounded(payload))
    if not final.get('done') or final.get('done_reason')=='length':raise ValueError('决议去重未完整结束，原纪要保留。')
    edits=json.loads(raw)['items']
    if sorted(item['id'] for item in edits)!=sorted(ids):raise ValueError('决议去重遗漏或重复，原纪要保留。')
    for edit in edits:
        item=items[edit['id']];original=item['text'];merged=edit['text']
        # Reject loss of explicit numbers and named participants before the
        # normal independent source audit handles factual support.
        required=set(re.findall(r'\d+(?:\.\d+)?',original))
        if not required.issubset(set(re.findall(r'\d+(?:\.\d+)?',merged))):continue
        item['premerge_decision_text']=original;item['text']=merged
    return items

def evidence_packet(result):
    """All verified items are included; raw references remain available for audit."""
    sections=result['minutes_sections'];packet={}
    for kind in ['discussion_items','actions','decisions','pending']:
        packet[kind]=[{k:v for k,v in item.items() if k in {'title','text','task','owner','deadline','status','quality_source_refs','quote','task_quote'}} for item in sections.get(kind,[])]
    packet['coverage']=result['long_processing']['coverage']
    return json.dumps(packet,ensure_ascii=False,separators=(',',':'))

def summary_evidence_rows(rows,wanted,limit=11000):
    """Retrieve source evidence, never generate or auto-approve factual claims."""
    def grams(text):
        text=re.sub(r'[^\w\u4e00-\u9fff]','',text.lower())
        return {text[i:i+3] for i in range(max(0,len(text)-2))}
    keys=grams(wanted)
    scored=sorted(rows,key=lambda row:len(grams(row['text'])&keys)/max(1,len(grams(row['text'])))**.5,reverse=True)
    # Preserve closing commitments and source order; only evidence retrieval is
    # bounded. Every input row was already extracted and independently audited.
    selected={r['id']:r for r in rows[:2]+rows[-8:]};size=sum(len(r['line'])+12 for r in selected.values())
    for row in scored:
        cost=len(row['line'])+12
        if row['id'] not in selected and size+cost<=limit:selected[row['id']]=row;size+=cost
    return [selected[i] for i in sorted(selected)]

def final_call(result,call):
    """Organization uses the full verified ledger; auditing uses original quotes."""
    import minutes_quality as q
    rows=q.source_rows(result['source_text'])
    from minutes_changes import change_events
    changes={e['id'] for e in change_events(result['source_text'])}
    def invoke(payload):
        payload=copy.deepcopy(payload);properties=payload.get('format',{}).get('properties',{});anchored=False
        if 'groups' in properties or set(properties) in ({'meeting_info'},{'chapters'}):
            # No claim that a compact ledger is the complete raw transcript.
            index=[dict(id=i,title=item['title'],refs=item['quality_source_refs']) for i,item in enumerate(result['minutes_sections']['discussion_items'],1)]
            payload['messages'][0]['content']+='\n本步骤输入是覆盖全场并经过原文核验的事实账本，不是全部逐字稿。仅组织这些事实，不推断账本之外内容。保留结尾安排和所有议题。章节按原文行号阶段排列；没有依据的字段留未明确。特别注意：groups.members才使用讨论索引id；所有refs、summary_refs、topic_refs、type_refs只能使用账本quality_source_refs中的原文全局行号，绝不能填讨论索引id。每一条总结事实必须由所选refs真正支持，总结需引用前、中、后段相应原文；最多8条引用无法支持的细节不要加入总结。'
            payload['options']['num_predict']=min(8192,max(payload['options'].get('num_predict',4096),6144))
            if 'groups' in properties:properties['groups']['maxItems']=min(len(index),12 if len(result['source_text'])>14000 else 7)
            if 'chapters' in properties:properties['chapters'].update(minItems=0,maxItems=0)
            payload['messages'][1]['content']='全部已核验事实账本：\n'+evidence_packet(result)+'\n讨论索引：\n'+json.dumps(index,ensure_ascii=False)+'\n原文行号范围：1～'+str(len(rows))
            if set(properties)=={'meeting_info'}:
                # Repair prose against actual transcript rows, not a ledger whose
                # internal indexes can be mistaken for source citations.
                from minutes_metadata import INSTRUCTIONS
                wanted=' '.join(item.get('text','') for item in result['minutes_sections'].get('review_items',[]) if isinstance(item,dict))
                wanted+=' '+ ' '.join(d.get('text','') for d in result['minutes_sections']['discussion_items'])
                selected=summary_evidence_rows(rows,wanted)
                payload['messages'][0]['content']='你是会议记录员。输入是原始转写的证据行，行首编号是原文全局行号。只输出meeting_info，概括实际主要问题、最终决定、分工及结尾安排，最多250字。先选择最多8句真正支持总结的原文行号，再写这些原句能支持的总结，不添加未引用的细节。不得把建议写成决定。未知时间和记录人员填写未明确。'+INSTRUCTIONS
                payload['messages'][1]['content']='原始转写证据（全局编号；不是讨论索引）：\n'+q.numbered_source(selected)
                for key in ['topic_refs','time_refs','recorder_refs','summary_refs','type_refs']:
                    properties['meeting_info']['properties'][key]['items']={'type':'integer','enum':[r['id'] for r in selected]}
                payload['options']['num_predict']=2048
                anchored=True
                proof=dict(type='object',properties=dict(ref=dict(type='integer',enum=[r['id'] for r in selected]),quote=dict(type='string',minLength=1),sentence=dict(type='string',minLength=1,maxLength=80)),required=['ref','quote','sentence'],additionalProperties=False)
                closing=copy.deepcopy(proof);closing['properties']['ref']['enum']=[r['id'] for r in rows[-max(8,len(rows)//4):]]
                issue=copy.deepcopy(proof);issue_ids=[r['id'] for r in selected if re.search(r'问题|无法|不一致|缺少|缺失|不稳定|异常|不太好|分散|不统一|不够',r['text'])]
                issue['properties']['ref']['enum']=issue_ids or [r['id'] for r in selected]
                decision=copy.deepcopy(proof);decision_ids=sorted({ref for item in result['minutes_sections']['decisions'] for ref in item['quality_source_refs'] if ref in {r['id'] for r in selected}})
                decision['properties']['ref']['enum']=decision_ids or [r['id'] for r in selected]
                payload['format']['properties']={'summary_evidence':dict(type='array',minItems=1,maxItems=1,items=proof),'issue_evidence':dict(type='array',minItems=1 if issue_ids else 0,maxItems=2,items=issue),'decision_evidence':dict(type='array',minItems=1 if decision_ids else 0,maxItems=1,items=decision),'closing_evidence':dict(type='array',minItems=1,maxItems=2,items=closing),'meeting_info':properties['meeting_info']}
                payload['format']['required']=['summary_evidence','issue_evidence','decision_evidence','closing_evidence','meeting_info']
                payload['messages'][0]['content']+=' 本次必须先写summary_evidence，每项先选真实原文ref并逐字抄quote，再写只概括这句事实的sentence。summary_evidence仅概括1条核心主题；issue_evidence选择1至2个实际问题和重要限制，禁止使用开场汇报流程充数；decision_evidence写1条实际确定的处理原则或排除范围；closing_evidence另选结尾1至2个最终安排或补充任务。每个部分先quote再sentence，总结必须包含实际问题及决定，不能只写开场流程和时间安排。禁止一句混入其他未引用行的细节；不能编造下周五之类日期。meeting_info中的meeting_summary由软件拼接这些已经给出原句的sentence，其他字段依照原文填写。'


        elif set(properties)=={'items'}:
            marker='\n待核对任务：';body=payload['messages'][1]['content'];claims=json.loads(body.rsplit(marker,1)[1])
            refs={i for item in claims for i in item['refs']};selected=set(refs)|changes
            for i in refs:selected.update(range(max(1,i-2),min(len(rows),i+2)+1))
            payload['messages'][1]['content']='原文证据及邻句、整场明确变更（全局行号）：\n'+q.numbered_source([r for r in rows if r['id'] in selected])+marker+json.dumps(claims,ensure_ascii=False)
            index=[dict(id=i['candidate_id'],owner=i['owner'],task=i['task']) for i in result.get('_long_action_index',[])]
            payload['messages'][1]['content']+='\n整场任务索引：'+json.dumps(index,ensure_ascii=False)
            payload['messages'][0]['content']+=' 若与索引中另一项确实为同一负责人、同一交付物且没有不同期限条件，只保留candidate_id序号最小的一项；不同工作不能因为同一负责人被删除。证据窗口并非完整逐字稿，不据未提供的内容推测。'
        elif set(properties)=={'checks'}:
            # Keep the exact claims generated by the existing factual auditor.
            marker='\n候选：';body=payload['messages'][1]['content'];claims=json.loads(body.rsplit(marker,1)[1])
            refs={i for item in claims for i in item['refs']};selected=set(refs)|changes
            for i in refs:selected.update(range(max(1,i-2),min(len(rows),i+2)+1))
            raw=[r for r in rows if r['id'] in selected]
            payload['messages'][1]['content']='原文证据及邻句、整场明确变更（保留全局行号）：\n'+q.numbered_source(raw)+marker+json.dumps(claims,ensure_ascii=False)
            payload['messages'][0]['content']+='\n本次提供的是原文证据窗口及全场明确变更，不声称提供全部逐字稿。仅依据所给原文核对，不能依据候选自证。'
        raw,final=call(bounded(payload))
        if anchored and final.get('done') and final.get('done_reason')!='length':
            parsed=json.loads(raw);proofs=parsed.get('summary_evidence',[])+parsed.get('issue_evidence',[])+parsed.get('decision_evidence',[])+parsed.get('closing_evidence',[])
            if not 1<=len(proofs)<=6:raise ValueError('整场总结缺少逐句原文证据。')
            summary_refs=[]
            for proof in proofs:
                matched=locate_quote(proof.get('quote'),rows,[r['id'] for r in selected],proof.get('ref'))
                if not matched:
                    try:matched=repair_reference(proof,rows,[r['id'] for r in selected],result['model'],call)
                    except UnsupportedPoint:
                        proof['sentence']='';proof['unsupported_excluded']=True
                        result['long_processing']['summary_candidates_excluded']=result['long_processing'].get('summary_candidates_excluded',0)+1
                        continue
                if not matched:raise ValueError('整场总结原句定位无效。')
                preserve_action_scope(proof,rows,matched)
                summary_refs.extend(matched)
            summary_refs=list(dict.fromkeys(summary_refs))
            if len(summary_refs)>8:raise ValueError('整场总结涉及原句过多，未丢弃引用。')
            parsed['meeting_info']['meeting_summary']=''.join(i['sentence'] for i in proofs)
            parsed['meeting_info']['summary_refs']=summary_refs
            raw=json.dumps(parsed,ensure_ascii=False)
        return raw,final
    return invoke

def consolidate_literal_assignments(items,rows):
    """Collapse repeated verbatim assignments without trusting a paraphrase.

    A sentence can contain several tasks: retain its complete owner-specific
    action text instead of choosing one generated paraphrase and losing another.
    """
    from minutes_enterprise import NEGATIVE
    names={r['speaker'] for r in rows if r['speaker']}|{i['owner'] for i in items if i.get('owner') not in [None,'','未明确']};groups={};out=[]
    for original in items:
        item=copy.deepcopy(original);owner=item['owner'];quote=item.get('task_quote','')
        prefix=next((name+sep for name in names for sep in ['：',':'] if quote.startswith(name+sep)),None)
        body=quote[len(prefix):] if prefix else quote
        focus=item.get('focus_ref');speaker=rows[focus-1]['speaker'] if type(focus) is int and 1<=focus<=len(rows) else ''
        clauses=re.split(r'[，,；;]',body);others=[name for name in names if name!=owner and name in body]
        if speaker and speaker!=owner and re.search(r'我(?:也会|会|负责|将|来)',body):others.append(speaker)
        if owner=='未明确':out.append(item);continue
        if others:
            own=[];taking=False
            for clause in clauses:
                if speaker!=owner and re.match(r'我(?:也会|会|负责|将|来)',clause):taking=False
                if any(re.match(re.escape(name)+r'(?:先|会|将|继续)?(?:负责|整理|核对|检查|准备|优化|测试|联系)',clause) for name in names if name!=owner):taking=False
                if re.match(re.escape(owner)+r'(?:先|会|将|继续)?(?:负责|整理|核对|检查|准备|优化|测试|联系)',clause) or (speaker==owner and re.match(r'我(?:会|负责|将|来)',clause)):taking=True
                if taking:own.append(clause)
            if not own:out.append(item);continue
            work='，'.join(own)
        elif speaker==owner or re.search(re.escape(owner)+r'(?:继续|先|会|将)?(?:负责|整理|核对|检查|准备|优化|测试|联系)',body):work=body
        else:out.append(item);continue
        work=re.sub(r'^(?:最后补充|好的|可以|没问题)[，,]?','',work)
        work=re.sub(r'^那(?=资料|材料|测试|整理|完成)','',work)
        self_plan=re.search(r'我(?:也会|会|负责|准备|将|来)',work)
        if self_plan and self_plan.start()>0 and re.match(r'^(?:目前|现在)',work) and not re.search(r'如果|若|一旦|之后|之前|以后|完成后|结束后',work[:self_plan.start()]):work=work[self_plan.start():]

        work=re.sub(r'^'+re.escape(owner)+r'(?:[：:]|负责)?','',work)
        work=re.sub(r'^我(?:也会|会|负责|准备|计划|将|来)(?:先|重点)?','',work)
        work=re.sub(r'^准备(?=展示|开发|实现|增加|提供)','',work).strip('。；; ')
        work=re.sub(r'([，,])我(?:也会|会|负责|将|来)(?:先|重点)?',r'\1',work)
        work=re.sub(r'^(.{1,20}?)整理和(.{1,20}?)核对$',r'整理\1，核对\2',work)

        # An excluded implementation is a decision; retain only the explicitly
        # positive task clauses, with their literal first-version restriction.
        work='，'.join(c for c in re.split(r'[，,；;]',work) if not NEGATIVE.search(c))
        if not work:out.append(item);continue
        key=(owner,item['deadline'],item['status'],re.sub(r'[\s，,。；;]','',work))
        if key in groups:
            groups[key].setdefault('literal_duplicate_candidates',[]).append(item);continue
        item['task']=work;item['literal_assignment_consolidation']=True;groups[key]=item;out.append(item)
    return out

def harmonize_tasks(result,call):
    """Partition tasks by deliverable without losing any candidate or date."""
    import minutes_quality as q
    items=result['minutes_sections']['actions']
    if len(items)<2:return items
    ids=list(range(1,len(items)+1));props=dict(id=dict(type='integer',enum=ids),deliverable=dict(type='string',minLength=1,maxLength=32))
    payload=dict(model=result['model'],messages=[dict(role='system',content='将待办条目按具体交付目标分类，每个id恰好一次。同一负责人、同一目标的重复或补充任务使用完全相同的deliverable名称；不同交付成果必须分开，例如导入功能、重复检测、资料来源展示、测试环境、评测指标各是不同成果。联系业务部门确认同一规则及标准、样例的补充可以归同一业务确认目标。只能依据输入，不能创造工作。仅分类，不删除任何id。'),dict(role='user',content=json.dumps([dict(id=i,owner=t['owner'],task=t['task'],deadline=t['deadline']) for i,t in enumerate(items,1)],ensure_ascii=False))],format=dict(type='object',properties=dict(labels=dict(type='array',minItems=len(ids),maxItems=len(ids),items=dict(type='object',properties=props,required=list(props),additionalProperties=False))),required=['labels'],additionalProperties=False),think=False,stream=True,options=dict(num_predict=3072,temperature=0,seed=0))
    raw,final=call(bounded(payload))
    if not final.get('done') or final.get('done_reason')=='length':raise ValueError('整场任务归并未完整结束。')
    labels=json.loads(raw)['labels']
    if sorted(t.get('id',0) for t in labels)!=ids:raise ValueError('任务归并遗漏或重复，原纪要保留。')
    groups={}
    for label in labels:
        item=items[label['id']-1];key=(item['owner'],item['deadline'],item['status'],label['deliverable'])
        groups.setdefault(key,[]).append(label['id'])
    output=[]
    for key,members in groups.items():
        originals=[items[i-1] for i in members];item=copy.deepcopy(originals[0])
        if len(members)>1:
            payload=dict(model=result['model'],messages=[dict(role='system',content='将同一负责人、同一交付目标的补充待办归并成一个具体任务。以工作动作开头，保留各项不同的对象、范围、限制及交付内容；去掉重复和负责人姓名。不新增工作，不将联系确认改成制定，不将通知测试改成执行测试，不推算时间。只输出task。'),dict(role='user',content=json.dumps([dict(task=t['task'],quote=t.get('task_quote','')) for t in originals],ensure_ascii=False))],format=dict(type='object',properties=dict(task=dict(type='string',minLength=1,maxLength=240)),required=['task'],additionalProperties=False),think=False,stream=True,options=dict(num_predict=768,temperature=0,seed=0))
            raw,final=call(bounded(payload))
            if not final.get('done') or final.get('done_reason')=='length':raise ValueError('任务归并正文未完整结束。')
            item['task']=json.loads(raw)['task']
            # A fluent merge must not erase an explicit action from a member.
            # Keep original tasks when the proposed description narrows scope.
            verbs={'整理','核对','检查','测试','修复','优化','完善','筛选','排序','展示','联系','确认','准备','记录','通知','提交','补充'}
            needed={v for t in originals for v in verbs if v in t['task']}
            if any(v not in item['task'] for v in needed):
                item['task']='；'.join(dict.fromkeys(t['task'].strip('。；; ') for t in originals))
                item['merge_policy']='lossless_original_scope_union'

            refs=list(dict.fromkeys([t['focus_ref'] for t in originals]+[r for t in originals for r in t.get('time_refs',[])]+[r for t in originals for r in t['quality_source_refs']]))
            if len(originals)>8:raise ValueError('同一任务引用过多，已保留原文和完成步骤。')
            item['quality_source_refs']=refs[:8];item['refs']=refs[:8];item['source_ids']=refs[:8]
            item['merged_task_members']=originals
        else:
            item['task']=re.sub(r'^(?:'+re.escape(item['owner'])+r'[：:]?|我)(?:将|会|负责)?','',item['task'])
            item['task']=re.sub(r'^(.+?)由'+re.escape(item['owner'])+r'(?:先|负责)?整理$', r'整理\1',item['task'])
        output.append(item)
    result['long_processing']['task_consolidation']=dict(input_count=len(items),output_count=len(output),all_candidate_ids_accounted=True)
    return output

def locate_quote(quote,rows,ids,preferred=None):
    """Find literal source words, including adjacent same-speaker sentence rows."""
    if not isinstance(quote,str) or not quote:return []
    allowed=set(ids);aliases={};labels={r['speaker']:r['speaker'] for r in rows if r['speaker']}
    # Match the exact per-request anonymization used by numbered_source.
    # An alias maps to a source label, never to a guessed personal identity.
    for row in rows:
        if row['id'] in allowed and re.search(r'未确认|未知|分段|S\d+',row['speaker']):
            if row['speaker'] not in aliases:aliases[row['speaker']]='匿名'+str(len(aliases)+1)
    labels.update({alias:speaker for speaker,alias in aliases.items()})
    prefix=next((name+sep for name in labels for sep in ['：',':'] if quote.startswith(name+sep)),None)
    expected=labels.get(prefix[:-1]) if prefix else None
    body=quote[len(prefix):] if prefix else quote;matches=[]
    for at,row in enumerate(rows):
        if row['id'] not in allowed or (expected is not None and row['speaker']!=expected):continue
        if quote in row['line']:matches.append([row]);continue
        text='';span=[]
        for nxt in rows[at:at+4]:
            if nxt['id'] not in allowed or nxt['speaker']!=row['speaker']:break
            span.append(nxt);text+=nxt['text']
            if body in text:matches.append(list(span));break
    if not matches or len({span[0]['speaker'] for span in matches})!=1:return []
    best=min(matches,key=lambda span:(abs(span[0]['id']-preferred) if type(preferred) is int else span[0]['id'],len(span)))
    return [r['id'] for r in best]

def repair_reference(point,rows,ids,model,call):
    """An independent source audit may recover a copied-quote typo.

    Never trust edit distance or the generated quote. The auditor sees actual
    original source only, then the normal whole-meeting auditor checks again.
    """
    import minutes_quality as q
    ref=point.get('ref');allowed=set(ids)
    if type(ref) is not int or ref not in allowed:raise ValueError('引用定位无效，未猜测依据。')
    selected=[r for r in rows if r['id'] in allowed and abs(r['id']-ref)<=2]
    choices=[r['id'] for r in selected]
    props=dict(supported=dict(type='boolean'),refs=dict(type='array',minItems=0,maxItems=3,uniqueItems=True,items=dict(type='integer',enum=choices)),reason=dict(type='string'))
    payload=dict(model=model,messages=[dict(role='system',content='你是独立的原文事实核验员。只依据原始转写证据逐项核对候选句，不根据候选自己证明。必须核对姓名归属、否定、疑问、条件、数字和建议是否被写成决定。忠实概括可支持，缺少关键限制或引用不能支持时supported=false。支持时refs选择真正支持整句的原文行号；不能因为同一主题就判支持。不添加或修改候选。'),dict(role='user',content='原始转写证据：\n'+q.numbered_source(selected)+'\n待核对候选句：'+point['sentence'])],format=dict(type='object',properties=props,required=list(props),additionalProperties=False),think=False,stream=True,options=dict(num_predict=512,temperature=0,seed=0))
    raw,final=call(bounded(payload));verdict=json.loads(raw)
    if not final.get('done') or final.get('done_reason')=='length':raise ValueError('原句定位核验未完整结束。')
    if verdict.get('supported') is False:raise UnsupportedPoint('本条概括未通过独立原文核验。')
    if verdict.get('supported') is not True:raise ValueError('原句定位核验格式无效。')
    refs=verdict.get('refs')
    if not isinstance(refs,list) or not 1<=len(refs)<=3 or any(type(i) is not int or i not in choices for i in refs):raise ValueError('引用恢复的原文行号无效。')
    point['reference_repair_audit']=dict(supported=True,refs=refs,quote_restored_from_original=True)
    return refs

def preserve_action_scope(point,rows,refs):
    """Do not turn checking a problem into a promise to solve that problem."""
    support=''.join(r['text'] for r in rows if r['id'] in refs)
    if '解决' in point['sentence'] and '解决' not in support and re.search(r'检查|核对|了解|梳理',support):
        point['scope_repair']=dict(original=point['sentence'],policy='retain_literal_original_action_instead_of_upgrade')
        point['sentence']=support
    return point['sentence']

def point_schema(ids,maximum=4):
    props=dict(ref=dict(type='integer',enum=ids),quote=dict(type='string',minLength=1),sentence=dict(type='string',minLength=1,maxLength=100))
    return dict(type='array',minItems=1,maxItems=maximum,items=dict(type='object',properties=props,required=list(props),additionalProperties=False))

def anchor_points(data,rows,ids,maximum,repair=None):
    points=data.get('points',[])
    if not isinstance(points,list) or not 1<=len(points)<=maximum:raise ValueError('概括缺少原句依据。')
    allowed={r['id']:r for r in rows if r['id'] in ids};refs=[];sentences=[]
    for point in points:
        ref=point.get('ref');quote=point.get('quote');sentence=point.get('sentence')
        if not isinstance(quote,str) or not quote or not isinstance(sentence,str) or not sentence.strip():raise ValueError('原句概括格式无效。')
        matched=locate_quote(quote,rows,ids,ref)
        if not matched and repair is not None:matched=repair(point)
        if not matched:raise ValueError('概括原句无法在所属原文中定位。')
        sentence=preserve_action_scope(point,rows,matched)
        refs.extend(matched);sentences.append(sentence.strip())
    data['refs']=list(dict.fromkeys(refs));data['text']=''.join(sentences)
    return data

def verified_topic_group(members,items,order=None):
    """Presentation-only conjunction of unchanged, individually audited facts."""
    originals=[copy.deepcopy(items[i-1]) for i in members];group=copy.deepcopy(originals[0])
    texts=list(dict.fromkeys(i['text'] for i in originals))
    group.update(text='\n'.join(texts),editorial_members=list(members),source_verified_fallback=True,source_verified_audit_id=originals[0]['audit_id'],source_verified_audit_ids=[i['audit_id'] for i in originals],source_verified_components=[dict(title=i['title'],text=i['text'],refs=i['quality_source_refs'],audit_id=i['audit_id']) for i in originals])
    for key in ['refs','quality_source_refs','source_ids','evidence']:group[key]=list(dict.fromkeys(v for item in originals for v in item.get(key,[])))
    if order is not None:group['_display_order']=order
    return group

def cluster_discussions(result,call):
    """Classify every fact once, then write each topic against its raw evidence."""
    import minutes_quality as q
    items=result['minutes_sections']['discussion_items'];rows=q.source_rows(result['source_text'])
    if not items:return []
    ids=list(range(1,len(items)+1));props=dict(id=dict(type='integer',enum=ids),topic=dict(type='integer',minimum=1,maximum=min(len(ids),12 if len(result['source_text'])>14000 else 8)))
    payload=dict(model=result['model'],messages=[dict(role='system',content='为每个讨论条目归类到一个议题编号topic。同一问题的进展、原因、方案和最终处理使用完全相同的议题编号；分工及补充安排归工作安排。所有id恰好一次，不能遗漏或重复，通常4至8个主题，不按逐次发言建主题。只分类，不改写事实。'),dict(role='user',content=json.dumps([dict(id=i,title=item['title'],text=item['text']) for i,item in enumerate(items,1)],ensure_ascii=False))],format=dict(type='object',properties=dict(labels=dict(type='array',minItems=len(ids),maxItems=len(ids),items=dict(type='object',properties=props,required=list(props),additionalProperties=False))),required=['labels'],additionalProperties=False),think=False,stream=True,options=dict(num_predict=4096,temperature=0,seed=0))
    raw,final=call(bounded(payload))
    if not final.get('done') or final.get('done_reason')=='length':raise ValueError('议题分类未完整结束。')
    labels=json.loads(raw)['labels']
    if sorted(i.get('id',0) for i in labels)!=ids:raise ValueError('议题分类遗漏或重复，原纪要保留。')
    groups={}
    for label in labels:groups.setdefault(label['topic'],[]).append(label['id'])
    output=[]
    for title,members in groups.items():
        refs=sorted({r for i in members for r in items[i-1]['quality_source_refs']})
        props=dict(points=point_schema(refs,4),title=dict(type='string',minLength=1,maxLength=32))
        payload=dict(model=result['model'],messages=[dict(role='system',content='你是会议议题编辑。仅依据下列原文证据概括这一个议题，合并重复表达，保留不同意见、实际限制和最终处理。先在points中挑最多4条分散的核心事实，每条先逐字抄quote和ref，再写只由该原句支持的sentence，覆盖问题、方案及最终处理。不要将别的原句事实放入这一条，不把建议写成确定。最多350字，不重复列全部待办任务。'),dict(role='user',content='议题分类编号：'+str(title)+'\n原始转写证据（全局行号）：\n'+q.numbered_source([r for r in rows if r['id'] in refs]))],format=dict(type='object',properties=props,required=list(props),additionalProperties=False),think=False,stream=True,options=dict(num_predict=2048,temperature=0,seed=0))
        raw,final=call(bounded(payload))
        if not final.get('done') or final.get('done_reason')=='length':raise ValueError('议题正文整理未完整结束。')
        try:item=anchor_points(json.loads(raw),rows,refs,4,lambda point:repair_reference(point,rows,refs,result['model'],call))
        except UnsupportedPoint:
            output.append(verified_topic_group(members,items))
            result['long_processing']['verified_topic_fallbacks']=result['long_processing'].get('verified_topic_fallbacks',0)+1
            continue
        parsed=q.finish_result(result['source_text'],json.dumps(dict(discussions=[item],actions=[],decisions=[]),ensure_ascii=False),dict(done=True),model=result['model'],enterprise=True,allow_empty=True)
        if len(parsed['minutes_sections']['discussion_items'])!=1:raise ValueError('议题原文定位核验失败。')
        item=parsed['minutes_sections']['discussion_items'][0];item['editorial_members']=members;output.append(item)
    result['minutes_sections']['discussion_organization']=dict(status='grouped_with_verified_fallback' if any(i.get('source_verified_fallback') for i in output) else 'grouped',original_count=len(items),output_count=len(output))
    return output

def source_chapters(source,parts,model,call):
    import minutes_quality as q
    from minutes_editorial import validate_chapters
    rows=q.source_rows(source);chapters=[]
    for part in parts:
        start,end=part['primary'][0],part['primary'][-1]
        props=dict(points=point_schema(list(range(start,end+1)),2),title=dict(type='string',minLength=1,maxLength=24))
        props['points']['items']['properties']['sentence']['maxLength']=70
        payload=dict(model=model,messages=[dict(role='system',content='你是录音章节编辑。只概括这一个连续阶段，按主要议题合为一章，标题简洁，摘要不超过150字。先在points选择1至2个核心事实，每个先逐字复制原句quote和ref，再写只由该句支持的sentence，每句最多70字，最后写标题，不搬入其他阶段内容，不把建议写成决定，不编造人名和时间。'),dict(role='user',content=q.numbered_source(rows[start-1:end]))],format=dict(type='object',properties=props,required=list(props),additionalProperties=False),think=False,stream=True,options=dict(num_predict=768,temperature=0,seed=0))
        raw,final=call(bounded(payload))
        if not final.get('done') or final.get('done_reason')=='length':raise ValueError('章节原文概括未完整结束，原纪要保留。')
        data=json.loads(raw)
        try:chapter=anchor_points(data,rows,list(range(start,end+1)),2,lambda point:repair_reference(point,rows,list(range(start,end+1)),model,call))
        except UnsupportedPoint:
            point=next((p for p in data.get('points',[]) if type(p.get('ref')) is int and start<=p['ref']<=end),None)
            if point is None:raise ValueError('章节缺少可定位原文。')
            ref=point['ref'];chapter=dict(title='会议阶段 '+str(len(chapters)+1),text='原文节选：'+rows[ref-1]['text'],refs=[ref],literal_source_fallback=True)
        chapter.update(start_ref=start,end_ref=end);chapters.append(chapter)
    return validate_chapters(chapters,rows,len(parts))

def generate(source,model,call,progress=lambda message:None):
    import minutes_quality as q
    from minutes_enterprise import finalize
    from minutes_presentation import combine_sections
    from minutes_changes import reconcile_sections
    from minutes_names import verify_names
    normalized=normalize(source);parts=windows(normalized);sections=[];reports=[];warnings=[]
    for index,part in enumerate(parts,1):
        progress(f'正在提取并核对原文依据：{index}/{len(parts)}窗口；暂不生成章节和整场总结。')
        request=q.build_request(part['source'],model=model,enterprise=True)
        raw,final=call(bounded(request))
        result=q.finish_result(part['source'],raw,final,model=model,enterprise=True)
        result['extraction_window_rows']=48;result['extraction_window_items']=16
        result=finalize(result,lambda request:call(bounded(request)),organize_final=False,audit_final=False,reconcile_final=False)
        checked=copy.deepcopy(result['minutes_sections']);rebase(checked,part['mapping']);sections.append(checked)
        warnings+=result.get('validation_warnings',[])
        reports.append(dict(index=index,primary=part['primary'],source_ids=list(part['mapping'].values()),source_validation='complete',semantic_audit='deferred_to_whole_meeting'))
    merged=combine_sections(sections)
    for kind,fields in [('discussion_items',['title','text']),('actions',['task','owner','deadline','status']),('decisions',['text']),('pending',['text'])]:merged[kind]=unique(merged.get(kind,[]),fields)
    # Reject stale plans before final organization using the entire source.
    merged=reconcile_sections(merged,normalized);merged=verify_names(merged,normalized)
    merged['actions']=dedupe_commitments(merged['actions'])
    merged['decisions']=dedupe_decisions(merged['decisions'])
    for item in merged['actions']:
        all_refs=list(dict.fromkeys([item.get('focus_ref')]+item.get('time_refs',[])+item.get('refs',[])))
        all_refs=[i for i in all_refs if type(i) is int]
        item['all_commitment_refs']=all_refs;item['refs']=all_refs[:8]
        item['quality_source_refs']=item['refs'];item['source_ids']=item['refs']
    result=dict(model=model,source_text=normalized,minutes_sections=merged,enterprise_rules=True,validation_warnings=list(dict.fromkeys(warnings)),review_required=True,possibly_truncated=False,long_processing=dict(version=VERSION,windows=reports,coverage=dict(source_rows=len(q.source_rows(normalized)),all_rows_extracted=True,window_count=len(parts)),organization_runs=1,factual_audit='original_source_windows_and_explicit_changes'),audit_token_limit=24576)
    from minutes_editorial import organize,finish_chapters
    wrapped=final_call(result,call)
    from minutes_enterprise import reconcile_tasks
    result['long_source_requests']=True;result['_long_action_index']=result['minutes_sections']['actions']
    result['minutes_sections']['actions']=reconcile_tasks(result,result['minutes_sections']['actions'],wrapped)
    global_rows=q.source_rows(normalized)
    for item in result['minutes_sections']['actions']:
        item['quality_source_refs']=list(item['refs']);item['source_ids']=list(item['refs']);item['evidence']=[global_rows[i-1]['text'] for i in item['refs']]
    result.pop('_long_action_index',None)
    result['minutes_sections']['actions']=consolidate_literal_assignments(result['minutes_sections']['actions'],global_rows)
    result['minutes_sections']['actions']=harmonize_tasks(result,call)
    result['minutes_sections']['decisions']=harmonize_decisions(result,call)
    for kind in q.audit_kinds(result):
        for index,item in enumerate(result['minutes_sections'].get(kind,[])):item['audit_id']='evidence_'+kind+'_'+str(index)
    progress('正在统一核对整场事实、任务、最终分工及后文变更。')
    result=q.audit_result(result,wrapped);result['long_processing']['source_audit']=copy.deepcopy(result['semantic_summary'])
    progress('原文依据已覆盖全场，正在统一整理议题、录音总结和章节。')
    verified_source_discussions=copy.deepcopy(result['minutes_sections']['discussion_items'])
    original_count=len(verified_source_discussions)
    result['minutes_sections']['discussion_items']=cluster_discussions(result,call)
    result['content_organization']=dict(version=VERSION,source_discussions=original_count,grouped_discussions=len(result['minutes_sections']['discussion_items']),grouping_status=result['minutes_sections']['discussion_organization']['status'],all_discussion_ids_accounted=True,full_source=False,audit='pending')
    from minutes_editorial import recovery_request,complete_editorial
    raw,final=wrapped(recovery_request(result,'meeting_info'))
    metadata=complete_editorial(raw,final,24576)['meeting_info']
    parsed=q.finish_result(normalized,json.dumps(dict(discussions=[],actions=[],decisions=[],meeting_info=metadata),ensure_ascii=False),dict(done=True),model=model,enterprise=True,allow_empty=True)
    result['minutes_sections']['meeting_info_items']=parsed['minutes_sections']['meeting_info_items']
    result['minutes_sections']['chapter_items']=source_chapters(normalized,parts,model,call)
    result['minutes_sections']['chapter_generation']=dict(status='complete',candidate_count=len(parts),full_coverage=True)

    # All field-level content, including new summaries, receives the existing auditor.
    for kind in q.audit_kinds(result):
        for index,item in enumerate(result['minutes_sections'].get(kind,[])):item['audit_id']='long_'+kind+'_'+str(index)
    progress('正在核对整场纪要与原文依据，包括最终分工、日期和变更。')
    preserved={kind:result['minutes_sections'][kind] for kind in ['actions','decisions','pending']}
    for kind in preserved:result['minutes_sections'][kind]=[]
    untouched={}
    for kind,flag in [('discussion_items','source_verified_fallback'),('chapter_items','literal_source_fallback')]:
        for index,item in enumerate(result['minutes_sections'].get(kind,[])):item['_display_order']=index
        untouched[kind]=[i for i in result['minutes_sections'].get(kind,[]) if i.get(flag)]
        result['minutes_sections'][kind]=[i for i in result['minutes_sections'].get(kind,[]) if not i.get(flag)]
    before_audit={kind:copy.deepcopy(result['minutes_sections'][kind]) for kind in ['discussion_items','chapter_items']}
    result=q.audit_result(result,wrapped)
    result['minutes_sections'].update(preserved)
    # Rejected new prose is never published. Restore unchanged, previously
    # audited source facts or an explicitly labelled exact original excerpt.
    restored_topics=0;restored_chapters=0
    for kind in before_audit:
        accepted={item['audit_id'] for item in result['minutes_sections'][kind]}
        for rejected in before_audit[kind]:
            if rejected['audit_id'] in accepted:continue
            if kind=='discussion_items':
                untouched[kind].append(verified_topic_group(rejected['editorial_members'],verified_source_discussions,rejected['_display_order']))
                restored_topics+=1
            else:
                ref=rejected['refs'][0];literal=copy.deepcopy(rejected)
                literal.update(title='会议阶段 '+str(rejected['_display_order']+1),text='原文节选：'+global_rows[ref-1]['text'],refs=[ref],quality_source_refs=[ref],evidence=[global_rows[ref-1]['text']],literal_source_fallback=True)
                untouched[kind].append(literal);restored_chapters+=1
    result['long_processing']['final_audit_fallbacks']=dict(topics=restored_topics,chapters=restored_chapters)
    for kind,items in untouched.items():
        result['minutes_sections'][kind]+=items
        result['minutes_sections'][kind].sort(key=lambda i:i['_display_order'])
    literal_chapters=sum(bool(i.get('literal_source_fallback')) for i in result['minutes_sections']['chapter_items'])
    result['long_processing']['literal_chapter_fallbacks']=literal_chapters
    result['minutes_sections']['chapter_generation']['literal_source_excerpts']=literal_chapters
    if any(untouched.values()):result['validation_warnings'].append('部分概括未通过事实核验；对应议题保留先前已核验的内容，相关章节明确显示原文节选，未使用被拒绝的改写。')
    members=[member for item in result['minutes_sections']['discussion_items'] for member in item.get('editorial_members',[])]
    if sorted(members)!=list(range(1,original_count+1)):raise ValueError('最终发布议题有遗漏或重复，原纪要保留。')
    result['long_processing']['coverage']['published_discussion_ids_accounted']=True
    result['content_organization']['grouped_discussions']=len(result['minutes_sections']['discussion_items'])
    q.add_missing_task_details(result);finish_chapters(result)
    if not result['minutes_sections'].get('meeting_summary'):
        # One bounded repair may correct source-ID confusion, never bypass audit.
        progress('整场总结的引用未通过核对，正在补查一次原文依据；原纪要仍保留。')
        from minutes_editorial import recovery_request,complete_editorial
        retry=recovery_request(result,'meeting_info')
        retry['messages'][0]['content']+=' 上次总结未通过原文核对。仅写能够由summary_refs真正支撑的事实，使用原文全局行号，不使用讨论索引编号。优先覆盖实际问题和结尾最终安排，不能堆砌无引用细节。'
        raw,final=wrapped(retry);metadata=complete_editorial(raw,final,24576)['meeting_info']
        parsed=q.finish_result(normalized,json.dumps(dict(discussions=[],decisions=[],actions=[],meeting_info=metadata),ensure_ascii=False),dict(done=True),model=model,enterprise=True,allow_empty=True)
        sections=result['minutes_sections'];saved={k:sections.get(k,[]) for k in q.audit_kinds(result) if k!='meeting_info_items'}
        for key in saved:sections[key]=[]
        sections['meeting_info_items']=parsed['minutes_sections']['meeting_info_items']
        try:result=q.audit_result(result,wrapped)
        finally:result['minutes_sections'].update(saved)
        result['long_processing']['summary_repair_calls']=1
        if not result['minutes_sections'].get('meeting_summary'):raise ValueError('整场总结重试后仍未通过原文依据核验，原纪要保留。')
    result['content_organization'].update(full_source=False,source_basis='all_verified_facts_with_original_source_audit',audit='complete')
    result['minutes_sections']['discussions']=[i['text'] for i in result['minutes_sections']['discussion_items']]
    result['minutes']=q.render(result['minutes_sections']);result['source_text']=source.strip();result['presentation']='whole_meeting';result['part_count']=len(parts)
    result['long_processing']['factual_audit']='complete'
    return result
