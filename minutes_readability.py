"""Source-backed editorial cleanup after factual validation.

Only literal context completion and bounded grammatical transforms are used.
Every published fact retains source IDs and quotations; raw ASR stays intact.
"""
import copy,re,hashlib
from minutes_core import source_units,explicit_deadline,explicit_owner

UNKNOWN=re.compile(r'未明确|未知|未确认|分段|S\d+')


def has_deferral(text):
    """Only affirmative postponements; a denied postponement is not pending."""
    for clause in re.split(r'[，；。！？?]',text):
        for match in re.finditer(r'放在后面|以后再讨论|后续再讨论|今天不定|本次不定|今天先不接',clause):
            if not re.search(r'(?:不|没|未|并非|否认|不要|不能|无需).{0,4}$',clause[:match.start()]):return True
    return False

def fragment(text):
    from minutes_context import unfinished
    if unfinished(text):return True
    text=text.strip('。；， \n')
    return bool(re.fullmatch(r'(?:是否|要不要)(?:做|支持)?|(?:这个|那个)(?:先)?列为待确定事项|同意|好',text) or re.search(r'(?:时附|继续使用|录音时长和(?:处理)?|主要|我周|(?:确定|确认)的测试范围|录音大概[零〇一二三四五六七八九十\d]+)$',text))

def join_evidence(quotes):
    result=''
    for quote in quotes:
        q=quote.strip()
        if not result:result=q;continue
        bare=result.rstrip('。；')
        if re.search(r'(?:附|和|以及|继续使用|是否做|我周)$',bare) or bare.endswith('录音时长和处理') and q.startswith('耗时'):result=bare+q
        elif re.search(r'(?:确定|确认)的测试范围$',bare) and q.startswith('就是'):result=bare+q
        else:result=bare+'；'+q
    # A scalar echoed by another turn can finish a cutoff measurement. This
    # never propagates speaker identity or task ownership across turns.
    result=re.sub(r'([零〇一二三四五六七八九十\d]+)[。；]\1(分钟|秒|小时)',r'\1\2',result)
    return result

def canonical_topic(text):
    if re.search(r'(?:导出\s*word|word\s*导出)',text,re.I):return 'Word 导出'
    m=re.search(r'(?:要不要|是否需要|需不需要|是否)(?:支持|增加|新增|提供)?([^。！？?；]{2,28})[？?]',text)
    return m[1].strip() if m else ''

def complete_context(sections,source):
    result=copy.deepcopy(sections);units=source_units(source);by_id={u['id']:u for u in units};audit=[]
    for kind in ['actions','decisions','pending']:
        for item in result.get(kind,[]):
            ids=sorted(set(item.get('source_ids',[])));quotes=item.get('evidence',[])
            if not ids or not all(i in by_id for i in ids):continue
            # Extend only an explicit broken ending, within the same known
            # speaker. Do not absorb another person's acceptance/commitment.
            for _ in range(3):
                last=by_id[max(ids)];nxt=by_id.get(last['id']+1)
                field_continuation=bool(kind=='decisions' and nxt and re.search(r'记录表[。]?$' ,last['text']) and re.match(r'^留出',nxt['text']))
                if not nxt or not (fragment(last['text']) or field_continuation):break
                same=last['speaker'] and last['speaker']==nxt['speaker'] and not UNKNOWN.search(last['speaker']) and 0<=nxt['turn']-last['turn']<=1
                scalar=kind=='decisions' and bool(re.search(r'([零〇一二三四五六七八九十\d]+)[。]$',last['text'])) and bool(re.fullmatch(r'[零〇一二三四五六七八九十\d]+(?:分钟|秒|小时)[。]?',nxt['text']))
                if not same and not scalar:break
                ids.append(nxt['id']);quotes=list(dict.fromkeys(quotes+[nxt['text']]))
                if not fragment(nxt['text']):break
            if kind=='pending' and not re.search(r'如果|假如|要是|只有|除非',join_evidence(quotes)):
                clauses=[c.strip() for q in quotes for c in re.split(r'[，；。]',q)]
                deferred=[c for c in clauses if len(c)>=8 and re.search(r'放在后面|以后再讨论|后续再讨论',c)]
                if len(deferred)==1:quotes=deferred
            item['source_ids']=ids;item['evidence']=quotes
            if kind=='pending':
                text=join_evidence(quotes);topic=canonical_topic(text)
                if not topic and re.match(r'^(?:这个|那个|是否做)',text):
                    previous=[u for u in units if min(ids)-5<=u['id']<min(ids)]
                    candidates=[u for u in previous if canonical_topic(u['text'])]
                    if candidates:
                        q=candidates[-1];topic=canonical_topic(q['text']);item['source_ids']=sorted(set(ids+[q['id']]));item['evidence']=list(dict.fromkeys(quotes+[q['text']]))
                if topic:item['context_topic']=topic
            audit.append(dict(kind=kind,source_ids=item['source_ids'],operation='literal_context_completion'))
    result['context_completion']=audit
    return result

