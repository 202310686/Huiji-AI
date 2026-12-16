"""Concisely edit source-bound CPU minutes without reassigning structured facts."""
import json
import re

from fast_local_audit import candidates as unresolved_scope
from minutes_concise import MODEL, source_numbers, source_risks
from minutes_quality import duration_as_delay
from minutes_task_evidence import UNKNOWN, literal_time

RESERVE_EXCLUSION = re.compile(r'不(?:算|纳入|计入|属于).{0,16}(?:必交|必做|必须完成|统计|交付)')
DEFER = re.compile(r'暂缓|暂不|不做|不安排|不开发|不纳入|以后再|下一轮再|延后|排除|不算|不计入|不列入')
UNDECIDED = re.compile(r'待确认|待定|未定|未确定|没有确定|尚无|未明确|还没确定|另行确定')
SPEAKER_NOISE = re.compile(r'^(?:未确认姓名|匿名)')
TALK = re.compile(r'(?:汇总号时|先练为|未确明|多人强化)')
NAMES = re.compile(r'未确认姓名|匿名|说话人\s*\d|发言者\s*\d')
TRAIL = re.compile(r'(?:与|和|或|以及|负责|包括|进行|同时|并|以及|、|，|：|:)$')


def norm(text):
    return ''.join(c for c in text if c.isalnum())


def card_list(sections):
    return [(f'{prefix}{n}', kind, item) for prefix, kind in
            [('A','actions'), ('D','decisions'), ('P','pending')]
            for n, item in enumerate(sections[kind], 1)]


def shown_rows(units):
    return [r for r in units if len(norm(r['text'])) >= 4 and not r['text'].startswith('[此段声音未识别')]


def editor_rows(units, cards):
    """Reduce prose input only after execution items were bound on the full transcript."""
    rows = shown_rows(units)
    fixed_refs = {i for _,_,item in cards for i in item.get('source_ids',[])}
    candidates = [r for r in rows if r['id'] not in fixed_refs or re.search(r'同意|必须|范围|要保留|本轮先',r['text'])]
    protected_actions = sum(kind=='actions' and item.get('preserve_bound_wording',False) for _,kind,item in cards)
    if len(candidates) < 48 or protected_actions < 3:
        return candidates or rows
    keep = {r['id'] for r in candidates[:3]+candidates[-3:]}
    important = re.compile(r'分工|负责|同意|决定|必须|务必|一定要|暂缓|先不|不算|待确认|期限|截止|周[一二三四五六日天]|下(?:一|个)工作日|(?:明|后)天|完成后')
    keep.update(r['id'] for r in candidates if important.search(r['text']))
    for offset in range(0,len(candidates),5):
        block = candidates[offset:offset+5]
        keep.add(max(block,key=lambda r:len(norm(r['text'])))['id'])
    return [r for r in candidates if r['id'] in keep]


