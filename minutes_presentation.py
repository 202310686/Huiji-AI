"""Readable minutes, with evidence kept separately from the main document."""
import re
import json
from html import escape

def cell(value):
    value=re.sub(r'\s+',' ',str(value or '').strip())
    value=escape(value,quote=False)
    return re.sub(r'([\\`*_|\[\]<>#])',r'\\\1',value)

def unique(items,fields):
    seen=set();result=[]
    for item in items:
        key=tuple(str(item.get(f,'')).strip() for f in fields)
        if key not in seen and any(key):seen.add(key);result.append(item)
    return result

def render_clean_minutes(parsed,source='',notice=''):
    lines=['# 会议纪要']
    if notice:lines+=['', '> '+cell(notice)]
    # No inferred date or attendance: only explicit metadata lines from input.
    labels=[('会议主题','主题'),('会议时间','时间'),('参会人员','参会人员')]
    meta=[]
    for label,display in labels:
        match=re.search(r'^\s*'+label+r'\s*[：:]\s*([^\n]+)',source,re.M)
        if match:meta.append(f'- {display}：{cell(match.group(1))}')
    if meta:lines+=['','## 会议基本信息','']+meta
    discussion=parsed.get('discussion_items',[])
    summary=parsed.get('summary','')
    if discussion:
        texts=list(dict.fromkeys(i['text'].strip() for i in discussion if isinstance(i,dict) and i.get('text','').strip()))
        if texts:
            lines+=['','## 会议讨论内容','']
            if parsed.get('discussion_fallback')=='literal_source_excerpts':lines+=['以下为原文要点摘录：','']
            lines += [(str(n)+'. ' if len(texts)>1 else '')+cell(t) for n,t in enumerate(texts,1)]
    elif isinstance(summary,str) and summary.strip():
        # An extraction fallback is not presented as a completed semantic summary.
        text=summary
        if parsed.get('summary_method')=='source_discussion_digest_v1' or summary.startswith('讨论问题：'):
            text='讨论内容暂未完成概括，请查看上方会议文字。'
        lines+=['','## 会议讨论内容','',cell(text)]
    for key,title in [('decisions','会议决议'),('actions','待办事项'),('pending','待确认事项')]:
        fields=['task','owner','deadline'] if key=='actions' else ['text']
        items=unique(parsed.get(key,[]),fields)
        if not items:continue
        lines+=['','## '+title,'']
        if key=='actions':
            lines+=['| 待办事项 | 负责人 | 完成时间 | 状态 |','| --- | --- | --- | --- |']
            for item in items:
                values=[item.get(f) or '未明确' for f in fields]
                if item.get('name_review_required'):values[1]='姓名待核对（转写：'+values[1]+'）'
                if item.get('deadline_scope') and item.get('field_evidence'):values[2]+='（'+item['deadline_scope']+'）'
                # Never accept an unchecked model-written status.
                proof=item.get('field_evidence',{}).get('status',{})
                state=item.get('status','待确认') if proof.get('status')=='supported' and proof.get('quotes') and all(q in source for q in proof['quotes']) else '待确认'
                if state not in ['待开始','进行中','已完成']:state='待确认'
                lines.append('| '+' | '.join(cell(v) for v in values+[state])+' |')
        else:lines += [f'{n}. '+cell(i['text']) for n,i in enumerate(items,1)]
    name_reviews=parsed.get('name_check',{}).get('unverified_names',[])
    if name_reviews:
        lines+=['','## 姓名待核对','']
        for item in name_reviews:
            lines.append('- 转写姓名“'+cell(item['original_name'])+'”未在本场已确认姓名中核实；对应任务已标记姓名待核对，未擅自改成其他人。')
    if parsed.get('readability_issues'):
        lines+=['','## 需核对事项','']+[str(i)+'. '+cell(t) for i,t in enumerate(parsed['readability_issues'],1)]
    return '\n'.join(lines)

