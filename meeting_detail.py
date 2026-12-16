"""Meeting result readers. Reuse saved evidence and immutable ASR; no inference."""
from html import escape, unescape
from pathlib import Path
import hashlib,json,math,re,wave

PAGE_SIZE=40
TASK_LABELS = {
    'task': '任务', 'deliverable': '交付物', 'requirement': '整理要求', 'priority': '优先处理',
    'estimate_condition': '估时前提', 'estimate': '预估进度', 'prior_estimate': '此前估计', 'follow_up': '后续测试',
}
COLORS=['#29665a','#455cc3','#a25c24','#9b4773','#407da0','#73613c','#6d57a4','#557c36']
CSS='''
.meeting-detail-scope{color:#294139;font-size:14px;line-height:1.85;overflow-wrap:anywhere}
.meeting-detail-scope h1{font-size:23px;margin:8px 0 6px;color:#203e35}.meeting-detail-scope h2{font-size:17px;margin:28px 0 15px;padding-bottom:9px;border-bottom:1px solid #e8eeea}.meeting-detail-scope h3{font-size:15px;margin:0 0 8px}
.meeting-detail-scope .detail-toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px}.meeting-detail-scope .detail-draft{font-size:12px;color:#8c7959}.meeting-detail-scope .detail-note{font-size:12px;color:#74847b;background:#f5f8f6;border-radius:8px;padding:10px 13px;margin:12px 0}
.meeting-detail-scope .detail-meta{display:grid;grid-template-columns:1fr 1fr;gap:11px}.meeting-detail-scope .detail-meta>div{padding:13px 15px;border:1px solid #e4ebe6;border-radius:9px;background:#fafcfb}.meeting-detail-scope .detail-meta small{display:block;color:#859288;font-size:11px}.meeting-detail-scope .detail-meta strong{display:block;font-weight:550;font-size:13px;margin-top:5px}
.meeting-detail-scope .detail-topic{border:1px solid #e4ebe6;border-radius:10px;padding:16px 17px;margin:12px 0}.meeting-detail-scope .detail-topic p{margin:7px 0;white-space:pre-wrap}.meeting-detail-scope .detail-outcome{font-size:13px;padding:8px 11px;border-left:3px solid #7eaa93;background:#f4f8f5;margin-top:10px;white-space:pre-wrap}.meeting-detail-scope .detail-outcome.pending{border-color:#c7a25d;background:#fcf9f1}.meeting-detail-scope .detail-outcome.held{border-color:#a0a7ab;background:#f6f7f8}
.meeting-detail-scope .detail-chapter{display:grid;grid-template-columns:78px 1fr;gap:12px;padding:14px 0;border-bottom:1px solid #edf1ed}.meeting-detail-scope .detail-chapter p{font-size:13px;color:#607469;margin:4px 0;white-space:pre-wrap}
.meeting-detail-scope button{font:inherit;cursor:pointer}.meeting-detail-scope .detail-seek{background:#edf5f0;color:#29665a;border:1px solid #dae8df;border-radius:6px;padding:4px 9px;font-size:12px;white-space:nowrap;height:32px}.meeting-detail-scope .detail-copy{background:#fff;color:#526c5d;border:1px solid #dbe6df;border-radius:7px;padding:5px 11px;font-size:12px}.meeting-detail-scope button:focus-visible{outline:2px solid #438a6d;outline-offset:3px}
.meeting-detail-scope .detail-quote{padding:13px 16px;border-left:3px solid #c8dcd0;background:#f8faf8;border-radius:0 9px 9px 0;margin:12px 0}.meeting-detail-scope .detail-quote p{white-space:pre-wrap;margin:0 0 8px}.meeting-detail-scope .detail-byline{font-size:12px;color:#6e8275;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.meeting-detail-scope .detail-table-scroll{overflow-x:auto;max-width:100%}.meeting-detail-scope table{width:100%;border-collapse:collapse;font-size:13px;min-width:480px}.meeting-detail-scope th,.meeting-detail-scope td{text-align:left;border:1px solid #e0e9e2;padding:10px 12px;vertical-align:top;white-space:pre-wrap}.meeting-detail-scope th{background:#f0f6f2;color:#466452;font-weight:550}
.meeting-detail-scope .asr-turns{max-height:700px;overflow:auto;scrollbar-width:thin}.meeting-detail-scope .asr-turn{display:flex;gap:13px;padding:17px 6px;border-bottom:1px solid #edf1ee}.meeting-detail-scope .asr-avatar{flex:0 0 30px;width:30px;height:30px;border-radius:9px;color:#fff;display:grid;place-items:center;font-size:12px}.meeting-detail-scope .asr-body{flex:1;min-width:0}.meeting-detail-scope .asr-heading{display:flex;gap:12px;align-items:center;margin-bottom:7px;flex-wrap:wrap}.meeting-detail-scope .asr-text{white-space:pre-wrap;margin:0;color:#344b3e;line-height:1.9}.meeting-detail-scope .asr-tag{font-size:10px;color:#87948b}.meeting-detail-scope .detail-seek-message{font-size:12px;color:#597768;min-height:22px;margin-top:7px}
@media(max-width:720px){.meeting-detail-scope .detail-meta{grid-template-columns:1fr}.meeting-detail-scope .detail-chapter{grid-template-columns:70px 1fr;gap:8px}.meeting-detail-scope .detail-topic{padding:12px}.meeting-detail-scope .asr-turn{gap:8px}.meeting-detail-scope .asr-tag{display:none}}
'''

