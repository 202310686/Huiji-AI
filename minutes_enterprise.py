"""V2 business extraction with bounded source windows and literal evidence guards."""
import copy,json,re
import minutes_quality as q
from minutes_skill import apply as apply_skill

WINDOW_ROWS=12
MAX_WINDOW_ITEMS=8
NEGATIVE=re.compile(r'暂(?:时)?不(?:做|开发|启用|纳入)|先不(?:做|开发|启用)|不纳入|不再(?:开发|执行)|暂停(?:开发|执行)|明确否决|(?:本|这)轮不做|本阶段不做|当前阶段不做|不(?:批准|同意|授权).{0,5}(?:采购|购买|上线|实施|启用|发布)|不(?:算|属于).{0,12}(?:必做|必须完成|必交)(?:的)?(?:项|交付)')
RECORDING_EXAMPLE=re.compile(r'(?:这里|举例|反例|比如|示例|例如).{0,25}(?:不能|不要).{0,10}(?:写成|变成|列为|当成)')
FUTURE=re.compile(r'我和.{1,20}(?:共同|一起|负责)|(?:我(?:也会|会|负责|准备|计划|打算|来|先|将|这边(?:会|将|准备|计划))|^准备(?:展示|开发|实现|增加|提供))|我们(?:会|负责|准备|将|先)|由.{1,15}(?:负责|先|来)|确定要做|决定.{0,8}(?:做|支持|开发)|先(?:做|支持|整理|记录|完成|保留|排查|评估|测试)|本周优先完成')
DONE=re.compile(r'(?<!未)(?<!没)(?:已经|已)(?:完成(?!的)|打通|整理完|收集完|做好|提交)|完成了|整理好了|做完了')
EVALUATE=re.compile(r'评估|可行性测试|验证|分析开发成本')
UNDECIDED=re.compile(r'待确认|待评估|待核实|未确定|还没(?:有)?确定|没有确定(?:方案|结论|时间|日期)|不确定|是否|能否|会不会|再决定|再确定|等.{0,20}(?:确认|评估|测试).{0,10}(?:后|再)|需要.{0,12}(?:确认|评估|核实)|尚未达成|仍有争议')
ACCEPT=re.compile(r'同意|确定|决定|按这个|就这么|按照这个')
PROPOSAL=re.compile(r'我建议|最好|可以考虑|有必要的话|我觉得可以')

def window_request(result,start,end):
    source=result['source_text'];model=result['model']
    a=q.actions_request(result,start,end)['format']['properties']['actions']
    d=q.decision_request(source,model=model,enterprise=True,focus_start=start,focus_end=end)['format']['properties']['decisions']
    p=q.pending_request(result)['format']['properties']['pending']
    p['items']['properties']['focus_ref']=dict(type='integer',minimum=start,maximum=end)
    p['items']['required'].append('focus_ref');p['maxItems']=MAX_WINDOW_ITEMS
    maximum=result.get('extraction_window_items',MAX_WINDOW_ITEMS)
    if type(maximum) is not int or not 8<=maximum<=16:raise ValueError('候选容量无效。')
    a['maxItems']=d['maxItems']=p['maxItems']=maximum
    request=q.build_request(source,model=model,enterprise=True)
    request['format']=dict(type='object',properties=dict(actions=a,decisions=d,pending=p),required=['actions','decisions','pending'],additionalProperties=False)
    request['options']['num_predict']=4096
    all_rows=q.source_rows(source);context=all_rows[max(0,start-3):min(len(all_rows),end+2)]
    request['messages'][1]['content']='原文节选（保留整场行号，边界邻句仅作上下文）：\n'+q.numbered_source(context)
    request['options']['num_ctx']=8192
    request['messages'][0]['content']=f'''仅检查原文第{start}至{end}行中的工作安排、最终决定和未决问题，只提取当前区间，邻句仅用于理解问答。整场后续的取消、改派、改期将在后续步骤用完整原文核对。输出actions、decisions、pending三个数组，没有就返回空数组。不是逐行改写；不要把每一行都列为任务。
先选择真实focus_ref，原样摘录该行原句到task_quote或quote，refs包含focus_ref及支持归属、时间和最后变化的行号。focus_ref必须在当前范围；后文证据可以在其他行。每项只描述一个动作或结论。
actions只列明确自述将执行、具名指派或已接受的具体会后工作。开场讨论、已有功能、已经完成的工作、业务原则、未经接受的建议不是新待办。任务负责人必须有明确指派或自述；提出业务要求的人不是默认执行者。缺姓名或时间填未明确。status_evidence只摘录实际执行状态的原句，没说状态则留空，status填未说明。“我会、我负责”不等于进行中或待开始。time_refs是本任务时间证据，必须也出现在refs里。
已确定先评估某功能：评估是actions；是否开发仍是pending，不能直接列开发任务。通知别人测试不等于本人执行测试，联系部门确认标准不等于本人制定标准。
decisions包含明确同意执行的安排、规则和阶段范围，也包含明确不做、暂缓或否决；保留原因和恢复条件。遇到“这个功能”“这件事”，结合邻近原文写清实际对象，并把澄清对象的行号放入refs。普通建议、演示或反例不是决定。不能把否定性决议写成待执行任务。
pending只列尚未决定、需外部确认或仍有争议的问题。已经决定不做的事项不是是否不做尚未决定。已确定任务缺少人或时间，只需留未明确，不要把任务本身降格为是否执行待确认。
同一任务不重复，不同交付成果不强行合并。只输出有依据的内容，不为凑数组长度填内容。'''
    return apply_skill(request)

def complete_window(raw,final,max_items=MAX_WINDOW_ITEMS):
    if not final.get('done') or final.get('done_reason')=='length' or final.get('prompt_eval_count',0)>=14000:raise ValueError('V2原文检查未完整结束，未发布截断结果。')
    data=json.loads(raw)
    if not isinstance(data,dict) or set(data)!={'actions','decisions','pending'} or any(not isinstance(v,list) or len(v)>max_items for v in data.values()):raise ValueError('V2原文检查结构或条目数量无效。')
    return data