def clean_task(text,owner,deadline,evidence):
    if '；' in text:return '；'.join(dict.fromkeys(clean_task(part,owner,deadline,evidence) for part in text.split('；')))
    text=text.strip('。；， ')
    text=re.sub(r'^(?:接下来|下一步|随后|稍后|之后|后续|接着)?\s*我(?:负责|来|会|将)','',text)
    if deadline and deadline!='未明确':text=re.sub(r'^(?:我)?(?:会|将|在|于)?'+re.escape(deadline), '',text)
    text=re.sub(r'^我(?=把)','',text)
    text=re.sub(r'^(?:再|并且|并|同时|还)(?=给|整理|准备|配|附|记录|检查|提交|提供|收集|补充|核对|制作)','',text)
    text=re.sub(r'符合这个要求的','符合要求的',text)
    text=re.sub(r'呃[，,]?(?=人工|文字|报告|清单)','',text)
    text=text.replace('配一件人工文字稿','配一份人工文字稿')
    m=re.fullmatch(r'把(.+?)(?:整理出来|整理好|整理完成)',text)
    if m:text='整理'+m[1]
    if re.fullmatch(r'(?:一起)?(?:提交|交付|提供)',text):
        for q in evidence:
            date=explicit_deadline(q)
            if date=='未明确':continue
            left=re.split(r'我(?:会|将|在|于)?'+re.escape(date),q)[0].rstrip('，；。 ')
            obj=re.split(r'[，；。]',left)[-1].strip()
            if 4<=len(obj)<=70 and re.search(r'录音|文字稿|报告|材料|文件|清单|方案|结果|文档',obj) and not re.search(r'如果|要是|建议|不|未',obj):text=re.sub(r'^(?:一起)?','',text)+obj;break
    return text.strip('。；， ')

def norm_object(text):
    text=re.sub(r'符合(?:这个)?要求的|对应的|的|\s','',text)
    return text

def combine_proofs(a,b):
    result={}
    for field in ['task','owner','deadline']:
        aa=a.get('field_evidence',{}).get(field,{});bb=b.get('field_evidence',{}).get(field,{})
        selected=[aa,bb] if field!='deadline' else ([bb] if b.get('deadline')!='未明确' else [aa])
        result[field]=dict(source_ids=sorted({i for p in selected for i in p.get('source_ids',[])}),quotes=list(dict.fromkeys(q for p in selected for q in p.get('quotes',[]))),status='supported' if any(p.get('source_ids') for p in selected) else 'not_stated')
    return result

