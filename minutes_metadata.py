"""Source-bound meeting information; no network, clock, or model calls."""
import re

FIELDS=('会议主题','会议时间','参会人员','记录人员')
HEADERS=set(FIELDS)|{'记录人','会议地点','会议名称','会议标题','会议摘要','会议讨论内容','会议决议','待办事项','待确认事项','议题','项目进展','任务安排','录音时间','主持人','记录员','参会者','嘉宾','用户','讲话人','协商结论','附带决议'}
UNKNOWN=re.compile(r'未明确|未确认|未知|匿名|不详|待确认|分段|说话人|发言人|speaker|\bS\d+\b',re.I)
MISSING={'','未明确','未说明','未提供','未知','无','不详','N/A'}
INSTRUCTIONS='''同时提取meeting_info：topic根据全文主要议题归纳简洁主题，不要求原文单列标题，topic_refs引用支撑主题的行号。meeting_time只摘录本场明确提供的日期或时间，time_quote原样复制依据，time_refs引用该句；不能把下次会议或任务期限当本场时间，只有周五、下周一等无法确定本场日期的表达时填未明确。recorder只在原文明说谁负责会议记录时填写，recorder_quote原样复制依据并给recorder_refs；未知则填未明确、空依据和空数组。参会人员由软件从全文实际发言标签提取，不能把仅被提及的人当参会者。时间与记录人员未知不影响归纳主题。meeting_summary用一段完整文字概括全场核心主题、主要问题、最终结论和后续安排，所有事实由summary_refs支持，不虚构没有形成的结论。meeting_type按实际内容归纳简洁类型，type_refs给依据；依据不足填未明确，不从短问候猜测误触或个人反思。只输出当前schema要求的字段。'''


def schema(row_count):
    refs=dict(type='array',items=dict(type='integer',minimum=1,maximum=row_count),maxItems=8)
    props=dict(topic=dict(type='string',maxLength=32),topic_refs=refs,
               meeting_time=dict(type='string',maxLength=80),time_quote=dict(type='string',maxLength=200),time_refs=refs,
               recorder=dict(type='string',maxLength=80),recorder_quote=dict(type='string',maxLength=200),recorder_refs=refs,
               meeting_summary=dict(type='string',maxLength=500),summary_refs=refs,meeting_type=dict(type='string',maxLength=24),type_refs=refs)
    return dict(type='object',properties=props,required=list(props),additionalProperties=False)


def source_lines(source):
    return [line.strip() for line in source.strip().splitlines() if line.strip()]


def speaker_line(line):
    # Timestamp prefixes are display annotations, not part of a person's name.
    line=re.sub(r'^\s*(?:\[\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\]|\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)\s*','',line)
    match=re.match(r'^([^:：\n]{1,80})[:：]\s*(.+)$',line)
    if not match:return '',line
    name=match[1].strip()
    if name in HEADERS or UNKNOWN.search(name):return '',match[2]
    # Named speaker labels only; do not mine names out of the utterance itself.
    if not re.fullmatch(r'[\u4e00-\u9fff·]{2,20}|[A-Za-zÀ-ž][A-Za-zÀ-ž .\-]{0,59}',name):return '',match[2]
    return name,match[2].strip()


def spoken_names(source):
    return list(dict.fromkeys(name for line in source_lines(source) for name,text in [speaker_line(line)] if name and text))


def time_value(value):
    if value in MISSING:return False
    calendar=re.search(r'\d{4}[-年/.]\d{1,2}(?:[-月/.]\d{1,2}日?)?|\d{1,2}月\d{1,2}[日号]',value)
    if re.search(r'下次|下一次|下场|下周|本周|周[一二三四五六日天]|星期|明天|后天|昨天|今天',value) and not calendar:return False
    return bool(calendar or re.search(r'\d{1,2}[:：]\d{2}|[零一二三四五六七八九十两\d]{1,3}(?:点|时)(?:[零一二三四五六七八九十\d]{1,3}分)?',value))