def _quote(item,kind):return item.get('task_quote' if kind=='actions' else 'quote','')

def source_problem(item,kind,rows,start,end):
    if not isinstance(item,dict):return '候选格式无效。'
    focus=item.get('focus_ref');quote=_quote(item,kind);refs=item.get('refs',[])
    if not isinstance(quote,str) or not quote:return '缺少可核实的原文原句。'
    matches=[r['id'] for r in rows if start<=r['id']<=end and quote in r['line']]
    if not matches:return '原句不属于本次检查区间，或与原文不符。'
    if len(matches)>1 and len({rows[i-1]['speaker'] for i in matches})>1:return '相同原句来自不同发言人，不能凭候选行号猜测归属。'
    actual=focus if focus in matches else matches[0]
    if not isinstance(refs,list) or len(refs)>8 or any(type(i) is not int or not 1<=i<=len(rows) for i in refs):return '原文引用无效。'
    if focus!=actual or actual not in refs:
        item['evidence_repair']=dict(original_focus=focus,original_refs=list(refs),policy='exact_verbatim_quote_in_original_source')
        item['focus_ref']=actual
        item['refs']=list(dict.fromkeys([actual]+refs))[:8]
    if kind=='actions':
        from minutes_task_evidence import literal_time
        times=item.get('time_refs',[]);deadline=item.get('deadline','未明确');owner=item.get('owner','未明确')
        if deadline in ['', '未明确'] and owner not in ['', '未明确']:
            from minutes_core import explicit_deadline
            found=literal_time(quote)
            other_names={r['speaker'] for r in rows if r['speaker'] and r['speaker']!=owner}
            if found!='未明确' and not any(name in re.sub(r'^[^：:]{1,20}[：:]', '',quote) for name in other_names):
                deadline=item['deadline']=found;times=[actual];item['time_refs']=times
                item['literal_deadline_recovered']=True

        if not isinstance(times,list) or len(times)>3:return '时间依据格式无效。'
        valid=[]
        for i in times:
            if type(i) is not int or not 1<=i<=len(rows):continue
            line=rows[i-1]['line']
            if re.search(r'比如|例如|举例|假设',line) and deadline not in re.split(r'比如|例如|举例|假设',line,1)[0]:continue
            related=i==actual or (isinstance(owner,str) and owner!='未明确' and (rows[i-1]['speaker']==owner or owner in line))
            if not related and i<actual and i in item['refs'] and isinstance(owner,str) and owner!='未明确':
                object_name=re.sub(r'^(?:整理|完成|制作|编制|编写|准备|负责|执行|开展|进行)+','',item.get('task','')).strip('。 ，,')
                unchanged=bool(re.search(r'(?:期限|时间|截止日期|截止时间)不变',quote))
                reassigned=bool(re.search(r'改由'+re.escape(owner)+r'负责',quote))
                exact_work=item.get('task','') and item['task'] in rows[i-1]['text']
                if unchanged and reassigned and exact_work and len(object_name)>=4 and object_name in quote:
                    related=True;item['deadline_inheritance']=dict(time_ref=i,assignment_ref=actual,policy='same_literal_work_explicit_unchanged_deadline')
            if isinstance(deadline,str) and deadline not in ['', '未明确']:
                negative=re.search(r'(?:不承诺|不保证|不要求|不必|不是).{0,8}'+re.escape(deadline)+r'[^，。；]{0,16}',line)
                if negative:
                    item['time_constraint']=negative.group(0);continue
            collective=bool(re.search(r'本周优先|大家|整体目标|全体|争取本周|整体.*完成',line))
            if collective and (not isinstance(owner,str) or owner=='未明确' or owner not in rows[i-1]['text']):related=False
            if isinstance(deadline,str) and deadline not in ['', '未明确'] and deadline in line and related:valid.append(i)
        if deadline not in ['', '未明确'] and not valid:
            item['time_check']=dict(candidate_deadline=deadline,candidate_refs=times,reason='时间原句未核实，保留任务但时间显示未明确。')
            item['deadline']='未明确'
        if item.get('time_constraint'):valid=[];item['deadline']='未明确'
        item['time_refs']=valid
        item['refs']=list(dict.fromkeys([actual]+valid+item['refs']))[:8]
        body=re.sub(r'^[^：:]{1,20}[：:]', '',quote)
        conditional=re.match(r'^((?:如果|若|一旦)[^，,。]{2,80})[，,]',body)
        if conditional:
            if conditional.group(1) not in item['task']:item['task']=conditional.group(1)+'，'+item['task']
            item['status']='未说明';item['status_evidence']='';item['conditional_work']=True
        if item.get('status')=='未说明' and not conditional:
            states={'待开始':r'尚未开始|还没(?:有)?开始|暂未开始|还未开始','进行中':r'正在|已经开始|已开始','待确认':r'等待.{0,12}确认|待.{0,12}确认'}
            hits=[];task=item.get('task','')
            grams={task[i:i+2] for i in range(max(0,len(task)-1))}
            supplied=item.get('status_evidence','')
            state_quote=quote
            if isinstance(supplied,str) and supplied and any(supplied in rows[i-1]['line'] and (rows[i-1]['speaker']==owner or owner in rows[i-1]['text']) for i in item['refs']):state_quote=supplied
            for state,pattern in states.items():
                m=re.search(pattern,state_quote)
                if m and (sum(g in state_quote[:m.start()] for g in grams)>=2 or re.search(r'我(?:还没开始|正在|已经开始|等待)',state_quote)):hits.append(state)
            if len(hits)==1:item['status']=hits[0];item['status_evidence']=state_quote;item['status_derived_from_literal_quote']=True
    return '' 