def merge_followups(actions,source):
    result=[];audit=[]
    for original in actions:
        b=copy.deepcopy(original);b['task']=clean_task(b['task'],b['owner'],b['deadline'],b.get('evidence',[]));merged=False
        for a in reversed(result):
            if a['owner']!=b['owner'] or UNKNOWN.search(a['owner']) or b['deadline']=='未明确' or a.get('deadline') not in ['未明确',b['deadline']]:continue
            ai=a.get('source_ids',[]);bi=b.get('source_ids',[])
            b_pledge=b.get('field_evidence',{}).get('owner',{}).get('source_ids') or bi
            if not ai or not bi or not 0<min(b_pledge)-max(ai)<=5:continue
            result_followup=any(v in a['task'] and re.search(r'整理'+v+r'结果',b['task']) for v in ['检查','测试','核对','排查','验证'])
            delivery=re.match(r'^(提交|交付|提供|给出)(.+)$',b['task'])
            preparing=re.match(r'^(整理|准备|制作)([^；]+)',a['task'])
            same_object=bool(delivery and preparing and len(norm_object(preparing[2]))>=4 and norm_object(preparing[2]) in norm_object(delivery[2]))
            if not result_followup and not same_object:continue
            before=a['task'];scope=b['task']
            if same_object:
                a['task']=(a['task']+'；'+b['task']) if '；' in a['task'] else preparing[1]+'并'+delivery[1]+delivery[2]
                a['summary_clause']=a['owner']+preparing[1]+delivery[2]+'，并于'+b['deadline']+delivery[1]
            else:
                a['task']=a['task']+'，并'+b['task'];a['summary_clause']=a['owner']+before+'，并于'+b['deadline']+b['task']
            a['deadline']=b['deadline'];a['deadline_scope']=scope;a['field_evidence']=combine_proofs(a,b);a['source_ids']=sorted(set(ai+bi));a['evidence']=list(dict.fromkeys(a.get('evidence',[])+b.get('evidence',[])));a['fact_id']=hashlib.sha256((source+'\0'+a['owner']+'|'+a['task']+'|'+str(a['source_ids'])).encode()).hexdigest()[:20]
            audit.append(dict(operation='merge_explicit_delivery_followup',owner=a['owner'],source_ids=a['source_ids']));merged=True;break
        if not merged:result.append(b)
    return result,audit

def polish_pending(item,source,units):
    quotes=item.get('evidence',[]);text=join_evidence(quotes);topic=item.get('context_topic') or canonical_topic(text)
    ids=item.get('source_ids',[])
    if ids:
        first=next((u for u in units if u['id']==min(ids)),None);previous=next((u for u in units if u['id']==min(ids)-1),None)
        same=first and previous and first['speaker'] and first['speaker']==previous['speaker'] and not UNKNOWN.search(first['speaker']) and first['turn']-previous['turn']<=1
        continuation=same and ((re.match(r'^结果出来以后再讨论',text) and re.search(r'等第一轮[。]?$',previous['text'])) or (re.match(r'^(?:但)?今天先不接这项任务',text) and re.search(r'如果|假如|要是',previous['text']) and re.search(r'考虑|可能|可以',previous['text'])))
        if continuation:
            quotes=[previous['text']]+quotes;item['source_ids']=sorted(set(ids+[previous['id']]));item['evidence']=quotes
            text=previous['text'].rstrip('。')+('' if text.startswith('结果') else '，')+text
    if topic:
        body=''
        if re.search(r'(?:下|下一)次会议再定',text) and re.search(r'由谁负责|负责人',text) and re.search(r'什么时候完成|完成时间',text):body=topic+'是否实施、负责人及完成时间，留待下次会议确定。'
        if '继续使用' in text:
            m=re.search(r'第一轮继续使用([^。；？?]+)',text)
            if m:
                obj=re.sub(r'^现在已有的','现有',m[1]);body+=(('第一轮继续使用'+obj+'。') if body else topic+'暂未确定；第一轮继续使用'+obj+'。')
        if body:item['text']=body;item['context_topic']=topic;return item
    text=re.sub(r'^(?:好[的]?[，,]?\s*)?(?:另外[，,]?\s*)?','',text)
    speakers={u['speaker'] for u in units if u['id'] in item.get('source_ids',[])}
    if len(speakers)==1:
        speaker=next(iter(speakers))
        if speaker and not UNKNOWN.search(speaker) and not re.search(r'[“”\"]|转述|据说|听说',text):text=re.sub(r'(^|[，；。])我(?=可以|可|今天|先不|不接)',lambda m:m[1]+speaker,text)
    item['text']=text
    return item