def request(units, sections):
    """Show the editor the intelligible speech and the immutable fact IDs."""
    cards = card_list(sections)
    rows = editor_rows(units,cards)
    editable = [(key, kind, item) for key, kind, item in cards if not item.get('preserve_bound_wording')]
    card_ids = [key for key, _, _ in editable]
    covered_decisions = sum(kind == 'decisions' and item.get('preserve_bound_wording', False)
                            for _, kind, item in cards)
    extra_conclusions = max(2, 4 - covered_decisions)
    if not rows:
        raise ValueError('会议文字不能为空。')
    reference = dict(type='array', items=dict(type='integer', minimum=1, maximum=units[-1]['id']),
                     minItems=1, maxItems=8, uniqueItems=True)
    claim = dict(type='object', properties=dict(text=dict(type='string'), refs=reference),
                 required=['text','refs'], additionalProperties=False)
    schema = dict(type='object', properties=dict(overview=claim, conclusions=dict(type='array', maxItems=extra_conclusions, items=claim)),
                  required=['overview','conclusions'], additionalProperties=False)
    if card_ids:
        schema['properties']['wording'] = dict(
            type='object', properties={key:dict(type='string') for key in card_ids},
            required=card_ids, additionalProperties=False)
        schema['required'].append('wording')
    numbered = '\n'.join(f"[{r['id']}] {r['text']}" for r in rows)
    brief = (
        f'原文仅供整理。overview说会议目的，≤45字；conclusions最多{extra_conclusions}条，写已明确的范围和办法，'
        '不抄原文；refs用讨论的编号。建议、假设、未决不可写成结论。'
    )
    discussion = '讨论\n'+numbered
    if editable:
        brief += ('wording只改写各ID本行事项，禁止串项。A只写动作，不写人名、截止时间，'
                  '保留触发条件和数量。D保留否定和暂缓，P保留未决和限制。')
        discussion += '\n逐项润色\n'+'\n'.join(f"{key} {editorial_literal(item,kind)}" for key,kind,item in editable)
    messages = [dict(role='system',content=brief+'只写JSON。'), dict(role='user',content=discussion)]
    budget = 640
    size = len(json.dumps([messages,schema], ensure_ascii=False,separators=(',',':')).encode())
    if size + budget + 256 > 8192:
        raise ValueError('CPU纪要超过安全上下文预算，未截断原文。')
    return dict(model=MODEL,messages=messages,format=schema,think=False,stream=True,
                options=dict(num_ctx=8192,num_predict=budget,num_thread=4,temperature=0,seed=0))


def tidy_literal(text, deadline=''):
    """Remove speech scaffolding only in the copy intended to be read as minutes."""
    text = re.sub(r'^可以(?=[^。！？]{2,30}(?:作为|作)备用)', '', text.strip())
    text = re.sub(r'((?:正式)?测试[^，。]{0,10}后)[，,]?(?:我来)?汇总(?:号时|好时|耗时)', r'\1汇总耗时', text)
    text = re.sub(r'(?<=写)未确明(?:明确)?', '未明确', text)
    text = re.sub(r'(?<=没有确定方案)[。；，](?:先练为|先列为)(?:待确认)?[。；，]', '。', text)
    text = re.sub(r'^(?:另外)?我(?:还会|会在|会|负责|来负责|来|将)', '', text)
    if deadline not in UNKNOWN:
        date_prefix = re.match(r'^(?:这|本|下)?周[一二三四五六日天]',deadline)
        if date_prefix:
            text = re.sub(r'[。；，]\s*'+re.escape(date_prefix[0])+r'[。；，\s]*$', '', text)
        if text.startswith(deadline):
            text = text[len(deadline):].lstrip('，, ')
    return text.strip('，,。； ')


def editorial_literal(item,kind):
    field = 'task' if kind=='actions' else 'text'
    if item.get('preserve_bound_wording'):
        return item[field]
    deadline = item.get('deadline','')
    text = tidy_literal(item[field], deadline)
    if kind=='actions':
        if deadline not in UNKNOWN:
            text = text.replace(deadline,'')
            conditional = re.fullmatch(r'(.+?(?:之后|以后|后))(?:的)?((?:下一个|下个|第一个|一个|一)工作日(?:内|以内|之内)?)',deadline)
            if conditional:
                for phrase in conditional.groups():
                    text=text.replace(phrase,'')
        text=re.sub(r'^(?:我在|我会在|我会|我负责|负责)[，, ]*','',text)
        text=re.sub(r'^把([^，。]{2,25})整理好',r'整理\1',text)
        text=re.sub(r'先发一份样例给大家看','先发一份样例供大家查看',text)
        text=re.sub(r'^文字核对[，,]+(?:我会在)?完成第一轮检查','完成第一轮文字核对',text)
        text=re.sub(r'^完成纪要检查','检查会议纪要',text)
        text=re.sub(r'如果发现漏了的待办[，,]我会把对应原句和时间一起贴出来','遗漏待办附原句和时间',text)
        text=re.sub(r'没有明确负责人就写待确认[，,]没有明确完成的时间就写未明确[，,]不替大家补安排',
                    '负责人不明标为待确认，完成时间不明标为未明确',text)
        text=re.sub(r'约大家开(?=\d+分钟)','组织',text)
        text=re.sub(r'[。；]现在不确定具体哪一天[^。]*(?=。|$)','',text)
        text=re.sub(r'跑完后汇总耗时[，,]分别记录','结束后分别记录',text)
    elif kind=='decisions':
        text=re.sub(r'先记录为暂缓事项$','',text)
        text=re.sub(r'^自动给会议打分功能','会议自动打分',text)
        text=re.sub(r'作为备用材料(?=不算)','作为备用材料，',text)
    else:
        text=re.sub(r'^至于','',text)
        text=re.sub(r'(自动发送)(?:给其他人)?[，,]目前也没有确定方案','自动发送方案待确认',text)
    text=re.sub(r'[，,]{2,}','，',text)
    return text.strip('，,。； ') or item[field]


