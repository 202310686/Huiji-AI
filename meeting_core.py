"""Conservative naming of MOSS segments; no identity propagation to short turns."""
import math

def naming_explanation(row):
    reason=str(row.get('reason') or '未进行声纹匹配')
    match=row.get('match') or {};scores=match.get('scores') or []
    if not scores:return reason
    best=scores[0].get('similarity');threshold=match.get('threshold')
    if isinstance(best,(float,int)) and isinstance(threshold,(float,int)):
        reason+=f'；最高相似度{best:.3f}，要求≥{threshold:.3f}'
        if len(scores)>1 and isinstance(scores[1].get('similarity'),(float,int)):
            gap=best-scores[1]['similarity'];reason+=f'；前两名分差{gap:.3f}'
    return reason

def screen_segments(segments,duration):
    if not math.isfinite(duration) or duration<=0:raise ValueError('音频时长无效。')
    rows=[]
    for item in segments:
        start,end=item.get('start'),item.get('end')
        valid=all(isinstance(x,(float,int)) and not isinstance(x,bool) and math.isfinite(x) for x in (start,end))
        valid=valid and 0<=start<duration and start<end<=duration+.05
        row=dict(start=float(start) if isinstance(start,(float,int)) and math.isfinite(start) else None,
                 end=float(end) if isinstance(end,(float,int)) and math.isfinite(end) else None,
                 speaker=str(item.get('speaker') or '未标注'),text=str(item.get('text') or ''),eligible=False,reason='')
        if valid and end>duration:
            row['end']=duration
            row['timestamp_adjustment']=dict(original_end=float(end),clamped_end=duration,policy='end_overshoot_at_most_50ms')
        if not valid:row['reason']='时间范围无效，需核对原音频'
        elif row['end']-row['start']+1e-6<3.2:row['reason']='片段太短，不填写姓名'
        else:row['eligible']=True
        row['_valid']=bool(valid);rows.append(row)
    for i,row in enumerate(rows):
        if row['_valid'] and any(i!=j and other['_valid'] and min(row['end'],other['end'])>max(row['start'],other['start']) for j,other in enumerate(rows)):
            row['eligible']=False;row['reason']='与其他片段重叠，不填写姓名'
    for row in rows:row.pop('_valid')
    return rows

def attach_names(rows,decisions):
    result=[];identities={}
    for i,row in enumerate(rows):
        decision=decisions.get(i,{}) if row['eligible'] else {}
        accepted=bool(decision.get('accepted'))
        item=dict(row,name=decision.get('name','') if accepted else '',
            reason=row['reason'] or decision.get('reason','未进行声纹匹配'),
            match=decision)
        if accepted:
            identities.setdefault(row['speaker'],set()).add(decision['scores'][0]['id'])
        result.append(item)
    conflicting={label for label,ids in identities.items() if len(ids)>1}
    for item in result:
        if item['speaker'] in conflicting:
            item['name']='';item['reason']='同一说话人标签匹配出不同身份，姓名冲突需核对'
    return result

def render_transcript(rows):
    def stamp(value):
        if value is None or value<0:return '?'
        return f'{int(value)//60:02d}:{value%60:06.3f}'
    lines=[]
    for row in rows:
        person=f'{row["name"]}（{row["speaker"]}）' if row.get('name') else f'未确认姓名（{row["speaker"]}）'
        note=' [交付范围用词待回听]' if row.get('minutes_safe_text') else ''
        lines.append(f'[{stamp(row["start"])}–{stamp(row["end"])}] {person}：{row["text"]}{note}')
    return '\n'.join(lines)

def render_minutes_source(rows):
    """Derived text with bounded, same-person punctuation repairs."""
    from minutes_context import continuation
    lines=[]
    for row in rows:
        name=row.get('name') or '未确认姓名'+row['speaker']
        text=row.get('minutes_safe_text',row['text']);joined=False
        if lines and row.get('name') and lines[-1]['name']==name:
            previous=lines[-1]
            if isinstance(row.get('start'),(int,float)) and isinstance(previous.get('end'),(int,float)) and 0<=row['start']-previous['end']<=3:
                fixed=continuation(previous['text'],text)
                if fixed is not None:previous.update(text=fixed,end=row['end']);joined=True
        if not joined:lines.append(dict(name=name,text=text,end=row.get('end')))
    return '\n'.join(r['name']+'：'+r['text'] for r in lines)