def from_literal_facts(facts):
    """Keep the small model's literal wording; do not invent an abstract."""
    result=dict(summary='',discussions=[],decisions=[],actions=[],pending=[])
    topics=[]
    for f in facts:
        kind=f['kind'];text=f['quote']
        if kind=='topic':topics.append(text)
        elif kind=='action':result['actions'].append(dict(task=text,owner=f['owner'],deadline=f['deadline']))
        elif kind=='decision':result['decisions'].append(dict(text=text))
        elif kind=='pending':result['pending'].append(dict(text=text))
    # These are source excerpts, not a newly inferred summary.
    result['summary']=' '.join(dict.fromkeys(topics))
    return result

def combine_sections(parts):
    combined=dict(summary='',discussions=[],decisions=[],actions=[],pending=[],review_items=[])
    summaries=[]
    for p in parts:
        if p.get('summary'):summaries.append(p['summary'])
        for key in ['decisions','actions','pending']:combined[key].extend(p.get(key,[]))
        combined['review_items'].extend(p.get('review_items',[]))
        combined['discussions'].extend(p.get('discussions',[]))
        combined.setdefault('discussion_items',[]).extend(p.get('discussion_items',[]))
    if len(parts)==1:combined['summary']=' '.join(summaries)
    else:
        topics=list(dict.fromkeys(t for p in parts for t in p.get('discussions',[]) if isinstance(t,str) and t.strip()))
        if topics:
            combined['summary']='分段提取的议题包括：'+'；'.join(topics[:4])+'。'+('其余议题见分段详情。' if len(topics)>4 else '')
        elif summaries:
            # Literal excerpts, explicitly labelled; no claim of global synthesis.
            excerpts=list(dict.fromkeys(re.split(r'(?<=[。！？!?])',s)[0] for s in summaries))
            combined['summary']='分段摘要摘录：'+' '.join(excerpts[:4])+(' 更多内容见分段详情。' if len(excerpts)>4 else '')
    return combined

EMPTY_PREVIEW='> 纪要将在这里显示。\n\n录音或文字处理完成后，可在此阅读、复制和下载。'

def build_minutes_view(gr,label,lines=10,editable=False,preview=True):
    if preview:
        gr.HTML('<div class="draft-indicator"><span></span>自动生成草稿 · 请核对后使用</div>')
        preview_view=gr.Markdown(value=EMPTY_PREVIEW,elem_classes=['minutes-preview'],sanitize_html=True,buttons=['copy'])
    with gr.Accordion('编辑 / 复制纪要文本' if editable else '复制纪要文本',open=False):
        text=gr.Textbox(label=label,lines=lines,interactive=editable,buttons=['copy'])
    if preview:text.change(lambda value:value or EMPTY_PREVIEW,[text],[preview_view],queue=False,api_name=False)
    return text


def save_evidence(history,record,details):
    """Best effort companion, bound to the exact source and minutes hashes."""
    from meeting_history import digest
    from long_meeting import write_json
    try:
        path=history.folder(record['id'])/f'minutes-evidence-r{record["revision"]}.json'
        if path.resolve().parent!=history.folder(record['id']):raise ValueError('依据文件路径不合法。')
        from history_timing import record_timing
        details=record_timing(history,record,details)
        if isinstance(details,dict) and details.get('source_catalogue') is not None:
            from minutes_source_catalog import catalogue
            details=dict(details,source_catalogue=catalogue(record['transcript'],record.get('original_segments',[])))
        write_json(path,dict(source_hash=digest(record['transcript']),minutes_hash=digest(record['minutes']),details=details))
        return ''
    except (OSError,ValueError,TypeError) as exc:return f' 纪要已保存，但依据详情暂未归档：{exc}'

def load_evidence(history,record):
    from meeting_history import digest
    try:
        folder=history.folder(record['id']);paths=[]
        for path in folder.glob('minutes-evidence-r*.json'):
            match=re.fullmatch(r'minutes-evidence-r(\d+)\.json',path.name)
            if match and int(match[1])<=record['revision'] and path.resolve().parent==folder:paths.append((int(match[1]),path))
        for _,path in sorted(paths,reverse=True):
            try:data=json.loads(path.read_text(encoding='utf-8'))
            except (OSError,ValueError):continue
            if data.get('source_hash')==digest(record['transcript']) and data.get('minutes_hash')==digest(record['minutes']):return data['details']
    except (OSError,ValueError,KeyError,TypeError):pass
    return {}
