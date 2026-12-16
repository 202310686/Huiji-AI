"""User-specified minutes layout; no inference or model calls in this module."""
import re

VERSION='intelligent-summary-editorial-20261105'
FIELDS=('会议主题','会议时间','参会人员','记录人员')
ALIASES={'会议主题':'会议主题','会议时间':'会议时间','参会人员':'参会人员','记录人员':'记录人员','记录人':'记录人员'}
DEFERRED=re.compile(r'暂缓|暂不|暂时不|先不(?:做|开发|纳入|启用)|不纳入|不再(?:开发|执行)|暂停(?:开发|执行)|否决|本(?:期|阶段)不做|当前阶段不做')

def basic_info(source):
    from minutes_metadata import basic_info as source_info
    return source_info(source)

def line(value,default='未明确'):
    text=str(value or '').strip()
    return re.sub(r'[\r\n]+',' ',text) if text else default

def cell(value,default='未明确'):
    return line(value,default).replace('|','\\|')

def title(value):
    return line(value,'事项').replace('*','').replace('#','')

def unique(items,fields):
    seen=set();result=[]
    for item in items:
        key=tuple(re.sub(r'\s+','',str(item.get(k,''))) for k in fields)
        if key in seen:continue
        seen.add(key);result.append(item)
    return result

def deferred(item):
    category=item.get('decision_category')
    if category in ['confirmed','deferred']:return category=='deferred'
    # Compatibility for literal exclusions and previously saved structured items.
    # Do not classify from a broad quote containing unrelated negative opinions.
    return bool(DEFERRED.search(item.get('title','')+'；'+item.get('text','')))

def render(sections):
    # Text-only workers do not know the actual capture times or audio timestamps.
    # The detail reader supplements this same format using the saved recording.
    from meeting_detail import report_markdown
    info=sections.get('basic_info') or {}
    names=[name for name in str(info.get('参会人员','')).split('、') if name and name!='未明确']
    context=dict(saved_minutes='structured',sections=sections,turns=[],recording=dict(start='未明确',end='未明确',duration=None,people=('已识别 '+str(len(names))+' 人（按发言标签，姓名待核对）') if names else '未明确'))
    return report_markdown(context,'structured')