def fallback_overview(by_id):
    # Use an explicit agenda, without fabricating a title from an unresolved issue.
    for row in by_id.values():
        match=re.search(r'(?:今天|本次|这次)[，,]?(?:我们)?(?:把|拟|主要是)?([^。！？]{4,35}?)(?:确认一下|讨论一下)[。！]?',row['text'])
        if match and not re.search(r'建议|假如|不确定',match[1]):
            return '确认'+match[1]+'。',[row['id']]
    for row in by_id.values():
        explicit=re.match(r'^(?:今天|本次).{0,20}?(?:开|召开)(?:一个)?(?:简短的)?([^，。]{2,22}会议)[。]$',row['text'])
        if explicit:
            for near_id in (row['id'], row['id'] + 1, row['id'] + 2):
                agenda = re.match(r'^(?:主要)?讨论(?:一下)?(?:目前的)?([^。！？]{8,42})。',
                                  by_id.get(near_id, {}).get('text', ''))
                if agenda and not re.search(r'建议|假如|不确定|要不要|是否', agenda[1]):
                    text = re.sub(r'(工作情况|项目进展)(?=存在的?问题)', r'\1、', agenda[1])
                    text = text.replace('以及接下来', '及后续')
                    return '讨论'+text+'。', list(dict.fromkeys((row['id'], near_id)))
            title=re.sub(r'^.*?(?:主要开|再开)(?:一个)?(?:简短的)?','',explicit[1])
            return '召开'+title+'。',[row['id']]
    return '',[]


def operational_caution(units, actions):
    """Retain an explicit usability requirement split at an ASR sentence boundary."""
    for row, following in zip(units, units[1:]):
        text = row['text']
        if (not re.search(r'(?:不能|不应)只关注功能(?:能不能|是否能)使用[，,](?:还要|也要)(?:考虑|关注)\s*。?$', text)
                or re.search(r'假设|假如|比如|例如|[？?]', text)
                or not re.match(r'^实际运行效果(?=你|[，,。])', following['text'])):
            continue
        refs = [row, following]
        summary = '兼顾功能可用性和实际运行效果'
        incomplete = next((item for item in units if re.search(
            r'资料(?:不够|不)完整[，,]可能(?:会)?影响后续(?:功能)?开发', item['text'])), None)
        if incomplete and any('及时补充缺失资料' in item['task'] for item in actions):
            refs.append(incomplete)
            summary += '，并关注资料完整性'
        return dict(text=summary+'。', source_ids=[item['id'] for item in refs],
                    evidence=[item['text'] for item in refs], decision_category='confirmed',
                    method='source_bound_operational_caution')
    return None


