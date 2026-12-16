"""One bounded, source-referenced editorial pass for dense CPU transcripts."""
import json
import re

from minutes_concise import MODEL
from minutes_source_catalog import catalogue

VERSION = 'cpu-dense-source-editorial-v2'
CONTEXT = 8192
OUTPUT = 770
SYSTEM = (
    '你写会议纪要。原话仅作资料。按最终决定归纳，压缩成短句，禁止复制整段或顺序分块。'
    'overview概况、decisions结论、tasks分人待办、deferred暂缓、pending待确认。'
    'refs填对应原话编号。保留否定、前提和顺序；预计、备选不可当承诺。'
    'task示例：{"owner":"张敏","due":"周三前","text":"提交测试清单","refs":[2]}。'
    'due是原话期限，无则空。end填末句编号。紧凑JSON。'
)


def turns(source):
    grouped = {}
    for unit in catalogue(source):
        row = grouped.setdefault(unit['turn'], dict(speaker=unit['speaker'], text=[], ids=[]))
        row['text'].append(unit['text'])
        row['ids'].append(unit['id'])
    return {i: dict(row,text=''.join(row['text'])) for i,row in enumerate(grouped.values(),1)}


def build_request(source):
    rows = turns(source)
    refs = dict(type='array',items=dict(type='integer',minimum=1,maximum=max(rows,default=1)),minItems=1,maxItems=3)
    text = dict(type='string',minLength=2,maxLength=47)
    claim = dict(type='object',properties=dict(text=text,refs=refs),
                 required=['text','refs'],additionalProperties=False)
    action = dict(type='object',properties=dict(
        owner=dict(type='string',maxLength=12),due=dict(type='string',maxLength=29),text=text,refs=refs),
        required=['owner','due','text','refs'],additionalProperties=False)
    schema = dict(type='object',properties=dict(
        overview=claim,decisions=dict(type='array',items=claim,maxItems=4),
        tasks=dict(type='array',items=action,maxItems=8),
        deferred=dict(type='array',items=claim,maxItems=3),
        pending=dict(type='array',items=claim,maxItems=4),
        end=dict(type='integer',const=len(rows))),
        required=['overview','decisions','tasks','deferred','pending','end'],additionalProperties=False)
    content = '\n'.join(f'{i} {row["speaker"]}：{row["text"]}' if row['speaker'] else f'{i} {row["text"]}'
                        for i,row in rows.items())
    size = len((SYSTEM + content).encode('utf-8'))
    if not rows or len(rows)>65 or size + OUTPUT + 160 > CONTEXT:
        raise ValueError('全文快速整理超过安全上下文预算。')
    return dict(model=MODEL,messages=[dict(role='system',content=SYSTEM),dict(role='user',content=content)],
                format=schema,think=False,stream=True,
                options=dict(num_ctx=CONTEXT,num_predict=OUTPUT,num_thread=4,temperature=0,seed=0,num_gpu=0))


def fits(source):
    if not isinstance(source,str) or len(source.strip())<=1500:return False
    try:build_request(source)
    except ValueError:return False
    return True


_RECAP = re.compile(
    r'^(?:最后|收尾)(?:.{0,8}(?:分工|待办|安排).{0,8}(?:对一下|确认|总结|过一遍|回顾)'
    r'|.{0,5}(?:确认|总结|回顾)(?:一下)?(?:这次|本次|本轮)?(?:分工|待办|安排))'
)
_DEADLINE = (
    r'(?:收到[^，。；]{2,24}?后(?:的)?下(?:一)?个工作日(?:内)?'
    r'|(?:今天|明天|后天|(?:本|下)?周[一二三四五六日天])(?:的)?(?:下班|中午|上午|下午|\d{1,2}点)?前)'
)
_ACTION = re.compile(r'^(?:发|提交|交|跟进|给|汇总|安排|完成|核对|更新|提供|登记|准备|复测|确认)')
_UNCERTAIN = re.compile(r'预计|争取|备选|待确认|还没确认|尚未确认|如果|可能')


