"""Compact display labels; persisted meeting titles and IDs are unchanged."""
from collections import Counter


def short_title(value, limit=22):
    title=' '.join(str(value or '').split()) or '未命名会议'
    return title if len(title)<=limit else title[:limit-1]+'…'


def meeting_choices(records):
    labels=[short_title(r['title']) for r in records]
    totals=Counter(labels);seen=Counter();choices=[];used=set()
    for record,base in zip(records,labels):
        seen[base]+=1;label=base
        if totals[base]>1:
            suffix=f' · {seen[base]}'
            label=short_title(base,22-len(suffix))+suffix
        while label in used:
            seen[base]+=1;suffix=f' · {seen[base]}'
            label=short_title(base,22-len(suffix))+suffix
        used.add(label)
        choices.append((label,record['id']))
    return choices