def acceptance_refs(item,rows):
    focus=item['focus_ref'];candidates=set(item['refs'])|set(range(focus+1,min(len(rows),focus+2)+1))
    def explicit_reply(text):
        return bool(re.match(r'^(?:同意|确定(?:要做|这样|这么)|决定(?:采用|执行)|按这个|就这么|按照这个|就按|那就按|这个方案可以确定|这个方向可以确定)',text.strip()))
    return [i for i in sorted(candidates) if i!=focus and explicit_reply(rows[i-1]['text'])]

def active_commitment(item,rows):
    quote=item['task_quote']
    if PROPOSAL.search(quote) and not acceptance_refs(item,rows):return False
    if FUTURE.search(quote):return True
    names=list(dict.fromkeys([r['speaker'] for r in rows]+re.split(r'[、，,；;]',item.get('owner',''))))
    for name in names:
        if name and re.search(r'(?:需要|由|让|请)'+re.escape(name)+r'(?:去|来)?做',quote):return True
        if name and re.search(re.escape(name)+r'[，,：: ]*(?:先|来|要|需要|继续|再)?(?:负责|牵头|整理|核对|检查|测试|修复|优化|完善|联系|确认|补充|实现|处理|开发|评估|准备|编写|记录|建立|比较|通知|提供|完成|跟进|设计|部署)',quote):return True
    from minutes_task_evidence import owner_supported
    return bool(acceptance_refs(item,rows)) or q.verified_owner_continuation(item,rows) or owner_supported(item,rows)

def action_problem(item,rows):
    quote=item['task_quote'];task=item.get('task','')
    if not isinstance(task,str) or not task.strip():return '没有具体工作内容。'
    if re.search(r'(?:记录为|列为|列入|标为)(?:暂缓|待确认|不纳入)',task) and not re.search(r'我(?:会|负责|来).{0,8}记录',quote):return '范围决定归入暂缓栏目，不另造记录性执行任务。'
    if re.match(r'^.{0,12}(?:强调|指出|认为|提到|提出建议|建议)',task):return '候选描述发言或意见，不是具体会后执行动作。'
    if NEGATIVE.search(task):return '明确不做或暂缓是会议决议，不是待执行任务。'
    if re.search(r'不能.{0,12}(?:写成|变成|列为|当成)|不要.{0,12}(?:写成|变成|列为|当成)',quote):
        from minutes_task_evidence import owner_supported
        if not owner_supported(item,rows):return '用于说明纪要误写的反例，不是会后工作。'
    evaluation=bool(EVALUATE.search(task))
    if EVALUATE.search(quote) and UNDECIDED.search(quote) and re.search(r'开发|实现|上线|启用',task) and (not evaluation or re.search(r'并(?:开发|实现|上线|启用)',task)):return '只确定评估，尚未批准实施，未生成开发任务。'
    if NEGATIVE.search(quote) and not evaluation:
        # A sentence may reject A and explicitly retain B. Only B can be a task.
        positive=re.split(r'[，,；;。]',quote)
        positive=[part for part in positive if not NEGATIVE.search(part) and re.search(r'先|只保留|我会|负责',part)]
        grams={task[i:i+2] for i in range(max(0,len(task)-1)) if re.search(r'[\u4e00-\u9fffA-Za-z]',task[i:i+2])}
        if not positive or not any(sum(g in part for g in grams)>=2 for part in positive):return '原文已排除或暂缓该实施事项，未作为当前待办。'
    if not active_commitment(item,rows):return '原文是进展、问题、业务意见或未经接受的建议，没有明确会后工作承诺。'
    return ''

def _decision(item,quote=None):
    quote=quote if quote is not None else item['quote']
    return dict(title='暂缓或排除范围' if NEGATIVE.search(quote) else item.get('title','已确定安排'),text=quote,quote=quote,refs=list(item['refs']),focus_ref=item['focus_ref'])

def distinct_pending(items):
    retained=[]
    for item in items:
        topic=re.sub(r'(?:的)?(?:状态|方案|处理方式)?(?:仍|尚)?(?:未定|未决|未确认|待确认|未确定)$','',item['title'])
        neighboring=range(max(1,item['focus_ref']-2),item['focus_ref']+3)
        if len(topic)>=6 and any(previous['focus_ref'] in neighboring and old_topic==topic for old_topic,previous in retained):continue
        retained.append((topic,item))
    return [item for _,item in retained]

def _add_acceptance(item,rows):
    accepted=acceptance_refs(item,rows)
    required=[item['focus_ref']]+item.get('time_refs',[])+accepted[:1]
    item['refs']=list(dict.fromkeys(required+item['refs']))[:8]

def accepted_option(question,answer):
    if not question.rstrip().endswith(('？','?')) or '还是' not in question:return ''
    option=question.rsplit('还是',1)[1].strip('？?。 ')
    if not 5<=len(option)<=35:return ''
    reply=re.match(r'^((?:先|就先|就按|先按)[^，,。；吧]+)(?:吧|[，,。；]|$)',answer)
    if not reply:return ''
    normalized=reply[1].removeprefix('就')
    if len(normalized)<3 or not option.startswith(normalized):return ''
    if re.search(r'建议|考虑|是否|不确定|如果',option):return ''
    return option