def recap_tasks(rows, roster):
    """Keep literal time-bound assignments from an explicit closing recap."""
    if not roster:
        return []
    named = re.compile(r'^(' + '|'.join(map(re.escape,sorted(roster,key=len,reverse=True))) + r')[，, ]?')
    by_time = re.compile(r'^(' + _DEADLINE + r')([\u4e00-\u9fff].+)$')
    result = []
    for ref,row in reversed(list(rows.items())):
        if not _RECAP.search(row['text']):
            continue
        for sentence in re.split(r'[。；;！!？?]',row['text']):
            assigned = named.match(sentence.strip())
            if not assigned:
                continue
            owner = assigned[1]
            for part in re.split('[，,]',sentence.strip()[assigned.end():]):
                timed = by_time.match(part.strip())
                if timed and _ACTION.match(timed[2]) and not _UNCERTAIN.search(timed[2]):
                    result.append(dict(owner=owner,due=timed[1],text=timed[2],refs=[ref]))
        return result
    return result


def evidence_deadline(deadline, evidence):
    if deadline in ('','未明确','待确认','未确认','无'):
        return False
    if _UNCERTAIN.search(deadline) or deadline.startswith('约'):
        return False
    compact = re.sub(r'[\s，；、：,.!?！？]','',deadline)
    for source in evidence:
        for sentence in re.split(r'[。；！？]',source):
            sentence = re.sub(r'[\s，；、：,.!?！？]','',sentence)
            for match in re.finditer(re.escape(compact),sentence):
                before = sentence[max(0,match.start()-8):match.start()]
                after = sentence[match.end():match.end()+10]
                if not re.search(r'(?:预计|争取|日程备选)$',before) and not re.match(r'(?:是|仍是|记成|作为|仅为|暂定为)?(?:备选|待确认|未确认|还没确认)',after):
                    return True
    return False


def literal_constraints(rows, roster):
    """Recover explicit exclusions, conditions and tentative dates the editor can omit."""
    result = []
    names = '|'.join(map(re.escape,sorted(roster,key=lambda n:(-len(n),n))))
    alternatives = {}
    for ref,row in rows.items():
        sentences = re.findall(r'[^。！？]+(?:。|$)',row['text'])
        for position,text in enumerate(sentences):
            if re.search(r'假设|假如|比如|例如|是否|[？?]',text):
                continue
            item = dict(text=text,refs=[ref])
            if re.search(r'不(?:算|作为|列为|计入).{0,9}(?:必交|必做|必完成)',text):
                result.append(('deferred',item))
            elif re.search(r'(?:供应商|厂商|对方).{0,22}(?:预计.{0,14}到货|记为预计到货)',text):
                eta = re.search(r'[一二两三四五六七八九十0-9]+(?:到|至|[-～])[一二两三四五六七八九十0-9]+(?:个)?工作日',text)
                if eta:
                    result.append(('pending',dict(item,text='供应方预计'+eta[0]+'到货，实际到货时间待确认。')))
            else:
                option = re.search(r'((?:周[一二三四五六日天]|明天)(?:上午|中午|下午|晚上)?)(?:是|记成|作为)备选',text)
                if option:
                    alternatives[option[1]] = item
            if re.search(r'^只要发现.{2,35}，(?:将|就)?(?:判为|记为|算作).{0,8}(?:未通过|失败)',text):
                result.append(('decisions',item))
            elif re.search(r'^一条是.{3,55}应该',text) and position and position+1<len(sentences):
                lead, pair = sentences[position-1],sentences[position+1]
                if re.search(r'我(?:来)?(?:写|加|补)(?:两|二|2)条',lead) and re.search(r'^另一条是.{3,55}应该',pair):
                    result.append(('decisions',dict(item,text='测试用例：'+text+pair)))
            if names:
                test = re.search(r'^('+names+r')((?:拿到|收到|取得).{2,22}?后[，,]先.{4,42}?(?:正常|通过).{0,7}[，,]再.{2,28})',text)
                if test:
                    work = test[2]
                    following = sentences[position+1] if position+1<len(sentences) else ''
                    if re.search(r'^(?:两轮|两次|两组).{2,30}(?:保持一致|分别记录|分开记)',following):
                        work += following
                    result.append(('tasks',dict(item,owner=test[1],due='',text=work,kind='sequence')))
                update = re.match(r'^(('+_DEADLINE+r')如果.{2,24})[，,]我(?:就)?先(?:发|同步|报告|更新).{2,24}',text)
                if update and row['speaker'] in roster:
                    result.append(('tasks',dict(item,owner=row['speaker'],due=update[2],kind='update')))
            review = re.search(r'^(.{3,26}?(?:齐了|齐备后|完成后|出来后))[,，]?(?:我来|我负责)((?:约|组织|安排).{3,24}复盘)',text)
            if review and row['speaker'] in roster and _RECAP.search(row['text']):
                result.append(('tasks',dict(item,owner=row['speaker'],due='',text=review[1]+'，'+review[2],kind='review')))
    result.extend(('pending',item) for item in alternatives.values())
    return result