def labelled_values(source):
    values={key:[] for key in FIELDS}
    for line in source_lines(source):
        match=re.fullmatch(r'(会议主题|会议时间|参会人员|记录人员|记录人)\s*[:：]\s*(.*?)\s*',line)
        if match:
            key='记录人员' if match[1]=='记录人' else match[1];value=match[2].strip()
            if value not in MISSING and value not in values[key]:values[key].append(value)
    return values


def metadata_items(source,payload):
    """Validate literal evidence first; semantic candidates still need the audit."""
    if not isinstance(payload,dict):return []
    lines=source_lines(source);items=[]
    for field,value_key,refs_key,quote_key in [
        ('会议主题','topic','topic_refs',None),('会议时间','meeting_time','time_refs','time_quote'),('记录人员','recorder','recorder_refs','recorder_quote'),
        ('会议总结','meeting_summary','summary_refs',None),('会议类型','meeting_type','type_refs',None)]:
        value=payload.get(value_key);refs=payload.get(refs_key)
        if not isinstance(value,str) or value.strip() in MISSING:continue
        value=value.strip()
        if '\n' in value or '\r' in value or len(value)>({'会议主题':32,'会议总结':500,'会议类型':24}.get(field,80)):continue
        if not isinstance(refs,list) or not 1<=len(refs)<=8 or any(type(i) is not int or not 1<=i<=len(lines) for i in refs):continue
        refs=sorted(set(refs));quote=payload.get(quote_key,'') if quote_key else ''
        if quote_key and (not isinstance(quote,str) or not quote or not any(quote in lines[i-1] for i in refs)):continue
        if field=='会议时间':
            if not time_value(value) or value not in quote or re.search(r'下次|下一次|下场|后续会议|另约|下周|明天|后天',quote):continue
        if field=='记录人员':
            if UNKNOWN.search(value) or not re.search(r'记录|纪要',quote):continue
            names=[name.strip() for name in re.split(r'[、，,；;]',value)]
            if not all(name and (name in quote or any(speaker_line(lines[i-1])[0]==name and quote in lines[i-1] and re.search(r'我.{0,8}(?:记录|纪要)',quote) for i in refs)) for name in names):continue
        prefixes={'会议主题':'根据整场实际讨论归纳的主题：','会议时间':'本场会议明确提供的时间：','记录人员':'本场会议明确指定的记录人员：','会议总结':'','会议类型':'根据实际讨论归纳的内容类型：'}
        text=prefixes[field]+value
        items.append(dict(title=field,text=text,value=value,metadata_field=field,refs=refs,quality_source_refs=refs,
                          evidence=[lines[i-1] for i in refs],quote=quote,audit_id='meeting_info_'+value_key))
    return items


def basic_info(source,accepted=(),sections=None):
    info={key:'未明确' for key in FIELDS};labelled=labelled_values(source)
    for key in ['会议主题','会议时间','记录人员']:
        values=labelled[key]
        if len(values)>1:info[key]='未明确（原始材料存在多处不同填写）'
        elif len(values)==1 and (key!='会议时间' or time_value(values[0])) and (key!='记录人员' or not UNKNOWN.search(values[0])):info[key]=values[0]
    # A supplied roster can include absent people; only actual named turns count.
    names=spoken_names(source)
    info['参会人员']='、'.join(names) if names else '未明确'
    for item in accepted:
        key=item.get('metadata_field')
        if key in info and info[key]=='未明确':info[key]=item['value']
    if info['会议主题']=='未明确' and sections:
        # This fallback uses only retained, audited discussion headings, never
        # headings from rejected candidates or a fabricated generic topic.
        titles=[]
        for item in sections.get('discussion_items',[]):
            name=str(item.get('title','')).strip(' #*：:。')
            if name and name not in {'讨论内容','会议安排','事项','已完成工作'} and name not in titles:
                if len('与'.join(titles+[name]))<=32:titles.append(name)
        if titles:info['会议主题']='与'.join(titles)
    return info


def refresh_info(sections,source):
    sections['basic_info']=basic_info(source,sections.get('meeting_info_items',[]),sections)
    for field,key in [('会议总结','meeting_summary'),('会议类型','meeting_type')]:
        sections[key]=next((item['value'] for item in sections.get('meeting_info_items',[]) if item.get('metadata_field')==field),'')
    return sections['basic_info']