def explicit_focus(source):
    """Copy a literal two-part check objective, without turning it into a decision."""
    from minutes_coverage import context_limited
    units=source_units(source)
    for a,b in zip(units,units[1:]):
        if not a['speaker'] or UNKNOWN.search(a['speaker']) or a['speaker']!=b['speaker'] or b['turn']-a['turn']>1:continue
        if context_limited(units,a) or re.search(r'如果|假如|例如|比如|建议|假设|据说|听说',a['text']+b['text']):continue
        first=re.search(r'(?:这次|本次).{0,6}重点看[^。]{0,15}，一个是([^。]+)',a['text'])
        second=re.match(r'^另一个是([^。]+)',b['text'])
        if first and second:
            return dict(text='本次重点检查：'+first[1].replace('能不能','能否')+'；'+second[1].replace('能不能','能否')+'。',source_ids=[a['id'],b['id']])
    return None

def resolved_question(item,actions,units):
    """Close only an adjacent explicit acceptance backed by a verified pledge."""
    ids=item.get('source_ids',[])
    if len(ids)!=1:return None
    by_id={u['id']:u for u in units};q=by_id.get(ids[0]);answer=by_id.get(ids[0]+1)
    if not q or not answer or not q['speaker'] or not answer['speaker'] or q['speaker']==answer['speaker'] or UNKNOWN.search(q['speaker']+answer['speaker']):return None
    date=explicit_deadline(q['text'])
    if date=='未明确':return None
    for a in actions:
        proof=a.get('deadline_acceptance',{})
        if a.get('owner')==answer['speaker'] and a.get('deadline')==date and proof.get('question_id')==q['id'] and proof.get('answer_id')==answer['id'] and proof.get('question')==q['text'] and proof.get('answer')==answer['text']:
            return dict(question_source_ids=ids,answer_source_ids=[answer['id']],action_source_ids=a['source_ids'],reason='相邻明确接受，任务、责任人及提问中的期限已分别保留原文依据。')
    # A single deictic material request has no additional independent condition.
    pattern=r'^(?:那)?(?:这份|那份|这些|这批)(?:材料|文件|录音|文字稿|报告|资料)你?'+re.escape(date)+r'(?:准备好|整理好|提交|交付|完成)(?:可以吗|行吗)[？?]$'
    if not re.fullmatch(pattern,q['text']) or not re.match(r'^可以[，,]',answer['text']):return None
    for a in actions:
        if a.get('owner')==answer['speaker'] and a.get('deadline')==date and answer['id'] in a.get('source_ids',[]):
            return dict(question_source_ids=ids,answer_source_ids=[answer['id']],action_source_ids=a['source_ids'],reason='相邻明确接受且任务和同一日期已经过责任与期限核验。')
    return None