def script(audio_id):
    return '''
const root=element;
function audioIn(node){
  if(!node)return null;
  if(node.tagName==='AUDIO')return node;
  const own=node.querySelector?.('audio');if(own)return own;
  for(const child of node.querySelectorAll?.('*')||[]){if(child.shadowRoot){const a=audioIn(child.shadowRoot);if(a)return a;}}
  return null;
}
root.addEventListener('click',async(event)=>{
  const copy=event.target.closest('[data-detail-copy]');
  if(copy&&root.contains(copy)){
    const text=root.querySelector('[data-copy-text]')?.textContent||'';
    const label=copy.dataset.copyLabel||(copy.dataset.copyLabel=copy.textContent);
    try{await navigator.clipboard.writeText(text);copy.textContent='已复制';setTimeout(()=>{copy.textContent=label},1500);}catch(e){copy.textContent='复制失败，请重试';}return;
  }
  const button=event.target.closest('[data-seek]');if(!button||!root.contains(button))return;
  const seconds=Number(button.dataset.seek);if(!Number.isFinite(seconds)||seconds<0)return;
  const bridge=document.querySelector('#'+AUDIO_ID+'-seek-bridge input');
  const message=root.querySelector('[data-seek-message]');
  if(!bridge){if(message)message.textContent='录音尚未加载或文件不可用，暂不能定位。';return;}
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(bridge,String(seconds));
  bridge.dispatchEvent(new Event('input',{bubbles:true}));
  if(message)message.textContent='已定位到 '+button.textContent.trim()+'，点击播放器播放即可回听。';
});
'''.replace('AUDIO_ID',json.dumps(audio_id))

def stamp(value):
    if not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or value<0:return '时间未明确'
    value=int(value);hours,value=divmod(value,3600);minutes,seconds=divmod(value,60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes:02d}:{seconds:02d}'