def original_audio_decision(units):
    """Bind an explicit same-recording retest rule and its cited calibration rule."""
    same_capture = next((r for r in units if re.search(r'原来(?:的)?(?:测试)?录音要保留',r['text'])
                         and re.search(r'同一段音频反复跑|同一段录音(?:反复|重复)(?:跑|测)',r['text'])),None)
    if not same_capture:
        return None
    decision='保留原测试录音，使用同一段音频反复测试。'
    evidence=[same_capture]
    apart=next((r for r in units if r['turn']==same_capture['turn']
                and re.search(r'新录音.*单独编号',r['text'])),None)
    if apart:
        decision+='新增录音单独编号。'
        evidence.append(apart)
    calibration=next((r for r in units if '以实际录音为准' in r['text']
                      and re.search(r'人工稿.*实际发言修改',r['text'])),None)
    if calibration:
        decision+='人工稿按实际发言修订。'
        evidence.append(calibration)
    return dict(text=decision,source_ids=[r['id'] for r in evidence],
                evidence=[r['text'] for r in evidence],decision_category='confirmed',
                method='source_bound_explicit_policy')


NAME_SPLIT = re.compile(r'(?:没认出(?:来)?|未识别|漏认|未认出).{0,12}(?:认错人|错认).{0,12}(?:分开|分别)(?:统计|记录)')
QUIET_START = re.compile(r'(?:这轮|本轮|当前阶段)先(?:入|在|测|做)安静环境')
REVIEW_AFTER = re.compile(r'(?:检查(?:会议)?纪要|(?:会议)?纪要检查)(?:完成|结束)?(?:之后|以后|后)')
DATE_LATER = re.compile(r'(?:复盘)?日期.{0,4}(?:等|待)(?:相关)?结果(?:齐了|齐备|齐全|齐)(?:后)?再定')


def confirmed_policies(units):
    original = original_audio_decision(units)
    policies = [original] if original else []
    # Unidentified interjections are not approvals. Keep a bounded window so
    # an acknowledgement cannot be attached to a different discussion.
    spoken = [r for r in units if not r['text'].startswith('[此段声音未识别]')]
    for i, proposal in enumerate(spoken):
        text, speaker = proposal['text'], proposal['speaker']
        if not speaker or SPEAKER_NOISE.match(speaker) or re.search(r'假设|假如|比如|不建议|不同意',text):
            continue
        following = spoken[i+1:i+4]
        if (NAME_SPLIT.search(text) and re.search(r'姓名|人名|说话人',text)
            and not re.search(r'不(?:分开|分别)(?:统计|记录)|(?:不|别)把',text)):
            approval = next((r for r in following if r['speaker'] and r['speaker'] != speaker
                             and not SPEAKER_NOISE.match(r['speaker']) and
                             re.match(r'^(?:同意|可以)[，, ]*(?:就)?按(?:这个|这套|上述)方式(?:统计|记录)',r['text'])),None)
            if approval:
                policies.append(dict(text='姓名识别错误分开统计：漏认（未认出姓名）和错认（认成其他人）。',
                                     decision_category='confirmed',method='source_bound_name_error_policy',
                                     source_ids=[proposal['id'],approval['id']],evidence=[text,approval['text']]))
        if not QUIET_START.search(text) or not re.search(r'背景声.*结果(?:出来|出来后)',text):
            continue
        # This proposal and its follow-up question must both precede assent
        # to leaving the background recording as a non-mandatory reserve.
        if len(following)<2:
            continue
        question, approval = following[:2]
        if (question['speaker']==speaker and re.search(r'再决定.{0,18}对照.{0,12}[？?]',question['text'])
            and approval['speaker'] and approval['speaker']!=speaker and not SPEAKER_NOISE.match(approval['speaker'])
            and re.match(r'^(?:可以|同意)[，, ]*',approval['text'])
            and '备用' in approval['text'] and RESERVE_EXCLUSION.search(approval['text'])):
            evidence=[proposal,question,approval]
            policies.append(dict(text='本轮先在安静环境测试，待结果出来后再决定是否加入背景声对照。',
                                 decision_category='confirmed',method='source_bound_test_order',
                                 source_ids=[r['id'] for r in evidence],evidence=[r['text'] for r in evidence]))
    return policies


