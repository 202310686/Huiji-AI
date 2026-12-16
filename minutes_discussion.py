"""Bounded source-grounded discussion digest; never creates task assignments."""
import re
from minutes_core import source_units


def discussion_digest(source):
    buckets={'讨论问题':[],'回应与提议':[],'讨论内容':[]};ids=[];seen=set();size=0
    for u in source_units(source):
        text=u['text'].strip()
        if u['speaker'] in ['会议主题','会议时间','会议地点','参会人员','记录人']:continue
        # Remove conversational acknowledgements, not modal/negative qualifiers.
        text=re.sub(r'^(?:(?:OK|ok|嗯|呃|啊|好的)[，,、\s]*)+','',text)
        if not text or re.fullmatch(r'(?:我问你呢[，,]?你回答我|你回答我|今天就到这里|谢谢大家|同意|好)[。！？!?]*',text):continue
        if re.fullmatch(r'[一二三四五六七八九十零\d，,、\s。]+',text):continue
        if len(text)<5 or text in seen:continue
        if len(ids)>=6 or size+len(text)>360:continue
        key='讨论问题' if re.search(r'[？?]|要不要|是不是|是否|打不打',text) else '回应与提议' if re.search(r'可能|或[者是]|建议|考虑|不确定|还没|再讨论|暂不|先不',text) else '讨论内容'
        buckets[key].append(text);ids.append(u['id']);seen.add(text);size+=len(text)
    parts=[]
    for label,texts in buckets.items():
        if not texts:continue
        text='；'.join(t.rstrip('。；') for t in texts)
        parts.append(label+'：'+text+('' if text.endswith(('？','?','！','!')) else '。'))
    summary=' '.join(parts)
    if summary:summary+=' 本段未提取到明确决定或任务分工。'
    return summary,ids