def reconciliation_request(result,items):
    rows=q.source_rows(result['source_text'])
    seed=dict(result,source_text=rows[0]['line']) if result.get('long_source_requests') else result
    request=q.actions_request(seed,1,len(rows))
    schema=copy.deepcopy(request['format']['properties']['actions']['items']);props=schema['properties']
    props['candidate_id']=dict(type='string',enum=[item['candidate_id'] for item in items]);props['keep']=dict(type='boolean');props['reason']=dict(type='string')
    schema['properties']={k:props[k] for k in ['candidate_id','keep','reason']+list(k for k in props if k not in ['candidate_id','keep','reason'])}
    schema['required']+=['candidate_id','keep','reason']
    if result.get('long_source_requests'):
        props['refs']['items']['maximum']=len(rows);props['time_refs']['items']['maximum']=len(rows)
    request['format']=dict(type='object',properties=dict(items=dict(type='array',minItems=len(items),maxItems=len(items),items=schema)),required=['items'],additionalProperties=False)
    request['options']['num_predict']=4096
    request['messages'][0]['content']='你负责根据整场原文核对候选任务的最终版本，每个candidate_id必须恰好出现一次，不新增候选之外的工作。前面确实说过但后来明确取消、改派或改期的，要以最后确认更新；后来的普通建议不能覆盖已定安排。已取消、已完成、只是讨论、重复或没有依据的任务keep=false并说明原因，其他keep=true。允许把同一任务在不同段落的补充归并成完整工作，但不同交付成果不得混为一项。统一同一工作动作的表述，通知不能变执行，联系确认不能变制定。只确定评估不能扩成开发。未明确归属或时间填未明确，缺少负责人不能删除已明确接受的具体工作；没执行状态填未说明。共同整体目标不能变个人硬期限，不承诺本周完成不能写本周必须完成。task_quote和status_evidence必须为真实原句，focus_ref对应任务原句，refs包含所有实际引用尤其time_refs。日期和人名不得推算。deadline逐字保留完整时间短语及之前、之后、以内等边界，不把周五之前简写为周五。'
    request['messages'][1]['content']='整场原文：\n'+q.numbered_source(q.source_rows(result['source_text']))+'\n待核对任务：\n'+json.dumps(items,ensure_ascii=False)
    return apply_skill(request)

def reconcile_tasks(result,actions,call):
    records=[];retained=[];rows=q.source_rows(result['source_text']);review=result['minutes_sections']['review_items']
    for index,item in enumerate(actions):item['candidate_id']='action_'+str(index+1)
    if result['model']=='qwen3:14b':
        result['task_reconciliation']=dict(method='full_original_at_extraction_and_final_audit',full_source=True,batches=[])
        return actions
    for first in range(0,len(actions),6):
        batch=actions[first:first+6];raw,final=call(reconciliation_request(result,batch));data=q.complete_payload(raw,final,'items');items=data['items'];expected={i['candidate_id'] for i in batch}
        if len(items)!=len(batch) or {i.get('candidate_id') for i in items}!=expected:raise ValueError('V2整场任务核对未覆盖全部候选，未发布遗漏检查的结果。')
        originals={i['candidate_id']:i for i in batch}
        for item in items:
            if type(item.get('keep')) is not bool:raise ValueError('V2任务核对结论格式无效。')
            if not item['keep']:
                original=originals[item['candidate_id']]
                from minutes_task_evidence import explicit_supported
                if explicit_supported(original,rows):
                    item=dict(original,keep=True,reason='原文明确承担此项工作且未取消，缺少再次确认或日期不撤销任务。',reconciliation_override=dict(model_rejection=item.get('reason',''),policy='literal_explicit_commitment'))
                elif original.get('extraction')=='explicit_accepted_deliverable' and re.search(r'未指定|未明确负责人|没有负责人|缺少负责人|没有明确时间',item.get('reason','')):
                    item=dict(original,keep=True,reason='缺少负责人或时间不取消已明确接受的工作。')
                else:
                    review.append(dict(kind='actions',candidate=original,reason=item.get('reason') or '整场核对未支持该任务。'));continue
            item=dict(originals[item['candidate_id']],**item)
            reason=source_problem(item,'actions',rows,1,len(rows)) or action_problem(item,rows)
            if reason:review.append(dict(kind='actions',candidate=item,reason=reason));continue
            retained.append(item)
        records.append(dict(candidate_ids=sorted(expected),raw=data,full_source=True,done_reason=final.get('done_reason')))
    result['task_reconciliation']=dict(batches=records,full_source=True)
    return retained