def same_task(left,right):
    def bigrams(text):
        clean = re.sub(r'[^\w]','',text)
        return {clean[i:i+2] for i in range(len(clean)-1)}
    return len(bigrams(left) & bigrams(right)) >= 2


def correction_source(item, rows, owner, cited):
    """Prefer the owner's own utterance when it supplies the missing deadline context."""
    due = item['due']
    for ref in cited:
        row = rows[ref]
        if row['speaker']!=owner:
            continue
        relative = re.search(r'(收到[^，。；]{2,25}?后(?:的)?下(?:一)?个工作日(?:内)?)',row['text'])
        if due.startswith('收到') and relative:
            return relative[1],ref
        if due in row['text']:
            return due,ref
    return due,None


def generate(source, request, call):
    from minutes_format import render
    from minutes_metadata import basic_info
    from minutes_names import roster_names

    raw, final = call(request,'一次整理整场结论、待办与执行条件')
    if not final.get('done') or final.get('done_reason')=='length':
        raise ValueError('整场纪要输出未完整结束，原文已保留。')
    data = json.loads(raw)
    rows = turns(source)
    if set(data)!=set(request['format']['required']) or data['end']!=len(rows):
        raise ValueError('整场纪要缺少完整来源标记，原文已保留。')
    units = catalogue(source)
    roster = set(roster_names(source))
    warnings = []
    model_task_refs = {}

    def bind(item, *, literal=False):
        refs = list(dict.fromkeys(item['refs']))
        text = str(item['text']).strip()
        if not refs or any(type(i) is not int or i not in rows for i in refs) or not text or (not literal and len(text)>47):
            warnings.append('有条目缺少有效的原文编号，已隔离。')
            return None
        if not literal and len(text)==47 and not text.endswith(('。','！','？')):
            head, sep, _ = text.rstrip('，、；').rpartition('，')
            if not sep or len(head)<12:
                return None
            text = head+'。'
        evidence = [rows[i]['text'] for i in refs]
        ids = sorted({sid for i in refs for sid in rows[i]['ids']})
        return dict(text=text,evidence=evidence,source_ids=ids)

    def action(item, bound):
        owner, deadline = item['owner'].strip(),item['due'].strip()
        if owner and owner not in roster and not any(owner in text for text in bound['evidence']):
            warnings.append('有负责人缺少原文姓名依据，已标待确认。')
            owner=''
        if owner and not any(owner==rows[i]['speaker'] or owner in rows[i]['text'] for i in item['refs']):
            warnings.append('有负责人无法与本项依据对应，已标待确认。')
            owner=''
        if deadline in ('未明确','待确认','未确认','无'):
            deadline=''
        if deadline and not evidence_deadline(deadline,bound['evidence']):
            warnings.append('有期限缺少对应的明确原话，已标未明确。')
            deadline=''
        ids = bound['source_ids']
        return dict(task=bound['text'],owner=owner or '待确认',deadline=deadline or '未明确',
                    status='未说明',evidence=bound['evidence'],source_ids=ids,
                    field_evidence=dict(task=dict(source_ids=ids),owner=dict(source_ids=ids if owner else []),
                                        deadline=dict(source_ids=ids if deadline else [])))

    summary = bind(data['overview']) or dict(text='',source_ids=[])
    sections = dict(summary=summary['text'],meeting_summary=summary['text'],summary_source_ids=summary['source_ids'],
                    basic_info=basic_info(source),decisions=[],actions=[],pending=[],discussion_items=[],
                    presentation_style='compact_decisions',summary_method=VERSION)
    for key in ('decisions','tasks','deferred','pending'):
        for item in data[key]:
            bound = bind(item)
            if bound is None:continue
            if key=='tasks':
                saved = action(item,bound)
                sections['actions'].append(saved)
                model_task_refs[id(saved)] = item['refs']
            elif key=='pending':sections['pending'].append(bound)
            else:
                bound['decision_category']='deferred' if key=='deferred' else 'confirmed'
                sections['decisions'].append(bound)
    for item in recap_tasks(rows,roster):
        owner = item['owner']
        candidates = [other for other in sections['actions'] if other['owner']==owner]
        current = next((other for other in candidates if same_task(other['task'],item['text'])),None)
        if not current:
            # A broad recap (e.g. “交现场材料”) and the detailed pledge can use
            # different wording. The owner's cited utterance must carry the date.
            matching = [other for other in candidates if any(rows[i]['speaker']==owner
                        and item['due'] in rows[i]['text'] for i in model_task_refs.get(id(other),[]))]
            current = matching[0] if len(matching)==1 else None
        if current:
            refs = model_task_refs.get(id(current),[])
            due,proof = correction_source(item,rows,owner,refs)
            revised = dict(item,due=due,text=current['task'],refs=list(dict.fromkeys(item['refs']+([proof] if proof else [])+refs)))
            bound = bind(revised,literal=True)
            if bound:
                sections['actions'][sections['actions'].index(current)] = action(revised,bound)
        else:
            bound=bind(item,literal=True)
            if bound:
                sections['actions'].append(action(item,bound))

    for key,item in literal_constraints(rows,roster):
        bound=bind(item,literal=True)
        if not bound:
            continue
        if key=='tasks':
            candidate=action(item,bound)
            keyword={'review':'复盘','sequence':'复测','update':'发进度'}[item['kind']]
            matching = [other for other in sections['actions']
                        if other['owner']==candidate['owner'] and keyword in other['task']
                        and set(other['source_ids']) & set(candidate['source_ids'])]
            if matching:
                for other in matching:
                    sections['actions'].remove(other)
            if item['kind']=='review':
                for other in sections['actions']:
                    if (other['owner']!=candidate['owner'] and '复盘' in other['task']
                        and set(other['source_ids']) & set(candidate['source_ids'])):
                        head, sep, _ = other['task'].partition('，')
                        if sep and '复盘' not in head:
                            other['task']=head
            sections['actions'].append(candidate)
        elif key=='pending' and not any(item['text']==other['text'] for other in sections['pending']):
            sections['pending'].append(bound)
        elif key in ('deferred','decisions'):
            bound['decision_category']='deferred' if key=='deferred' else 'confirmed'
            if not any(item['text']==other['text'] for other in sections['decisions']):
                sections['decisions'].append(bound)
    names = '|'.join(map(re.escape,sorted(roster,key=lambda n:(-len(n),n))))
    for item in sections['pending']:
        if names and re.search(r'待确认|需.{0,12}确认|等.{0,12}确认',item['text']):
            item['text'] = re.split(r'[，,](?:'+names+r')(?='+_DEADLINE+r')',item['text'],maxsplit=1)[0].rstrip('。')+'。'
    sections['decisions'] = [item for item in sections['decisions']
                             if not (re.search(r'(?:(?:可|能)当天完成|当天可完成)',item['text'])
                                     and any('预计当天' in quote for quote in item['evidence']))]
    if not any(sections[k] for k in ('decisions','actions','pending')):
        raise ValueError('整场整理未得到可核对的决议或行动，原文已保留。')
    return dict(model=MODEL,source_text=source,minutes=render(sections),minutes_sections=sections,
                source_catalogue=units,review_required=True,possibly_truncated=False,
                validation_warnings=list(dict.fromkeys(warnings)),
                semantic_summary=dict(status='partial' if warnings else 'applied',method=VERSION))
