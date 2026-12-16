"""Narrow textual-context checks; original timed ASR segments remain unchanged."""
import re

FRESH = re.compile(r'^(?:我|我们|你|你们|他|他们|她|她们|另外|还有|至于|不过|但是|如果|假如|要是|接下来|下一步|随后|同时|不|没|未)|^[\u4e00-\u9fff]{2,4}(?:负责|承担|表示|认为|说)')

def unfinished(text):
    """Strong grammatical cutoffs, not a general sentence-completion guess."""
    bare=text.rstrip().rstrip('。；，,; ').rstrip()
    if re.search(r'[！？!?]$',bare):return False
    if re.search(r'(?:以及|并且|关于|针对|包括|分别是|主要是|就是|用于|以便|把|和|与|及)$',bare):return True
    if bare.endswith('的'):
        # Copular answers such as "这是稳定的" are complete sentences.
        clause=re.split(r'[，；。]',bare)[-1]
        if re.search(r'(?:是|属于)[^，；。]{1,12}的$',clause):return False
        return len(clause)>=5 and bool(re.search(r'过程|方面|范围|条件|环境|情况|模式|状态|检查|排查|核对|整理|提供|提交|制定|编写|准备|负责',clause))
    return False

def review_description(text):
    return bool(re.search(r'(?:看有没有|检查是否|核对是否|避免|防止|不要|不能).{0,40}(?:写错|误写|写成|记错|误记|遗漏|漏掉|错误)',text))

def continuation(left,right):
    a=left.rstrip();b=right.lstrip()
    if re.search(r'[！？!?]$',a) or not b:return None
    bare=a.rstrip('。；，,; ').rstrip()
    # New statements, qualifications, and corrections stay separate.
    if unfinished(a) and not FRESH.search(b) and len(b)<=100:
        return bare+b
    if not a.endswith('。'):return None
    dated=re.search(r'(?:本周|下周|这周|周|星期)[一二三四五六日天](?:上午|下午|晚上|中午|早上)?(?:下班)?$',bare)
    if dated and re.match(r'^前(?:把|完成|提交|整理|提供|交付|给出|检查|核对)',b):return bare+b
    if re.search(r'(?:我)?(?:周|星期)$',bare) and re.match(r'^[一二三四五六日天](?:上午|下午|晚上|中午|早上)?.{0,14}前',b):return bare+b
    if bare.endswith('主要') and re.match(r'^(?:看|检查|核对)',b):return bare+b
    if bare.endswith('附') and b.startswith('上'):return bare+b
    fresh=re.match(r'^(?:我(?:负责|来|会|将|在|周|星期|今天|明天)|我们|你(?:来|负责)|另外|还有|至于|不过|但是|如果|假如|要是|不|没|未)',b)
    if not fresh and re.search(r'(?:时附|录音时长和|继续使用|是否做|配一[件份])$',bare):return bare+b
    if re.search(r'(?:确定|确认)的测试范围$',bare) and b.startswith('就是'):return bare+b
    return None

def continued_pledge(action,units):
    """Rebuild an existing explicit pledge only from its bound literal parts."""
    from minutes_core import explicit_owner
    owner=action.get('owner','');ids=set(action.get('source_ids',[]));by_id={u['id']:u for u in units}
    if not owner or re.search(r'未确认|未知|未明确|分段|S\d+',owner):return None
    for identifier in sorted(ids):
        first=by_id.get(identifier)
        if not first or first['speaker']!=owner or not unfinished(first['text']):continue
        clauses=re.split(r'[，；。]',first['text'].rstrip('。'))
        starts=[i for i,c in enumerate(clauses) if explicit_owner(c,owner)==owner]
        if not starts:continue
        text='，'.join(clauses[starts[0]:]);parts=[first];previous=first
        for _ in range(3):
            nxt=by_id.get(previous['id']+1)
            if not nxt or nxt['id'] not in ids or nxt['speaker']!=owner or not 0<=nxt['turn']-previous['turn']<=1:break
            joined=continuation(text,nxt['text'])
            if joined is None:break
            parts.append(nxt);text=joined;previous=nxt
            if not unfinished(text):break
        if len(parts)>1 and not unfinished(text):
            return dict(task=text.rstrip('。； '),parts=[dict(source_id=u['id'],quote=u['text']) for u in parts])
    return None