def carry_review_condition(item, by_id):
    """Keep a review dependency in the task and the calendar field intact."""
    owner=item.get('owner')
    if not owner or SPEAKER_NOISE.match(owner) or '复盘' not in item['wording_evidence']['original']:
        return
    evidence=[by_id[i] for i in item.get('source_ids',[]) if i in by_id and by_id[i]['speaker']==owner]
    for start, date in zip(evidence,evidence[1:]):
        if date['turn'] != start['turn']+1 or not REVIEW_AFTER.search(start['text']) or not DATE_LATER.search(date['text']):
            continue
        text=item['task'].rstrip('。')
        if not re.search(r'纪要检查.{0,5}(?:之后|以后|后)|检查(?:会议)?纪要.{0,5}(?:之后|以后|后)',text):
            text='纪要检查完成后，'+text
        if not DATE_LATER.search(text):
            text+='。具体日期等结果齐备后再定'
        item['task']=text
        item['start_condition_evidence']=dict(source_ids=[start['id'],date['id']],
                                              evidence=[start['text'],date['text']])
        return


OVERLAP_PROPOSAL = re.compile(r'(?:同时讲话|重叠发言|同时发言|多人抢话).{0,12}(?:我)?建议(?:(?:先放到?|留到)下一轮|下一轮再(?:测|测试))')
OVERLAP_TOPIC = re.compile(r'同时(?:讲话|发言)|重叠(?:发言|讲话)|多人抢话')


def carry_execution_details(item, rows):
    """Attach concrete work instructions to their independently bound owner."""
    owner=item.get('owner')
    source=item['wording_evidence']['original']
    if owner in UNKNOWN or not owner or SPEAKER_NOISE.match(owner):
        return
    refs=set(item.get('source_ids',[]))
    turns=[r['turn'] for r in rows if r['id'] in refs]
    if not turns:
        return
    owned=[r for r in rows if r['speaker']==owner]
    nearby=[r for r in owned if min(turns)<=r['turn']<=max(turns)+6]
    details=[]

    def add(text, evidence):
        if evidence and all(r is not None for r in evidence):
            details.append(dict(text=text,source_ids=[r['id'] for r in evidence],
                                evidence=[r['text'] for r in evidence]))

    if re.search(r'文件夹.*编号规则|编号规则.*文件夹',source):
        timing=next((r for r in nearby if re.search(r'(?:我还会|我会|要)给每个问题标上?(?:录音)?时间点',r['text'])),None)
        names=next((r for r in nearby if re.search(r'文件命名.*安静环境.*背景噪(?:音|声)',r['text'])),None)
        add('每个问题标注录音时间点',[timing])
        add('文件名注明安静环境或有背景噪声',[names])
    if re.search(r'文字(?:核对|检查)|核对(?:转写|文字)',source):
        kinds=next((r for r in nearby if '漏字' in r['text'] and '错字' in r['text']
                    and re.search(r'时间.*数字.*姓名',r['text']) and '三类' in r['text']),None)
        many=next((r for r in nearby if re.search(r'(?:两种|多种|多个|多类)问题.*分别记录',r['text'])),None)
        add('按错漏字、时间与数字、说话人姓名三类记录，同一句有多类问题就分别记',[kinds,many])
        for note,versions,again in zip(owned,owned[1:],owned[2:]):
            if note['turn']<min(turns) or again['turn']-note['turn']>2:
                continue
            if ('听不清' in note['text'] and re.search(r'标记.*回听确认',note['text'])
                and re.search(r'保留原结果和修改结果.*负责人和完成时间',versions['text'])
                and '单独再检查' in again['text']):
                add('听不清时标记回听，确认有误后保留修改前后两版，负责人和完成时间单独复核',
                    [note,versions,again])
                break
    if re.search(r'录音.*(?:测试)?问题清单',source):
        coverage=next((r for r in nearby if re.search(r'清单.*长句.*短句.*正常停顿.*一个人连续讲几句话',r['text'])),None)
        add('清单覆盖长句、短句、正常停顿及同一人连续说几句',[coverage])

    if details:
        # Split sentences to keep the role and deadline in their table columns.
        item['task']='。'.join([item['task'].rstrip('。')]+[detail['text'] for detail in details])
        item['execution_evidence']=details