def extract_batches(result,call):
    rows=q.source_rows(result['source_text']);n=len(rows)
    if result['model']!='qwen3:14b':
        window_rows=result.get('extraction_window_rows',WINDOW_ROWS)
        if type(window_rows) is not int or not 12<=window_rows<=48:raise ValueError('原文检查窗口无效。')
        queue=[(start,min(n,start+window_rows-1)) for start in range(1,n+1,window_rows)];categories=['actions','decisions','pending']
        while queue:
            start,end=queue.pop(0);raw,final=call(window_request(result,start,end))
            if final.get('done_reason')=='length' and end>start:
                mid=(start+end)//2;queue[:0]=[(start,mid),(mid+1,end)];yield dict(retry=True,start=start,end=end,reason='length');continue
            data=complete_window(raw,final,result.get('extraction_window_items',MAX_WINDOW_ITEMS))
            if any(len(v)==result.get('extraction_window_items',MAX_WINDOW_ITEMS) for v in data.values()) and end>start:
                mid=(start+end)//2;queue[:0]=[(start,mid),(mid+1,end)];yield dict(retry=True,start=start,end=end,reason='capacity');continue
            yield dict(start=start,end=end,full_context=False,categories=categories,neighbor_context=True,raw=data,done_reason=final.get('done_reason'))
        return
    for kind in ['actions','decisions','pending']:
        mid=max(1,n//2);queue=[(1,mid),(mid+1,n)] if kind!='pending' and n>24 else [(1,n)]
        while queue:
            start,end=queue.pop(0)
            if kind=='actions':request=q.actions_request(result,start,end)
            elif kind=='decisions':request=q.decision_request(result['source_text'],model=result['model'],enterprise=True,focus_start=start,focus_end=end)
            else:
                request=q.pending_request(result);row=request['format']['properties']['pending']['items'];row['properties']['focus_ref']=dict(type='integer',minimum=start,maximum=end);row['required'].append('focus_ref')
                request['messages'][0]['content']+='focus_ref标记原句所在的整场行号。已明确不做、暂缓或否决的事项应放决议，本步不重复；已经布置但缺负责人时间的任务，不是是否执行待确认。'
            request['options']['num_predict']=4096
            raw,final=call(request);limit=request['format']['properties'][kind]['maxItems']
            if final.get('done_reason')=='length' and end>start:
                mid=(start+end)//2;queue[:0]=[(start,mid),(mid+1,end)];yield dict(retry=True,start=start,end=end,kind=kind,reason='length');continue
            parsed=q.complete_payload(raw,final,kind)
            if len(parsed[kind])>=limit and end>start:
                mid=(start+end)//2;queue[:0]=[(start,mid),(mid+1,end)];yield dict(retry=True,start=start,end=end,kind=kind,reason='capacity');continue
            data=dict(actions=[],decisions=[],pending=[]);data[kind]=parsed[kind]
            yield dict(start=start,end=end,full_context=True,categories=[kind],raw=data,done_reason=final.get('done_reason'))


    # The closing commitments deserve an independent local pass: a full-source
    # focus prompt can attend to earlier work and omit the final assignments.
    tail_queue=[(start,min(n,start+11)) for start in range(max(1,n-23),n+1,12)] if n>24 else []
    while tail_queue:
        start,end=tail_queue.pop(0);raw,final=call(window_request(result,start,end))
        if final.get('done_reason')=='length' and end>start:
            mid=(start+end)//2;tail_queue[:0]=[(start,mid),(mid+1,end)];yield dict(retry=True,start=start,end=end,reason='length',supplement=True);continue
        data=complete_window(raw,final,result.get('extraction_window_items',MAX_WINDOW_ITEMS))
        if any(len(v)==result.get('extraction_window_items',MAX_WINDOW_ITEMS) for v in data.values()) and end>start:
            mid=(start+end)//2;tail_queue[:0]=[(start,mid),(mid+1,end)];yield dict(retry=True,start=start,end=end,reason='capacity',supplement=True);continue
        yield dict(start=start,end=end,full_context=False,categories=['actions','decisions','pending'],raw=data,done_reason=final.get('done_reason'),supplement=True)

def finalize(result,call,*,organize_final=True,audit_final=True,reconcile_final=True,extracted_batches=None,defer_finalization=False):
    source=result['source_text'];rows=q.source_rows(source);sections=result['minutes_sections']
    batches=[];actions=[];decisions=[];pending=[];progress=[];review=sections['review_items']
    attempts=[]
    for batch in (extract_batches(result,call) if extracted_batches is None else extracted_batches):
        if batch.get('retry'):attempts.append(batch);continue
        start,end=batch['start'],batch['end'];data=batch['raw'];batches.append(batch)
        for kind,items in data.items():
            if len(items)==result.get('extraction_window_items',MAX_WINDOW_ITEMS):q.capacity_warning(result,'第'+str(start)+'至'+str(end)+'行'+kind)
            for original in items:
                item=copy.deepcopy(original);reason=source_problem(item,kind,rows,start,end)
                if reason:review.append(dict(kind=kind,candidate=item,reason=reason));continue
                quote=_quote(item,kind)
                if RECORDING_EXAMPLE.search(quote):
                    review.append(dict(kind=kind,candidate=item,reason='原文是如何记录纪要的反例，未列为实际安排。'));continue
                if kind=='actions':
                    if NEGATIVE.search(quote):decisions.append(_decision(item,quote))
                    if DONE.search(quote) and not FUTURE.search(quote) and not re.search(r'区分|状态|分为|分类',quote):
                        if not re.search(r'尚未|未完成|没有完成|还没完成',quote):
                            speaker=rows[item['focus_ref']-1]['speaker'];comparison=re.sub(r'[^\w\u4e00-\u9fff]','',quote)
                            if comparison.startswith('我'):comparison=speaker+comparison[1:]
                            existing=[re.sub(r'[^\w\u4e00-\u9fff]','',v['text']) for v in sections['discussion_items']]
                            if not any(comparison and comparison in text for text in existing):progress.append(dict(title='已完成进展',text=(speaker+'：' if speaker else '')+quote,refs=item['refs']))
                        continue
                    reason=action_problem(item,rows)
                    if reason:review.append(dict(kind=kind,candidate=item,reason=reason));continue
                    times=item.get('time_refs',[])
                    if not isinstance(times,list) or len(times)>3 or any(type(i) is not int or i not in item['refs'] for i in times):
                        review.append(dict(kind=kind,candidate=item,reason='任务时间依据与本项引用不符，未作为正式待办。'));continue
                    if ('通知' in quote and '测试' in item['task'] and '通知' not in item['task']) or ('联系' in quote and '确认' in quote and '制定' in item['task']):
                        item['task_scope_repair']=dict(original=item['task'],policy='verbatim_work_commitment')
                        item['task']=re.sub(r'^.*?[：:]', '',quote) if re.match(r'^[^：:]{1,20}[：:]',quote) else quote
                        item['task']=re.sub(r'^我(?:会|负责|先|将|来)', '',item['task']).strip('。')
                    _add_acceptance(item,rows)
                    roster=list(dict.fromkeys(r['speaker'] for r in rows if r['speaker'] and not re.search(r'未确认|匿名|分段',r['speaker'])))
                    pairs=[]
                    speaker=rows[item['focus_ref']-1]['speaker']
                    # Split independently assigned work only from literal source
                    # clauses, including self-assignment and named follow-ups.
                    for clause in re.split(r'[，,；;。]',quote):
                        clause=re.sub(r'^[^：:]{1,20}[：:]', '',clause).strip()
                        for name in roster:
                            lead=r'(?:'+re.escape(name)+r'(?:先|将|会)?|我)' if name==speaker else re.escape(name)+r'(?:先|将|会)?'
                            match=re.match(lead+r'(负责|整理|拟定|检查|确认|提供|核对|准备)(.+)',clause)
                            if match:
                                verb,work=match.groups();pairs.append((name,('' if verb=='负责' else verb)+work.strip()));break
                            if re.search(r'由'+re.escape(name)+r'(?:先|负责|和|与)',clause):
                                pairs.append((name,clause));break
                    if len(pairs)>1 and not re.search(r'共同|一起',quote):
                        for name,work in pairs:
                            split=dict(item,owner=name,task=work,deadline='未明确',time_refs=[],status='未说明',status_evidence='',assignment_split_from_verbatim=True)
                            actions.append(split)
                    else:actions.append(item)
                elif kind=='decisions':
                    if re.search(r'这(?:里|句|个)的重点|不能.{0,12}(?:写成|变成|列为|当成)',quote) and not re.search(r'本轮不做|决定|同意',quote):
                        review.append(dict(kind=kind,candidate=item,reason='原文是如何记录纪要的反例，不是实际决定。'));continue
                    if re.search(r'没有确定(?:方案|结论)|尚未确定|暂未确定',quote) and not NEGATIVE.search(quote) and not re.search(r'但是|不过|但已|并决定|同时决定|先(?:采用|实施|执行)',quote):
                        pending.append(item)
                        continue
                    if PROPOSAL.search(quote) and not acceptance_refs(item,rows):review.append(dict(kind=kind,candidate=item,reason='未获确认的个人建议，不是会议决议。'));continue
                    focus=item['focus_ref']
                    option=accepted_option(rows[focus-2]['text'],rows[focus-1]['text']) if focus>1 else ''
                    if option:item['refs']=list(dict.fromkeys(item['refs']+[focus-1]))[:8]
                    decisive=bool(option or NEGATIVE.search(quote) or ACCEPT.search(quote) or FUTURE.search(quote) or re.search(r'必须|不得|不能|禁止|统一|分成|第一阶段|本周优先|只有.{0,30}才',quote) or active_commitment(dict(item,task_quote=quote),rows))
                    if not decisive:review.append(dict(kind=kind,candidate=item,reason='原句是背景或讨论，没有明确接受的安排。'));continue
                    _add_acceptance(item,rows);decisions.append(item)
                else:
                    if NEGATIVE.search(quote):decisions.append(_decision(item,quote));continue
                    if not UNDECIDED.search(quote):review.append(dict(kind=kind,candidate=item,reason='原句未说明尚未决定或等待确认，不作为待确认事项。'));continue
                    title=re.sub(r'[^\u4e00-\u9fff]','',item.get('title',''))
                    confirmed=re.findall(r'([^。；，]{2,50})确定要做',quote)
                    if any(re.sub(r'[^\u4e00-\u9fff]','',part) in title for part in confirmed) and re.search(r'是否|未定|不确定',title):
                        review.append(dict(kind=kind,candidate=item,reason='标题把已确定的对象写成未定，未作为待确认事项。'));continue
                    pending.append(item)
    # Preserve explicit exclusions even when the extraction model omits them.
    # These remain candidates and undergo the same full-context factual audit.
    for previous,row in zip(rows,rows[1:]):
        if previous['speaker']==row['speaker'] or not previous['speaker'] or not row['speaker']:continue
        option=accepted_option(previous['text'],row['text'])
        if option and not any(d['focus_ref']==row['id'] for d in decisions):
            decisions.append(dict(title='确认处理方式',text=option,quote=row['text'],refs=[previous['id'],row['id']],focus_ref=row['id'],extraction='literal_answer_to_explicit_options'))
    for row in rows:
        if NEGATIVE.search(row['text']) and not RECORDING_EXAMPLE.search(row['text']) and not any(row['text'] in d['quote'] for d in decisions):
            decisions.append(dict(title='阶段范围与暂缓事项',text=row['text'],quote=row['text'],refs=[row['id']],focus_ref=row['id'],extraction='literal_explicit_exclusion'))
    existing_pending_quotes={item['quote'] for item in pending}
    for row in rows:
        for clause in re.split(r'[。；;]',row['text']):
            clause=clause.strip()
            explicit=re.search(r'是否.{0,30}(?:再决定|再确定|未确定|不确定)|暂时不确定|还没(?:有)?确定|尚未确定',clause)
            if not explicit or NEGATIVE.search(clause) or any(clause in old for old in existing_pending_quotes):continue
            # Keep the exact unresolved clause; do not import an earlier date
            # or claim the already-assigned evaluation is itself undecided.
            subject=re.search(r'评估([^，。；]{1,30}?)(?:的)?开发成本',row['text'])
            display=clause;title='尚需确认的事项'
            if subject and '是否开发' in clause:
                topic=subject.group(1).rstrip('的');display=clause.replace('是否开发',topic+'是否开发',1);title=topic+'是否开发'
            pending.append(dict(title=title,text=display,quote=clause,focus_ref=row['id'],refs=[row['id']],extraction='literal_unresolved_clause'))
            existing_pending_quotes.add(clause)
    for row in rows:
        for clause in re.split(r'[。；;]',row['text']):
            found=re.search(r'^([^，,]{2,35}?)确定要做',clause.strip())
            if not found:continue
            subject=found.group(1).strip()
            if subject.startswith(('这个','那个','上述','该方案')):continue
            if any(subject.replace(' ','') in item.get('task','').replace(' ','') for item in actions):continue
            actions.append(dict(focus_ref=row['id'],refs=[row['id']],task_quote=clause.strip(),task='做'+subject,owner='未明确',deadline='未明确',time_refs=[],status='未说明',status_evidence='',extraction='explicit_accepted_deliverable'))
    # A nearby explicit state reply may qualify an assigned task. Require the
    # same named owner and substantial task wording, and retain its exact ref.
    for item in actions:
        if item.get('status')!='未说明' or item.get('conditional_work'):continue
        task=item.get('task','');owner=item.get('owner','未明确')
        grams={task[i:i+2] for i in range(max(0,len(task)-1))}
        focus=item['focus_ref']
        nearby=[r for r in rows if focus<=r['id']<=focus+2 and r['speaker']==owner and re.search(r'尚未开始|还没(?:有)?开始|还未开始',r['text']) and sum(g in r['text'] for g in grams)>=2]
        if len(nearby)==1:
            row=nearby[0];item['refs']=list(dict.fromkeys(item['refs']+[row['id']]))[:8]
            item['status']='待开始';item['status_evidence']=row['text']
    # Object-fronted self commitments are easy for extraction to omit, e.g.
    # “A、B和C，我会先做技术评估，不承诺本周完成”. Keep the exact statement;
    # the normal owner/source guards and full-context model audit still apply.
    for row in rows:
        text=row['text']
        if not re.search(r'^[^，。]{6,100}[，,]我会(?:先|继续|再)?(?:做|评估|研究|分析|核对|整理|排查|测试|修复|实现|开发|准备|完成)[^。]{0,100}',text):continue
        if any(a.get('focus_ref')==row['id'] for a in actions):continue
        item=dict(focus_ref=row['id'],refs=[row['id']],task_quote=text,task=text.rstrip('。'),owner=row['speaker'] or '未明确',deadline='未明确',time_refs=[],status='未说明',status_evidence='',extraction='literal_object_fronted_self_commitment')
        if not source_problem(item,'actions',rows,1,len(rows)) and not action_problem(item,rows):actions.append(item)
    for row in rows:
        if any(a.get('focus_ref')==row['id'] for a in actions):continue
        for clause in re.split(r'[，,。；;]',row['text']):
            if re.search(r'是否|能否|建议|考虑|如果|假如',clause):continue
            for name in dict.fromkeys(r['speaker'] for r in rows if r['speaker']):
                if not re.search(r'(?:需要|由|让|请)'+re.escape(name)+r'(?:先|来|去)?(?:做|负责)',clause):continue
                item=dict(focus_ref=row['id'],refs=[row['id']],task_quote=row['text'],task=clause.strip(),owner=name,deadline='未明确',time_refs=[],status='未说明',status_evidence='',extraction='literal_named_assignment')
                if not source_problem(item,'actions',rows,1,len(rows)) and not action_problem(item,rows):actions.append(item)
    # Recall explicit source assignments across the whole meeting. Semantic
    # extraction may select an adjacent proposal and miss the accepted division
    # of work. Literal clauses are candidates, never auto-approved facts.
    roster=list(dict.fromkeys(r['speaker'] for r in rows if r['speaker'] and not re.search(r'未确认|匿名|分段',r['speaker'])))
    verbs=r'负责|拟定|编制|整理|核对|检查|测试|修复|优化|完善|联系|确认|补充|实现|处理|开发|评估|准备|编写|记录|建立|比较|通知|提供|提交|发送|完成|跟进|设计|部署'
    for row in rows:
        covered={a.get('owner') for a in actions if a.get('focus_ref')==row['id']}
        for clause in re.split(r'[，,。；;]',row['text']):
            clause=clause.strip();owner=None
            for name in roster:
                if re.match(re.escape(name)+r'(?:先|将|会|继续)?(?:'+verbs+r')',clause) or re.search(r'由'+re.escape(name)+r'(?:先|负责|和|与)',clause):owner=name;break
            if not owner and (not re.match(r'^(?:好的|同意|确认|没问题)',row['text']) or any(n!=row['speaker'] for n in covered)) and re.match(r'我(?:也会|会|负责|准备|将|来)(?:先|继续|再|重点)?(?:'+verbs+r')',clause):owner=row['speaker']
            if not owner or owner in covered or re.search(r'^(?:是否|能否)|我建议|可以考虑',clause):continue
            if re.search(r'^(?:'+ '|'.join(re.escape(n) for n in roster)+r')(?:先|将|会|继续)?(?:'+verbs+r')(?:过|了)',clause):continue
            work=re.sub(r'^我(?:也会|会|负责|准备|将|来)(?:先|重点)?', '',clause)
            if re.fullmatch(r'(?:再|先|尽快|继续|及时)?(?:确认|推进|跟进|反馈|完成|配合|查看|处理)',work):
                context=next((sentence.strip() for sentence in re.split(r'[。；;]',row['text']) if clause in sentence),'')
                if len(context)<len(clause)+8:continue
                work=context
            item=dict(focus_ref=row['id'],refs=[row['id']],task_quote=row['text'],task=work,owner=owner,deadline='未明确',time_refs=[],status='未说明',status_evidence='',extraction='literal_explicit_work_assignment_recall')
            if not source_problem(item,'actions',rows,1,len(rows)) and not action_problem(item,rows):actions.append(item);covered.add(owner)
    if defer_finalization:
        # Reuse the 4B source-bound pledge scope. Only this narrow continuation
        # relation is recalled; general opinions or unnamed future work are not.
        from minutes_tasks import extract_verified
        from minutes_source_catalog import clauses,catalogue
        verified,_=extract_verified(source);by_clause={c['id']:c for c in clauses(source)};units={u['id']:u for u in catalogue(source)}
        line_map={};ordinal=0
        for turn,line in enumerate(source.splitlines()):
            if line.strip():ordinal+=1;line_map[turn]=ordinal
        for task in verified:
            if task['owner_binding']!='self_pledge_continuation':continue
            clause=by_clause[task['clause_id']];focus=line_map[clause['turn']]
            refs=sorted({line_map[units[i]['turn']] for i in task['source_ids']})
            time_refs=sorted({line_map[units[i]['turn']] for i in task['field_evidence']['deadline']['source_ids']})
            existing=next((a for a in actions if re.sub(r'[\s，,。；;]','',a['task'])==re.sub(r'[\s，,。；;]','',task['task']) and a.get('owner') in [task['owner'],'未明确','']),None)
            if existing:
                existing['owner']=task['owner'];existing['refs']=sorted(set(existing['refs']+refs));existing['owner_binding']='self_pledge_continuation'
            else:actions.append(dict(task=task['task'],owner=task['owner'],deadline=task['deadline'],status='未说明',status_evidence='',task_quote=clause['text'],focus_ref=focus,refs=refs,time_refs=time_refs,owner_binding='self_pledge_continuation',extraction='verified_adjacent_self_pledge_recall'))
    # Remove exact repeats before the model reviews finality. Otherwise an
    # assignment and its identical self-confirmation can both be rejected as
    # duplicates. Keep distinct work, owners, dates, and execution states apart.
    deduped=[];identities={}
    for item in actions:
        key=tuple(re.sub(r'\s+','',item.get(k,'')) for k in ['task','owner','deadline','status'])
        if key in identities:
            old=identities[key];old['refs']=list(dict.fromkeys(old['refs']+item['refs']))[:8]
            old.setdefault('duplicate_source_refs',[]).append(item['focus_ref']);continue
        identities[key]=item;deduped.append(item)
    result['pre_reconciliation_duplicates_removed']=len(actions)-len(deduped)
    for row in rows:
        if row['speaker'] and re.match(r'^准备(?:展示|开发|实现|增加|提供)',row['text']):
            item=dict(focus_ref=row['id'],refs=[row['id']],task_quote=row['text'],task=re.sub(r'^准备','',row['text']).strip('。'),owner=row['speaker'],deadline='未明确',time_refs=[],status='未说明',status_evidence='',extraction='literal_elliptical_self_plan')
            if not source_problem(item,'actions',rows,1,len(rows)) and not action_problem(item,rows):deduped.append(item)
    from minutes_task_evidence import recall,bind_actions,clean_titles,commitments,mixed_assignment
    literal_proofs=commitments(rows)
    deduped=[item for item in deduped if not mixed_assignment(item,literal_proofs)]
    deduped=recall(deduped,rows)
    actions=reconcile_tasks(result,deduped,call) if reconcile_final and not defer_finalization else deduped
    actions=bind_actions(actions,rows)
    # Reuse source/name/time checks without allowing a malformed candidate to
    # become a fact. Completed/prohibited work has already been routed above.
    def checked(discussions,ds,acts):
        return q.finish_result(source,json.dumps(dict(discussions=discussions,decisions=ds,actions=acts),ensure_ascii=False),dict(done=True),model=result['model'],enterprise=True,allow_empty=True,max_discussions=max(32,len(discussions)))
    kept_actions=[];kept_decisions=[]
    for items,key in [(actions,'actions'),(decisions,'decisions')]:
        for first in range(0,len(items),16):
            chunk=items[first:first+16];got=checked([],chunk if key=='decisions' else [],chunk if key=='actions' else [])
            review+=got['minutes_sections']['review_items'];progress+=got['minutes_sections']['discussion_items']
            (kept_actions if key=='actions' else kept_decisions).extend(got['minutes_sections'][key])
    got=checked(progress,[],[]) if progress else None
    if got:sections['discussion_items']+=got['minutes_sections']['discussion_items']
    got=checked(pending,[],[]) if pending else None
    sections['pending']=got['minutes_sections']['discussion_items'] if got else []
    def unique(items,fields):
        seen=set();out=[]
        for item in items:
            identity=tuple(re.sub(r'[\s，,。；;：:]','',re.sub(r'^(?:[^：:]{1,20}[：:])?(?:同意[，,。]|好的[，,。])?', '',item[k])) if k=='quote' else re.sub(r'\s+','',item[k]) for k in fields)
            if identity in seen:continue
            seen.add(identity);out.append(item)
        return out
    sections['actions']=unique(kept_actions,['task','owner','deadline','status'])
    sections['decisions']=unique(kept_decisions,['quote'])
    sections['pending']=distinct_pending(unique(sections['pending'],['quote']))
    sections['discussion_items']=unique(sections['discussion_items'],['text'])
    if defer_finalization:
        result['deferred_presentation']=True
        result['minutes']=q.render(sections)
        return result
    from minutes_editorial import organize
    clean_titles(sections,rows)
    if organize_final:result=organize(result,call)
    clean_titles(sections,rows)
    for kind in q.audit_kinds(result):
        for index,item in enumerate(sections[kind]):item['audit_id']='v2_'+kind+'_'+str(index+1)
    coverage={}
    for kind in ['actions','decisions','pending']:
        covered=[i for b in batches if not b.get('supplement') and kind in b['categories'] for i in range(b['start'],b['end']+1)]
        if covered!=list(range(1,len(rows)+1)):raise ValueError('V2原文区间存在遗漏或重叠，未发布声称完整的结果。')
        coverage[kind]=len(covered)
    result['enterprise_extraction']=dict(version='2.0',batches=batches,retried_windows=attempts,covered_source_rows=len(rows),coverage_by_category=coverage,all_source_windows_completed=True,full_context_each_window=all(b['full_context'] for b in batches),closing_local_recheck=any(b.get('supplement') for b in batches),full_source_final_reconciliation=True)
    result['action_extraction']=dict(source_bound=True,method='v2_source_windows')
    result['pending_extraction']=dict(source_bound=True,method='v2_source_windows')
    result['plan_extraction']=dict(source_bound=True,method='v2_source_windows')
    result['discussion_refinement']=dict(source_bound=True,method='direct_discussion_with_source_audit')
    if audit_final:result=q.audit_result(result,call);q.add_missing_task_details(result)
    from minutes_task_evidence import deduplicate
    sections['actions']=deduplicate(bind_actions(sections['actions'],rows))
    from minutes_editorial import finish_chapters
    if not organize_final:
        result['evidence_only']=True;sections['discussions']=[item['text'] for item in sections['discussion_items']]
        result['minutes']=q.render(sections);return result
    finish_chapters(result)
    if not sections.get('meeting_summary'):
        raise ValueError('整场录音总结未通过依据检查，本次未替换原有纪要；不会发布缺少总结的新结果。')
    result['content_organization']['audit']='complete'
    sections['discussions']=[item['text'] for item in sections['discussion_items']]
    result['minutes']=q.render(sections);return result