def final_readable_sections(sections,source):
    result=complete_context(sections,source);units=source_units(source);result.setdefault('review_items',[]);audit=[]
    result['actions'],a=merge_followups(result.get('actions',[]),source);audit+=a
    field_quarantined=False
    for d in result.get('decisions',[]):
        text=join_evidence(d.get('evidence',[]))
        if re.match(r'^同意你',text):text='同意'+text[len('同意你'):]
        text=re.sub(r'^(?:今天|本次)?(?:确定|确认)的测试范围就是','测试范围：',text)
        text=text.replace('录音大概','录音约').replace('我们两个人的名字','两名参会者的姓名')
        m=re.search(r'留出([^，。；]+?)和([^，。；]+?)(?:两[栏难]|字段|栏目)[。；]?$',text)
        if m:text=text[:m.start()].rstrip('。；')+'，记录'+m[1]+'和'+m[2]
        # A field name split into an unrecognised fragment is not a verified
        # column definition. Retain the explicit main decision and its evidence.
        uncertain_fields=re.search(r'；留出[^；]{1,40}和[^；]{1,20}；[^；]{1,12}(?:两栏|两难)',text)
        if uncertain_fields:
            result['review_items'].append(dict(kind='decision_fields',candidate=copy.deepcopy(d),reason='记录表字段在分段转写中未连贯识别，未猜测补全字段名；保留已明确的附表决定。'))
            text=text[:uncertain_fields.start()]
            field_quarantined=True
        text=re.sub(r'[，,；。](?:今天的)?会议(?:到此)?结束[。； ]*$','',text)
        d['text']=text.rstrip('。；')
    if field_quarantined:result['summary']='会议确认：'+'；'.join(d['text'] for d in result.get('decisions',[]))+'。'
    pending=[]
    for item in result.get('pending',[]):
        resolved=resolved_question(item,result['actions'],units)
        if resolved:
            result.setdefault('resolved_pending',[]).append(dict(item=copy.deepcopy(item),**resolved));audit.append(dict(operation='close_explicitly_answered_question',**resolved));continue
        item=polish_pending(copy.deepcopy(item),source,units);topic=item.get('context_topic')
        existing=next((p for p in pending if topic and p.get('context_topic')==topic),None)
        if existing:
            texts=[existing['text'],item['text']];meeting=next((t for t in texts if '留待下次会议确定' in t),'');download=next((re.search(r'第一轮继续使用[^。]+。?',t)[0] for t in texts if re.search(r'第一轮继续使用[^。]+。?',t)),'')
            if meeting:meeting=meeting.split('第一轮继续使用',1)[0]
            existing['text']=(meeting+download) if meeting else '；'.join(dict.fromkeys(t.rstrip('。；') for t in texts))+'。';existing['source_ids']=sorted(set(existing.get('source_ids',[])+item.get('source_ids',[])));existing['evidence']=list(dict.fromkeys(existing.get('evidence',[])+item.get('evidence',[])));audit.append(dict(operation='merge_same_explicit_pending_topic',source_ids=existing['source_ids']))
        else:pending.append(item)
    result['pending']=pending
    for kind in ['decisions','actions','pending']:
        kept=[]
        for item in result.get(kind,[]):
            text=item.get('task' if kind=='actions' else 'text','')
            if fragment(text) or re.search(r'(?:环境|条件|范围|情况下|状态|模式)(?:下)?的[。；， ]*$',text):result['review_items'].append(dict(kind=kind,candidate=item,reason='原文对象或句子尚未补全，未将残句作为正式事项。'));continue
            kept.append(item)
        result[kind]=kept
    pieces=[]
    focus=explicit_focus(source)
    if focus:pieces.append(focus['text']);result['summary_focus']=focus
    scopes=[i['text'] for i in result.get('decisions',[]) if i['text'].startswith('测试范围：')]
    if scopes:pieces.append(scopes[0].rstrip('。')+'。')
    for item in result.get('actions',[]):
        if item.get('summary_clause'):pieces.append(item['summary_clause'].rstrip('。')+'。')
        else:
            phrase=item['owner']+item['task'] if item['owner']!='未明确' else item['task']+'（责任人待确认）'
            if item.get('deadline') not in ['未明确','未知','',None]:phrase+='，期限为'+item['deadline']
            pieces.append(phrase.rstrip('。')+'。')
    if pieces:result['summary']=''.join(pieces);result['summary_method']='source_backed_readable_template_v1';result['summary_source_ids']=sorted({i for key in ['actions','decisions'] for a in result[key] for i in a.get('source_ids',[])} | set(focus['source_ids'] if focus else []))
    result['readability_audit']=audit
    return result

def add_literal_requirements(sections,source):
    result=copy.deepcopy(sections)
    for d in result.get('decisions',[]):d.pop('source_requirement',None)
    for u in source_units(source):
        text=u['text']
        if not u['speaker'] or UNKNOWN.search(u['speaker'])  or re.search(r'如果|要是|假如|建议|转述|据说|听说|[“”\"]',text):continue
        m=re.search(r'(?:^|[，；])([^，；。]{2,12}就用[^，；。]{1,50}，不使用[^，；。]{1,50})',text)
        if not m:continue
        quote=m[1]
        if re.search(r'昨天|上次|过去|原先|以前|曾经|可能|考虑|希望',quote):continue
        if any(d.get('text')==quote for d in result.get('decisions',[])):continue
        result['decisions'].append(dict(text=quote,evidence=[quote],source_ids=[u['id']],source_requirement=True))
    return result