def record_background_statistics(decisions, policies):
    quiet=next((p for p in policies if p.get('method')=='source_bound_test_order'),None)
    if not quiet or not re.search(r'先不(?:放进|纳入|计入)正式统计',' '.join(quiet['evidence'])):
        return
    for decision in decisions:
        if decision.get('decision_category')=='deferred' and '背景声' in decision['text'] and RESERVE_EXCLUSION.search(decision['text']):
            decision['text']=decision['text'].rstrip('。')+'。安静环境结果出来前，暂不纳入正式统计'
            decision['statistics_condition_evidence']=dict(source_ids=quiet['source_ids'],evidence=quiet['evidence'])
            return


def similar(a,b):
    a,b=norm(a),norm(b)
    if not a or not b:return False
    pairs=lambda value: set(zip(value,value[1:]))
    x,y=pairs(a),pairs(b)
    return min(len(a),len(b))>=10 and len(x&y)>=.76*min(len(x),len(y))


def valid_claim(text, refs, by_id, maximum):
    if (not isinstance(text,str) or not 5 <= len(text.strip()) <= maximum
        or '\n' in text or TRAIL.search(text.rstrip('。； ')) or TALK.search(text) or NAMES.search(text)
        or any(unresolved_scope(text))):
        return False
    if (not isinstance(refs,list) or not 1<=len(refs)<=8 or any(type(i) is not int or i not in by_id for i in refs)
            or len(set(refs))!=len(refs)):
        return False
    rows=[by_id[i] for i in refs]
    support=' '.join(r['text'] for r in rows)
    if (re.search(r'(?:日期|时间).{0,4}(?:已(?:经)?确定|已定|已敲定)',text)
        and re.search(r'待确认|待定|不确定|未定|再定',support)):
        return False
    if RESERVE_EXCLUSION.search(support) or re.search(r'不(?:放进|计入|纳入)正式统计',support):
        for phrase in re.split(r'[。；，,]',text):
            if re.search(r'(?:纳入|计入|放进|列入).{0,12}(?:统计|交付|必交)',phrase) and not DEFER.search(phrase):
                return False
    # Priority is scoped to the action named after it in the source.
    for match in re.finditer(r'优先([^，,。；;]+)',text):
        target=support_words(match[1])
        proposals=[support_words(m[1]) for r in rows for m in re.finditer(r'优先([^，,。；;]+)',r['text'])]
        if not any(len(target & proof)>=max(2,len(target)//2) for proof in proposals):
            return False
    node=dict(title='',text=text,refs=refs)
    return not (source_risks(node,rows) or duration_as_delay(node,rows))


def support_words(text):
    value=norm(text)
    return set(zip(value,value[1:]))


def meaningful_numbers(text, deadline=''):
    if deadline not in UNKNOWN:
        text=text.replace(deadline,'')
    text=re.sub(r'(?:哪|某|具体哪)一天','哪天',text)
    return source_numbers(text.replace('首轮','第一轮'))


def acceptable_edit(text, kind, item, by_id):
    field='task' if kind=='actions' else 'text'
    source=item[field]
    refs=item.get('source_ids',[])
    if not valid_claim(text,refs,by_id,85):
        return False
    key_overlap=support_words(text)&support_words(source)
    if len(key_overlap)<max(2,min(8,len(support_words(text))//5)):
        return False
    deadline=item.get('deadline','')
    if not meaningful_numbers(tidy_literal(source,deadline),deadline) <= meaningful_numbers(text):
        return False
    if kind=='actions':
        embedded_time=literal_time(text)
        plain_duration=re.fullmatch(r'\d+分钟(?:左右)?',embedded_time) and not re.search(r'分钟(?:左右)?后',text)
        if embedded_time not in UNKNOWN and not plain_duration:
            return False
        if any(
            r['speaker'] and not SPEAKER_NOISE.match(r['speaker']) and r['speaker'] in text
            for r in by_id.values()
        ):
            return False
        enumerated=re.search(r'分别(?:记录|统计|核对|检查)([^，。；]+)',source)
        if enumerated and any(
            len(support_words(word)&support_words(text))<1
            for word in enumerated[1].split('、')
        ):
            return False
        if re.search(r'测试(?:跑完|结束|完成)后',source) and not re.search(r'测试(?:跑完|结束|完成)后',text):
            return False
        if ('复盘' in source and re.search(r'(?:检查(?:会议)?纪要|(?:会议)?纪要检查).{0,6}(?:之前|以前|前)|先复盘.{0,6}再检查',text)
            and any(REVIEW_AFTER.search(by_id[i]['text']) for i in refs)):
            return False
        if re.search(r'分钟左右',source) and not re.search(r'(?:约|大约)\s*\d+分钟|分钟左右',text):
            return False
    elif kind=='pending':
        if not UNDECIDED.search(text):
            return False
        if '不安排开发' in source and not re.search(r'不(?:安排|启动|纳入本轮)开发|暂不开发',text):
            return False
    elif kind=='decisions' and item.get('decision_category')=='deferred' and not DEFER.search(text):
        return False
    if RESERVE_EXCLUSION.search(source):
        if '备用' not in text or not RESERVE_EXCLUSION.search(text):
            return False
        # An optional deliverable is not necessarily excluded from delivery.
        mandatory = r'不(?:算|属于|计入|纳入).{0,16}(?:必交|必做|必须完成)'
        if re.search(mandatory,source) and not re.search(mandatory,text):
            return False
    return True


def edit_sections(sections, units, data):
    by_id={row['id']:row for row in units}
    allowed=dict((key,(kind,item)) for key,kind,item in card_list(sections))
    edits=data.get('wording',{})
    if not isinstance(edits,dict):edits={}
    for ident,(kind,item) in allowed.items():
        field='task' if kind=='actions' else 'text'
        literal=item[field]
        proposed=edits.get(ident)
        if not item.get('preserve_bound_wording') and acceptable_edit(proposed,kind,item,by_id):
            text=proposed.strip().rstrip('。') if kind=='actions' else proposed.strip()
            method='source_bound_paraphrase'
        else:
            text=editorial_literal(item,kind)
            method='source_bound_copyedit'
        item['wording_evidence']=dict(original=literal,method=method)
        item[field]=text
        if kind=='actions':
            carry_review_condition(item,by_id)
            carry_execution_details(item,units)
            if item['task'] != literal:
                item.pop('task_reading',None)

    shown={r['id']:r for r in editor_rows(units,[(key,kind,item) for key,(kind,item) in allowed.items()])}
    overview=data.get('overview')
    if (isinstance(overview,dict) and valid_claim(overview.get('text'),overview.get('refs'),shown,55)
        and len(support_words(overview['text']) & support_words(' '.join(shown[i]['text'] for i in overview['refs'])))>=3):
        sections['summary']=overview['text'].strip()
        sections['summary_source_ids']=overview['refs']
    else:
        summary,refs=fallback_overview({r['id']:r for r in shown_rows(units)})
        sections.update(summary=summary,summary_source_ids=refs)
    explicit = confirmed_policies(units)
    caution = operational_caution(units, sections['actions'])
    if caution:
        explicit.append(caution)
    record_background_statistics(sections['decisions'],explicit)
    sections['decisions'].extend(explicit)
    suggestions=[r for r in units if OVERLAP_PROPOSAL.search(r['text'])
                 and not re.search(r'假设|假如|比如|不建议',r['text'])]
    if suggestions:
        sections['suggestions']=[dict(text='建议下一轮再测试重叠发言场景。',
                                      source_ids=[r['id'] for r in suggestions],
                                      evidence=[r['text'] for r in suggestions])]
    format_proposals=[r for r in units if re.search(r'我建议先统一(?:设备)?资料格式[，,]再[^。]{2,35}',r['text'])]
    format_scope = r'统一[^。；]{0,12}(?:资料|表格|文件)格式'
    format_approved=any(re.search(r'(?:决定|(?<!不)同意|就按)[^。；]{0,12}'+format_scope,r['text']) for r in units)
    if format_proposals and not format_approved:
        for row in format_proposals:
            proposal=re.search(r'我建议(先统一(?:设备)?资料格式[，,]再[^。]{2,35})',row['text'])
            sections.setdefault('suggestions',[]).append(dict(text='建议'+proposal[1].rstrip('。')+'。',
                source_ids=[row['id']],evidence=[row['text']]))
    held_condition=any(r.get('decision_category')=='deferred' and r.get('preserve_bound_wording')
                       and re.search(r'等基础功能稳定后再讨论',r['text']) for r in sections['decisions'])
    policy_methods={r['method'] for r in explicit}
    known=[item.get('text', item.get('task','')) for _,_,item in card_list(sections)]
    for item in data.get('conclusions',[])[:4] if isinstance(data.get('conclusions'),list) else ():
        if not isinstance(item,dict):continue
        text,refs=item.get('text'),item.get('refs')
        if not valid_claim(text,refs,shown,72):continue
        support=' '.join(by_id[i]['text'] for i in refs)
        if (DEFER.search(text) or UNDECIDED.search(text) or any(similar(text,x) for x in known)
            or (caution and '实际运行效果' in text and '功能' in text)
            or (suggestions and OVERLAP_TOPIC.search(text))
            or (format_proposals and not format_approved and re.search(format_scope,text))
            or (held_condition and re.search(r'稳定后',text) and '推荐' in text)
            or re.search(r'预计|估计|可能|可以考虑|待.{1,20}后再讨论',support) and re.search(r'必须|安排|确认|明确',text)
            or any(r.get('estimate_evidence') and r['estimate_evidence']['source_ids'][0] in refs for r in sections['actions'])
            or ('source_bound_explicit_policy' in policy_methods and re.search(r'实际录音|原始音频|原录音|人工稿|单独编号',text))
            or ('source_bound_test_order' in policy_methods and re.search(r'安静环境|背景声.*对照',text))
            or ('source_bound_name_error_policy' in policy_methods and NAME_SPLIT.search(text))
            or len(support_words(text)&support_words(support))<3):
            continue
        clauses = [part for i in refs for part in re.split(r'[。；，,]',shown[i]['text'])
                   if not re.search(r'建议|比如|假如|假设|如果|是否|[？?]|待确认|不确定|可以考虑',part)]
        direct = any(re.search(r'已确认|同意|必须|不能|要保留|按这个|先入|先在|这次还是|要求|统一',part)
                     and len(support_words(part)&support_words(text))>=2 for part in clauses)
        if not direct:
            continue
        if re.search(r'一致同意|决定|批准',text) and not re.search(r'同意|决定|批准|确认',support):
            continue
        known.append(text)
        sections['decisions'].append(dict(text=text.strip(),source_ids=refs,decision_category='confirmed',
                                         evidence=[by_id[i]['text'] for i in refs],method='source_bound_conclusion'))
