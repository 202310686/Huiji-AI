"""Restore omitted boundaries from literal task time evidence, never infer dates."""
import re

BASE=r'(?:下下周|下周|本周|这周|周|星期)[一二三四五六日天]|(?:本|下|这)周(?:末)?|(?:今天|明天|后天|本月|下月|月底)|(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[:：]\d{2}|[一二三四五六七八九十两\d]+(?:个工作日|工作日|天|小时|分钟)'
PHRASE=re.compile(r'(?:预计|估计|争取|力争)?\s*(?:'+BASE+r')(?:下班|下午|上午|中午|晚上)?(?:之前|以前|之内|以内|之后|以后|前|内|后|左右)?')


def restore(item,rows=()):
    """Return a copy. Only a unique exact enclosing phrase can extend a deadline."""
    out=dict(item);value=str(item.get('deadline') or '')
    if value in {'','未明确','待确认'} or not PHRASE.fullmatch(value):return out
    quote=item.get('task_quote','')
    # The task quote has already passed literal source validation in the worker.
    # Legacy UI callers must separately establish its presence in their source.
    sources=[quote] if quote else [rows[i-1].get('text','') for i in item.get('time_refs',[]) if type(i) is int and 1<=i<=len(rows)]
    phrases={m[0].strip() for source in sources for m in PHRASE.finditer(source) if value in m[0]}
    if len(phrases)==1:
        phrase=next(iter(phrases))
        if phrase!=value:
            out['deadline']=phrase
            out['deadline_phrase_check']=dict(original=value,restored=phrase,policy='unique_literal_task_time_phrase')
    elif len(phrases)>1:
        out['deadline']='未明确'
        out['deadline_phrase_check']=dict(original=value,reason='同一依据内有不同时间限定，未自动选择。')
    return out