def timed(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0
def norm(text):return re.sub(r'[\W_]+','',str(text),flags=re.UNICODE)
def clean(value,default='待确认'):
    text=str(value or '').strip()
    return default if text in {'','未明确','未说明','未知','未提供'} else text
def e(value):return escape(str(value),quote=True)
def unique(items,keys):
    out=[];seen=set()
    for item in items:
        if not isinstance(item,dict):continue
        key=tuple(norm(item.get(k,'')) for k in keys)
        if any(key) and key not in seen:seen.add(key);out.append(item)
    return out

def raw_turns(original,current=None):
    """Copy text from the immutable snapshot, never from the edited transcript."""
    out=[];current=current or original;colors={}
    for index,row in enumerate(original):
        if not isinstance(row,dict) or not isinstance(row.get('text'),str):continue
        other=current[index] if index<len(current) and isinstance(current[index],dict) else row
        same=other.get('speaker')==row.get('speaker') and other.get('start')==row.get('start')
        name=(other.get('name') if same else row.get('name')) or ''
        speaker=str(row.get('speaker') or '未标注说话人');key=name or speaker
        color=colors.setdefault(key,COLORS[len(colors)%len(COLORS)])
        start=row.get('start');end=row.get('end');valid=timed(start) and timed(end) and end>=start
        out.append(dict(index=index,start=start if valid else None,end=end if valid else None,text=row['text'],speaker=speaker,name=name,color=color))
        if isinstance(row.get('raw_recognized_text'),str) and row['raw_recognized_text']!=row['text']:out[-1]['raw_recognized_text']=row['raw_recognized_text']
    if all(timed(row['start']) for row in out):out.sort(key=lambda row:(row['start'],row['index']))
    return out

def recording_info(record,current,turns):
    from recording_metadata import audio_info
    info=audio_info(record,current);audio=record.get('audio')
    names=list(dict.fromkeys(row['name'] for row in turns if row['name']))
    unknown=any(not row['name'] for row in turns)
    people=(f'已匹配 {len(names)} 人'+('；另有未确认片段' if unknown else '（姓名待核对）')) if names else '未明确'
    return dict(info,people=people,names=names,audio_available=bool(audio and Path(audio).is_file()))

def context_for_record(history,record,current=None):
    if current is None:
        from meeting_name_resolutions import current_result
        current=current_result(history,record)
    original=record.get('original_segments',[])
    turns=raw_turns(original,current.get('segments',[]))
    from minutes_presentation import load_evidence
    evidence=load_evidence(history,record)
    sections=evidence.get('minutes_sections') or {}
    return dict(record_id=record['id'],revision=record['revision'],title=record['title'],saved_minutes=record['minutes'],source=record['transcript'],
                sections=sections,turns=turns,recording=recording_info(record,current,turns),minutes_stale=bool(record.get('minutes_stale')),has_evidence=bool(sections))

def live_context(identifier,result,minutes,metrics,previous=None):
    import gradio as gr
    if not identifier or not isinstance(result,dict) or not result.get('segments'):
        return ({},None,report_html({},''),transcript_html({})[0],1,speaker_update({})) if previous else (gr.skip(),)*6
    try:
        from meeting_history import History
        history=History();record=history.open(identifier)
        if previous and previous.get('record_id')==record['id'] and previous.get('revision')==record['revision']:return (gr.skip(),)*6
        context=context_for_record(history,record)
        return context,record['audio'],report_html(context,minutes),transcript_html(context)[0],1,speaker_update(context)
    except (OSError,ValueError,KeyError,TypeError):
        return {},None,report_html({},''),transcript_html({})[0],1,speaker_update({})

def history_context(identifier,minutes,previous=None):
    import gradio as gr
    try:
        from history_ui import HISTORY
        record=HISTORY.open(identifier)
        if previous and previous.get('record_id')==record['id'] and previous.get('revision')==record['revision']:return (gr.skip(),)*5
        context=context_for_record(HISTORY,record)
        return context,report_html(context,record['minutes']),transcript_html(context)[0],1,speaker_update(context)
    except (OSError,ValueError,KeyError,TypeError):return {},report_html({},''),transcript_html({})[0],1,speaker_update({})

def parse_task_reading(cell):
    """Read labelled lines from our exported task cell, including saved edits."""
    keys = {f'**{label}**：': key for key, label in TASK_LABELS.items()}
    fields = {}
    for line in cell.split('<br>'):
        label, separator, value = line.partition('：')
        key = keys.get(label + separator)
        if key is None or key in fields or not value.strip():
            return {}
        fields[key] = unescape(value.strip())
    return fields if 'task' in fields or 'deliverable' in fields else {}


def parse_saved(text):
    """Read older saved headings/tables verbatim; this is not an AI rewrite."""
    sections=dict(discussion_items=[],decisions=[],actions=[],pending=[],suggestions=[],basic_info={})
    mode='';category='confirmed';columns=['task','owner','deadline','status']
    for raw in str(text or '').splitlines():
        line=raw.strip()
        if line.startswith('# ') and line[2:].endswith('纪要'):
            sections['report_title']=line[2:]
        if line.startswith('## '):
            headings={'会议概况':'summary','会议结论':'decisions','暂缓事项':'decisions','待确认事项':'pending','讨论建议':'suggestions'}
            heading=line[3:]
            mode=headings.get(heading)
            if mode is None:
                mode='discussion_items' if '讨论' in line or '议题详细' in line else 'decisions' if '决议' in line else 'actions' if '待办' in line else 'pending' if '待确认' in line else 'summary' if '总结' in line else 'metadata'
            if heading in headings:
                if heading=='会议概况':sections['presentation_style']='compact_decisions'
                category='deferred' if heading=='暂缓事项' else 'confirmed'
            continue
        if line.startswith('###'):
            if re.search(r'待确认|未决',line):mode='pending'
            elif re.search(r'处理方式|已确定|暂缓|不纳入|否决',line):mode='decisions'
            category='deferred' if re.search(r'暂缓|不纳入|否决',line) else 'confirmed';continue
        meta=re.match(r'^-\s*\*\*(.+?)\*\*\s*[:：]\s*(.*)',line)
        if meta:sections['basic_info'][meta[1]]=meta[2];continue
        if mode=='actions' and line.startswith('|'):
            cells=[re.sub(r'\\\|','|',c.strip()) for c in re.split(r'(?<!\\)\|',line.strip('|'))]
            aliases={'待办事项':'task','具体任务':'task','任务内容':'task','任务':'task','负责人':'owner','完成时间':'deadline','状态':'status','任务状态':'status'}
            if '负责人' in cells and any(cell in cells for cell in ['待办事项','具体任务','任务内容','任务']):columns=[aliases.get(cell,'') for cell in cells];continue
            if len(cells)>=3 and not all(re.fullmatch(r'[:\- ]*',cell) for cell in cells):
                item={key:value for key,value in zip(columns,cells) if key}
                reading=parse_task_reading(item.get('task',''))
                if reading:
                    item['task_reading']=reading
                    item['task']='。'.join(reading.values())
                sections['actions'].append(item)
        elif mode in ['discussion_items','decisions','pending','suggestions']:
            match=re.match(r'^\d+[.、]\s*(?:\*\*(.+?)\*\*\s*[:：]?\s*)?(.*)',line)
            if match and match[2]:sections[mode].append(dict(title=match[1] or '事项',text=match[2],decision_category=category))
            elif mode=='discussion_items' and sections[mode] and raw.startswith('   - '):
                sections[mode][-1]['text']+='\n'+line[2:]
            elif mode in ['decisions','pending','suggestions'] and line.startswith('- '):sections[mode].append(dict(title='事项',text=line[2:],decision_category=category))
        elif mode=='summary' and line and not line.startswith(('>','#')):
            sections['meeting_summary']=(sections.get('meeting_summary','')+' '+line).strip()
    return sections

def quote_positions(item,turns):
    quotes=item.get('evidence') or []
    if item.get('quote'):quotes=[item['quote']]+quotes
    flattened='';ranges=[]
    for row in turns:
        text=norm(row['text']);ranges.append((len(flattened),len(flattened)+len(text)));flattened+=text
    found=set()
    for quote in quotes:
        text=str(quote)
        # Source evidence usually omits the speaker prefix; strip it only if it
        # is an actual label in this recording.
        for row in turns:
            for label in [row['name'],row['speaker'],'未确认姓名'+row['speaker']]:
                if label and re.match(r'^'+re.escape(label)+r'[:：]',text):text=re.sub(r'^'+re.escape(label)+r'[:：]','',text,1)
        needle=norm(text)
        if len(needle)<6:continue
        start=flattened.find(needle)
        if start<0 or flattened.find(needle,start+1)>=0:continue
        stop=start+len(needle)
        found.update(i for i,(a,b) in enumerate(ranges) if a<stop and b>start)
    return sorted(found)

def chapter_data(sections,turns):
    # Chapters describe consecutive phases, independently of thematic topics.
    # Legacy topic lists are not silently relabelled as chapter summaries.
    chapters=[]
    for index,item in enumerate(sections.get('chapter_items',[])):
        indices=quote_positions({'quote':item.get('start_quote','')},turns)
        valid=[turns[i] for i in indices if timed(turns[i]['start'])]
        start=min(row['start'] for row in valid) if valid else None
        chapters.append(dict(start=start,title=item.get('title') or '会议议题',text=item.get('text',''),source_order=index))
    # Preserve validated chapter content even when its audio anchor is ambiguous.
    # Missing timestamps are explicitly shown by seek(), never guessed.
    return sorted(chapters,key=lambda x:x['start']) if all(timed(c['start']) for c in chapters) else chapters

def highlight_data(sections,turns):
    selected=[];seen=set();seen_text=set()
    duration=max((row['end'] for row in turns if timed(row['end'])),default=0)
    limit=min(3 if duration<=600 else 5,max(1,len(turns)//4))
    if sections.get('concise_presentation'):limit=min(limit,3)
    for kind in ['decisions','actions','discussion_items','pending']:
        for item in sections.get(kind,[]):
            quote=item.get('task_quote') if kind=='actions' else item.get('quote')
            positions=quote_positions({'quote':quote},turns) if quote else quote_positions(item,turns)
            for index in positions:
                row=turns[index]
                text=norm(row['text'])
                if len(text)<12 or row['index'] in seen or text in seen_text:continue
                # Ordinary progress reports and filler are not quotable merely
                # because they appear somewhere in the topic evidence.
                if kind=='discussion_items' and not re.search(r'风险|关键|建议|需要|必须|无法|先|明确|统一',row['text']):continue
                seen.add(row['index']);seen_text.add(text);selected.append(row)
                break
            if len(selected)>=limit:break
        if len(selected)>=limit:break
    return sorted(selected,key=lambda row:row['start'] if timed(row['start']) else float('inf'))

def seek(value):
    return '<button type="button" class="detail-seek" data-seek="'+str(float(value))+'" aria-label="定位到 '+e(stamp(value))+'">'+e(stamp(value))+'</button>' if timed(value) else '<span class="asr-tag">时间未明确</span>'

def empty(message):return '<div class="detail-note">'+e(message)+'</div>'

def report_parts(context,minutes):
    context=context or {};recording=context.get('recording',{});turns=context.get('turns',[])
    generating=isinstance(minutes,str) and minutes.startswith('正在')
    if generating:minutes=context.get('saved_minutes') or ''
    saved=bool(minutes and minutes==context.get('saved_minutes'))
    sections=context.get('sections') if saved and context.get('sections') else parse_saved(minutes)
    sections=sections or {};info=sections.get('basic_info',{})
    compact=sections.get('presentation_style')=='compact_decisions'
    discussions=unique(sections.get('discussion_items',[]),['title','text']);decisions=unique(sections.get('decisions',[]),['title','text'])
    actions=unique(sections.get('actions',[]),['task','owner','deadline']);pending=unique(sections.get('pending',[]),['title','text'])
    from minutes_format import deferred
    agreed=[item for item in decisions if not deferred(item)];held=[item for item in decisions if deferred(item)]
    chapters=chapter_data(sections,turns) if not compact else []
    highlights=highlight_data(sections,turns) if not compact else []
    from recording_metadata import time_label,range_label
    recording_time=time_label(recording)
    duration=stamp(recording.get('duration')) if timed(recording.get('duration')) else '未明确'
    content_type=clean(sections.get('meeting_type'),'未明确')
    summary=sections.get('meeting_summary') or sections.get('summary') or ''
    parts=['<div class="meeting-detail-scope"><style>'+CSS+'</style><div class="detail-toolbar"><div><h1>'+e(sections.get('report_title') or '会议纪要')+'</h1><span class="detail-draft">自动生成草稿，未经审核</span></div><button type="button" class="detail-copy" data-detail-copy>复制全文</button></div>']
    recording_heading='一、录音信息'
    markdown=['# '+str(sections.get('report_title') or '会议纪要') if compact else '# 📑 智能总结','','> 自动生成草稿，未经审核','','## '+recording_heading,'']
    if generating:parts.append(empty('纪要正在生成，原始文字记录已可查看。'))
    if saved and not summary and not sections.get('meeting_summary'):
        parts.append(empty('这是缺少整场总结的历史纪要。新版式不会自动重写旧内容；可点击“重新生成纪要”使用当前规则，原版本会保留供对比。'))
    if context.get('minutes_stale'):parts.append(empty('会议文字已有修订，当前纪要需更新。ASR原始文字保留；请使用最新规则重新生成。'))
    if minutes and not saved:parts.append(empty('正在显示当前编辑的纪要；保存后可回查版本。章节和原话只在能够核对原文时显示。'))
    parts+=['<h2>'+recording_heading+'</h2><div class="detail-meta">']
    for label,value in [('录音时间',recording_time),('录音时长',duration),('参与人数',recording.get('people','未明确')),('内容类型',content_type)]:
        parts.append('<div><small>'+e(label)+'</small><strong>'+e(value)+'</strong></div>');markdown.append('- '+label+'：'+value)
    if recording.get('start','未明确')=='未明确' and range_label(recording):
        markdown.insert(markdown.index('- 录音时长：'+duration)+1,'- 音频播放范围：'+range_label(recording))
    parts.append('</div>')
    if info.get('会议主题'):parts.append('<p><strong>会议主题：</strong>'+e(info['会议主题'])+'</p>')
    if recording.get('start','未明确')=='未明确':
        note=('音频播放范围：'+range_label(recording)+'。' if range_label(recording) else '')+'此录音没有保存实际录制起止时间。'
        parts.append(empty(note))
    summary_heading='会议概况' if compact else '二、录音总结'
    parts.append('<h2>'+summary_heading+'</h2>');markdown+=['','## '+summary_heading,'']
    if summary:parts.append('<p>'+e(summary)+'</p>');markdown.append(str(summary))
    else:
        message='这条记录未单独保存整场录音总结，现有议题和安排见下方。重新生成后可按新结构整理。' if minutes else '完成纪要生成后在此显示整场录音总结；不会为填满栏目补写内容。'
        parts.append(empty(message));markdown.append(message)
    if not compact:
        parts.append('<h2>三、议题详细总结</h2>');markdown+=['','## 三、议题详细总结','']
    elif discussions:
        markdown+=['','## 讨论议题','']
    if sections.get('discussion_organization',{}).get('status')=='kept_original':
        notice='本次保留了完整议题要点，部分同类内容尚未合并。'
        parts.append(empty(notice));markdown.append('> '+notice+'\n')
    for index,item in enumerate(discussions,1):
        heading=str(item.get('title') or '讨论议题');text=str(item.get('text') or '')
        parts.append('<article class="detail-topic"><h3>'+str(index)+'. '+e(heading)+'</h3><p>'+e(text)+'</p></article>')
        first,*remaining=text.split('\n')
        markdown += [f'{index}. **{heading}**：{first}',*('   - '+point for point in remaining),'']
    if not discussions and not compact:parts.append(empty('尚无可确认的议题总结。'));markdown.append('尚无可确认的议题总结。')
    # Keep decisions and unresolved matters within the requested third section.
    outcomes=[('会议结论',agreed,''),('暂缓事项',held,'held'),('待确认事项',pending,'pending'),('讨论建议',sections.get('suggestions',[]),'')] if compact else [
        ('已确定的处理方式',agreed,''),('暂缓或不纳入当前阶段',held,'held'),('尚待确认的问题',pending,'pending')]
    heading_level=2 if compact else 3
    for label,items,kind in outcomes:
        if not items:continue
        parts.append(f'<h{heading_level}>'+label+f'</h{heading_level}>');markdown+=['','#'*heading_level+' '+label,'']
        for item in items:
            text=str(item.get('text') or item.get('title') or '')
            parts.append('<div class="detail-outcome '+kind+'">'+e(text)+'</div>');markdown.append('- '+text)
    if minutes and not decisions and not compact:parts.append(empty('未提取到可确认的会议决议；讨论意见和建议不自动升级为决定。'))
    if not compact:
        parts.append('<h2>四、章节概要</h2>');markdown+=['','## 四、章节概要','']
        if chapters:
            parts.append(empty('按录音顺序归纳连续会议阶段；时间来自ASR原始片段。点击时间戳可定位录音。'))
            for chapter in chapters:
                parts.append('<div class="detail-chapter"><div>'+seek(chapter['start'])+'</div><div><h3>'+e(chapter['title'])+'</h3><p>'+e(chapter['text'])+'</p></div></div>')
                markdown.append('- ['+stamp(chapter['start'])+'] '+str(chapter['title'])+'：'+str(chapter['text']))
        else:
            state=sections.get('chapter_generation',{})
            message=('章节概要未通过范围或事实核对，暂未展示。可在文字记录中按时间戳回听。' if state.get('status')=='unavailable' else '此记录尚无可可靠定位的分阶段章节概要。文字记录中的原始时间戳仍可定位录音。')
            parts.append(empty(message));markdown.append(message)
        parts.append('<h2>五、金句精选</h2>');markdown+=['','## 五、金句精选','']
        if highlights:
            parts.append(empty('以下是与纪要要点对应的原始发言摘录，保留ASR原文；未做润色。'))
            for row in highlights:
                person=row['name'] or row['speaker']
                parts.append('<blockquote class="detail-quote"><p>'+e(row['text'])+'</p><div class="detail-byline"><span>'+e(person)+'</span>'+seek(row['start'])+'</div></blockquote>')
                markdown.append('> '+row['text']+'\n\n— '+person+' · '+stamp(row['start']))
        else:parts.append(empty('尚无可核对的重点发言，不将寒暄或填充语自动列为金句。'));markdown.append('暂无可核对的重点发言。')
    actions_heading='待办事项' if compact else '六、待办事项'
    parts.append('<h2>'+actions_heading+'</h2>');markdown+=['','## '+actions_heading,'']
    if actions:
        parts.append('<div class="detail-table-scroll" role="region" aria-label="待办事项" tabindex="0"><table><thead><tr>'
                     '<th scope="col">负责人</th><th scope="col">具体任务</th><th scope="col">完成时间</th><th scope="col">状态</th>'
                     '</tr></thead><tbody>')
        markdown+=['| 负责人 | 具体任务 | 完成时间 | 状态 |','|---|---|---|---|']
        for item in actions:
            owner=clean(item.get('owner'))
            if item.get('name_review_required'):owner='姓名待确认（转写：'+owner+'）'
            # Reversible legacy display repair, only for a literal task quote
            # that is still present in this exact record's source.
            quote=item.get('task_quote','')
            if quote and quote in context.get('source',''):
                from minutes_deadlines import restore
                item=restore(item)
            deadline=clean(item.get('deadline'))
            if item.get('time_constraint'):deadline+='（'+str(item['time_constraint'])+'）'
            task=clean(item.get('task'))
            status=clean(item.get('status'),'未说明')
            reading=item.get('task_reading') or {}
            details=[(label,reading[key]) for key,label in TASK_LABELS.items() if reading.get(key)]
            task_html=e(task)
            task_md=task.replace('|','\\|').replace('\n',' ')
            if details:
                task_html='<br>'.join('<strong>'+label+'</strong>：'+e(value) for label,value in details)
                task_md='<br>'.join(f'**{label}**：'+escape(value,quote=False).replace('|','\\|').replace('\n',' ')
                                    for label,value in details)
            parts.append('<tr><td>'+e(owner)+'</td><td>'+task_html+'</td><td>'+e(deadline)+'</td><td>'+e(status)+'</td></tr>')
            values=[owner.replace('|','\\|'),task_md,deadline.replace('|','\\|'),status.replace('|','\\|')]
            markdown.append('| '+' | '.join(value.replace('\n',' ') for value in values)+' |')
        parts.append('</tbody></table></div>')
    else:parts.append(empty('未提取到明确安排的会后任务。'));markdown.append('未提取到明确安排的会后任务。')
    parts.append('<div class="detail-seek-message" data-seek-message role="status" aria-live="polite"></div><pre data-copy-text hidden>'+e('\n'.join(markdown))+'</pre></div>')
    return ''.join(parts),'\n'.join(markdown)

def report_html(context,minutes):
    if not context and not str(minutes or '').strip():
        return ('<div class="meeting-detail-scope"><style>'+CSS+'</style>'
            '<div class="huiji-empty-report" role="status">'
            '<svg viewBox="0 0 40 40" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">'
            '<rect x="10" y="5" width="23" height="30" rx="3"/>'
            '<path d="M7 12h6M7 20h6M7 28h6M18 14h9M18 20h9M18 26h6"/></svg>'
            '<h3>纪要将在这里呈现</h3>'
            '<p>选择已有会议，或导入一段录音，查看文字与纪要。新生成的纪要会自动保存在会议记录中。</p>'
            '</div></div>')
    return report_parts(context,minutes)[0]
def report_markdown(context,minutes):return report_parts(context,minutes)[1]

ALL_SPEAKERS='all'

def speaker_key(row):
    # Names may span several ASR segment IDs. Unknown IDs remain separate.
    return ('name:'+row['name']) if row.get('name') else ('speaker:'+row['speaker'])

def speaker_choices(context):
    counts={};labels={}
    for row in (context or {}).get('turns',[]):
        key=speaker_key(row)
        counts[key]=counts.get(key,0)+1
        labels[key]=row['name'] if row.get('name') else '未确认 · '+row['speaker']
    return [('全部发言人',ALL_SPEAKERS)]+[(labels[key]+'（'+str(count)+'条）',key) for key,count in counts.items()]

def speaker_update(context):
    import gradio as gr
    return gr.update(choices=speaker_choices(context),value=ALL_SPEAKERS)

def transcript_html(context,page=1,speaker=ALL_SPEAKERS):
    context=context or {};all_turns=context.get('turns',[])
    filtered=bool(speaker and speaker!=ALL_SPEAKERS)
    turns=[row for row in all_turns if speaker_key(row)==speaker] if filtered else all_turns
    pages=max(1,(len(turns)+PAGE_SIZE-1)//PAGE_SIZE)
    try:page=max(1,min(pages,int(page or 1)))
    except (TypeError,ValueError,OverflowError):page=1
    copy_label='复制该发言人全部记录' if filtered else '复制全文'
    parts=['<div class="meeting-detail-scope"><style>'+CSS+'</style><div class="detail-toolbar"><strong>ASR 原始文字记录</strong><button type="button" class="detail-copy" data-detail-copy>'+copy_label+'</button></div>',empty('以下文字直接读取首次保存的识别片段，按录音时间排序。姓名修正只改变姓名标记，不改变原始文字；人工修订稿单独保留。')]
    count_text=('筛选结果 '+str(len(turns))+' 条 / 全部 '+str(len(all_turns))+' 条') if filtered else '共 '+str(len(turns))+' 条'
    parts.append('<div class="asr-count">'+count_text+' · 第 '+str(page)+'/'+str(pages)+' 页 · 每页最多 '+str(PAGE_SIZE)+' 条</div><div class="asr-turns">')
    for row in turns[(page-1)*PAGE_SIZE:page*PAGE_SIZE]:
        person=row['name'] or row['speaker'];avatar=person[:1] if row['name'] else '人'
        original_note=('<details><summary>已按词汇规则校正 · 查看原始识别</summary><p class="asr-text">'+e(row['raw_recognized_text'])+'</p></details>') if row.get('raw_recognized_text') else ''
        parts.append('<article class="asr-turn"><div class="asr-avatar" style="background:'+row['color']+'">'+e(avatar)+'</div><div class="asr-body"><div class="asr-heading"><strong style="color:'+row['color']+'">'+e(person)+'</strong>'+seek(row['start'])+'<span class="asr-tag">'+e(row['speaker'])+(' · 至 '+e(stamp(row['end'])) if timed(row['end']) else '')+'</span></div><p class="asr-text">'+e(row['text'])+'</p>'+original_note+'</div></article>')
    if not turns:parts.append(empty('没有该发言人的文字记录，请选择其他发言人或全部发言人。' if filtered else '这条记录未保存可读取的ASR原始片段。不会用修订稿冒充原文，也不会为此重新调用ASR；已有修订稿仍可在下方展开查看。'))
    text='\n'.join('['+stamp(row['start'])+'] '+(row['name'] or row['speaker'])+'：'+row['text'] for row in turns)
    parts.append('</div><div class="detail-seek-message" data-seek-message role="status" aria-live="polite"></div><pre data-copy-text hidden>'+e(text)+'</pre></div>')
    return ''.join(parts),page

def build_report(gr,context,minutes,audio_id,elem_id):
    view=gr.HTML(report_html({},''),elem_id=elem_id,js_on_load=script(audio_id),apply_default_css=False)
    minutes.input(report_html,[context,minutes],[view],queue=False,trigger_mode='always_last',api_name=False)
    return view

def build_transcript(gr,context,audio_id,elem_id):
    speaker=gr.Dropdown(choices=speaker_choices({}),value=ALL_SPEAKERS,label='查看发言人',interactive=True,allow_custom_value=False,elem_id=elem_id+'-speaker')
    with gr.Row():
        previous=gr.Button('上一页',size='sm');page=gr.Number(value=1,precision=0,minimum=1,label='文字记录页码');following=gr.Button('下一页',size='sm')
    view=gr.HTML(transcript_html({})[0],elem_id=elem_id,js_on_load=script(audio_id),apply_default_css=False)
    # Loading callbacks update choices and text together, without a State.change hop.
    speaker.input(lambda data,who:transcript_html(data,1,who),[context,speaker],[view,page],queue=False,trigger_mode='always_last',api_name=False)
    page.input(transcript_html,[context,page,speaker],[view,page],queue=False,trigger_mode='always_last',api_name=False)
    previous.click(lambda data,n,who:transcript_html(data,(n or 1)-1,who),[context,page,speaker],[view,page],queue=False,api_name=False)
    following.click(lambda data,n,who:transcript_html(data,(n or 1)+1,who),[context,page,speaker],[view,page],queue=False,api_name=False)
    return view,page,speaker

def build_seek(gr,audio,audio_id):
    gr.HTML('<style>.detail-seek-bridge{display:none!important}</style>')
    position=gr.Number(value=0,minimum=0,label='录音定位',elem_id=audio_id+'-seek-bridge',elem_classes=['detail-seek-bridge'])
    def update(value):
        if not timed(value):return gr.skip()
        return gr.update(playback_position=float(value))
    position.input(update,[position],[audio],queue=False,api_name=False)
    return position
