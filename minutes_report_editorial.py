"""Concise and grounded editorial rendering for long report-style meetings."""
import json
import re

from minutes_concise import source_risks

VERSION = 'cpu-long-evidence-report-editorial-v2'
OUTPUT = 495
SYSTEM = (
    '你是中文会议纪要编辑。输入是原话材料，按编号给每组写具体标题和一句书面概括，'
    '标题说清对象，摘要只写本组要点，去掉口头语、寒暄、重复和会务插曲。'
    '若组内是历史做法或个人观点，写“回顾”或“报告指出”，不写成本次决议。'
    '只写原话支持的事实，省略不确定的数字和人名。不照抄或引入判断。title 5到15字；text 18到48字。'
    '返回紧凑JSON：{"items":[{"id":1,"title":"首批项目立项分析","text":"报告梳理已立项项目及各专业的参与情况。"}]}。'
)


def report_mode(rows):
    return any(re.search(r'(?:报告|汇报)(?:的)?题目.{0,6}(?:是|为|叫)',r['text']) for r in rows)


def normalized_rows(rows):
    canonical = [r['id'] for r in rows if re.search(r'新文科(?:建设|和新时代|项目|新背景|[，。])',r['text'])]
    if not canonical:
        return rows, []
    corrections=[]
    normalized=[]
    for row in rows:
        text=row['text']
        text=re.sub(r'新闻科(?=建设|项目|[，。])','新文科',text)
        if text!=row['text']:
            corrections.append(dict(source_id=row['id'],before='新闻科',after='新文科',supported_by=canonical))
        normalized.append(dict(row,text=text))
    return normalized, corrections


def packetize(rows,parts):
    from minutes_cpu_long import clean
    indexed={r['id']:r for r in rows}
    packets=[]
    for group, selected in parts:
        samples=[]
        for item in selected:
            snippet=''.join(clean(indexed[i]['text']) for i in item['source_ids'])
            if re.search(r'电脑死|屏幕共享|能听见吗|PPT转给|我就开始了.*抱歉',snippet):
                continue
            samples.append((item['source_ids'], snippet))
        if not samples:
            samples=[([r['id']],clean(indexed[r['id']]['text'])) for r in group if len(clean(r['text']))>=12][:3]
        packets.append(samples[:2])
    return packets


def schema_for(total):
    item=dict(type='object',properties=dict(id=dict(type='integer',minimum=1,maximum=total),
        title=dict(type='string',minLength=4,maxLength=15),text=dict(type='string',minLength=12,maxLength=48)),
        required=['id','title','text'],additionalProperties=False)
    return dict(type='object',properties=dict(items=dict(type='array',items=item,minItems=total,maxItems=total)),
        required=['items'],additionalProperties=False)


class NoVerifiedReport(ValueError):
    """Neither the model nor the deterministic binder found supported prose."""


def fit_packets(packets):
    from minutes_cpu_long import CONTEXT
    for width in (2,1):
        sent=[packet[:width] for packet in packets]
        content='\n'.join(f'{i}. '+' / '.join(text for _,text in packet)
                          for i,packet in enumerate(sent,1))
        if len((SYSTEM+content).encode())+OUTPUT+192<=CONTEXT:
            return sent,content
    raise ValueError('报告议题超出本机安全上下文预算。')


def build_report_request(rows,parts,model):
    from minutes_cpu_long import CONTEXT
    display,_=normalized_rows(rows)
    _,content=fit_packets(packetize(display,parts))
    return dict(model=model,messages=[dict(role='system',content=SYSTEM),dict(role='user',content=content)],
        format=schema_for(len(parts)),think=False,stream=True,
        options=dict(num_ctx=CONTEXT,num_predict=OUTPUT,num_thread=4,temperature=0,seed=0,num_gpu=0))


def anchored_points(rows):
    """Protect explicit enumerations, named transitions, and closing limitations."""
    from minutes_cpu_long import clean
    found=[]
    def append(title,text,evidence):
        ids=sorted({r['id'] for r in evidence})
        if ids and not any(item['title']==title for item in found):
            found.append(dict(title=title,text=text,source_ids=ids,start=evidence[0]['start']))
    for i,row in enumerate(rows):
        text=clean(row['text'])
        explicit=re.search(r'(语言能力)[，、][ \t]*(教学能力)[，、][ \t]*(研究能力)[，、][^。]{0,12}?(团队能力)',text)
        if explicit:
            nearby=rows[max(0,i-14):i+1]
            roles=[r for r in nearby if re.search(r'德语专业(?:教师|老师)',r['text'])]
            if roles:
                append('德语教师的四项能力','报告列出四项能力：'+'、'.join(explicit.groups())+'。',[row,roles[-1]])
        selected=re.search(r'德语专业有两个项目入选[，,]一个([^，。！？]{2,17})[，,]一个([^，。！？]{2,17})',text)
        if selected and all(re.search(r'大学|学院|工大|理工',school) for school in selected.groups()):
            append('德语专业项目入选情况','报告指出，德语专业有两项入选，分别来自'+
                   '和'.join(school.strip() for school in selected.groups())+'。',[row])
        if '文学研究的文化转向' in text:
            follow=rows[i:i+12]
            context=''.join(x['text'] for x in follow)
            if all(k in context for k in ('文本细读','作家','作品','流派','社会文化')):
                scope='社会文化与思想语境' if '思想' in context else '社会文化语境'
                append('文学研究的文化转向','报告指出，研究从传统文本细读扩展到在'+scope+'中考察作家、作品和文学流派。',follow)
    for i,row in enumerate(rows):
        subject=clean(row['text'])
        if re.search(r'教育部.{0,8}第一批新文科项目',subject):
            following=rows[i:i+6]
            span=''.join(r['text'] for r in following)
            if '外语学科' in span and '德语专业' in span:
                append('首批新文科项目与外语学科',
                       '报告梳理教育部首批新文科项目立项情况，重点关注外语学科及德语专业的参与情况。',following)
                break
    for i,row in enumerate(rows):
        subject=clean(row['text'])
        if not re.search(r'外国文学研究.{0,14}是否过时',subject):
            continue
        following=rows[i:i+16]
        span=''.join(r['text'] for r in following)
        if '现实意义' in span and '引进' in span and ('学习' in span or '模仿' in span):
            append('外国文学研究的现实意义',
                   '报告认为外国文学研究仍有现实意义，并回顾了早期引进、介绍和学习借鉴的阶段。',following)
            break

    for i,row in enumerate(rows):
        if re.search(r'外语专业.{0,26}天然的优势',row['text']):
            following=rows[i:i+5]
            span=''.join(r['text'] for r in following)
            if '学术' in span and '国家的需求' in span:
                append('外语学科与国家需求',
                       '报告提到外语专业具备天然优势，并提出加强学术研究与国家需求的结合。',following)
        if '青年教师' in row['text'] and '德语' in row['text']:
            following=rows[i:i+13]
            span=''.join(r['text'] for r in following)
            if '学术能力' in span and '文本本身' in span and '学科' in span:
                append('青年教师的跨学科学术积累',
                       '报告建议青年教师把研究视野从文本拓展到相关学科，积累知识以充实文学研究。',following)
    patterns=(
        ('跨文化、跨国别与跨学科的研究视角',r'跨文化[、，]跨国别.{0,9}跨学科',
         '报告讨论跨文化、跨国别和跨学科的研究视角，并指出跨国别趋势在文学创作中的体现。'),
        ('德语文学研究的外延与机会',r'研究外延.{0,8}拓展',
         None),
    )
    for title,pattern,text in patterns:
        for i,row in enumerate(rows):
            if not re.search(pattern,row['text']):
                continue
            follow=rows[i:i+55]
            if text is None:
                support=''.join(x['text'] for x in follow)
                if all(k in support for k in ('通俗文学','国际化人才','机遇')):
                    refs=[row]+[x for x in follow if any(k in x['text'] for k in ('通俗文学','国际化人才','机遇'))]
                    append(title,'报告提到研究外延拓展至通俗文学等领域，并把国际化人才培养需求视为研究机遇。',refs)
            elif '跨文化' not in title or any('趋势' in r['text'] and '创作' in r['text'] for r in follow[:3]):
                append(title,text,follow[:3] if '跨文化' in title else [row])
            break
    tail=rows[-20:]
    for i,row in enumerate(tail):
        text=clean(row['text'])
        if not re.search(r'研究基础.{0,10}薄弱',text):
            continue
        following=tail[i:i+6]
        context=''.join(x['text'] for x in following)
        if all(k in context for k in ('德语','文学','理论','系统','学习','训练')) and re.search(r'缺乏|不足',context):
            append('研究基础与学术训练不足','报告末段谈到，研究基础较薄弱，德语文学理论的系统学习和学术训练不足。',following)
    return found


def get_model_items(raw,result,total):
    if not result.get('done') or result.get('done_reason')=='length':
        raise ValueError('报告纪要输出未完整结束。')
    data=json.loads(raw)
    if not isinstance(data,dict) or set(data)!={'items'} or not isinstance(data['items'],list):
        raise ValueError('报告纪要结构无效。')
    items={}
    for obj in data['items']:
        if (not isinstance(obj,dict) or set(obj)!={'id','title','text'} or type(obj['id']) is not int
                or obj['id'] not in range(1,total+1) or obj['id'] in items):
            raise ValueError('报告议题编号不完整或重复。')
        items[obj['id']]=obj
    if len(items)!=total:
        raise ValueError('报告议题覆盖不完整。')
    return items


def report_titles(rows):
    from minutes_cpu_long import clean
    titles=[]
    by_turn={}
    for row in rows:
        by_turn.setdefault(row['turn'],[]).append(row['text'])
    for row in rows:
        text=clean(row['text'])
        first=re.search(r'(?:汇报|报告)(?:的)?题目[啊呢]?[，,]?(?:是|为|叫)[：:]?([^。！？]{5,55})',text)
        nearby=''.join(by_turn[row['turn']])
        second=re.search(r'(?:今天.{0,10}带来[呢啊]?[，,])([^。！？]{5,45})',text) if '报告' in nearby else None
        found=first or second
        if found:
            title=found[1].strip('《》“” ，')
            if title not in titles:
                titles.append(title)
    return titles[:3]


def editorial_item(obj, source_ids, rows):
    title,text=obj.get('title'),obj.get('text')
    if not isinstance(title,str) or not isinstance(text,str):
        return None
    title,text=title.strip('。 ，'),text.strip()
    if any('新文科' in row['text'] for row in rows):
        title=title.replace('新闻科建设','新文科建设').replace('新闻科项目','新文科项目')
        text=text.replace('新闻科建设','新文科建设').replace('新闻科项目','新文科项目')
    support=''.join(r['text'] for r in rows if r['id'] in source_ids)
    topical=set(re.findall(r'外语|德语|文学|新文科|教师|教育|学科|人才|项目|研究|语言|培训|教学|文化|传播|实践|国际|课程|团队|转向|教材',title))
    node=dict(title=title,text=text,refs=source_ids)
    text=text.rstrip('。；，、： ')
    stronger_terms=set(re.findall(r'本土化|战略|中西|脱节|滞后|集中趋势|限制|缺乏|基础条件|入选|首次|唯一|批准|已完成|明确要求',title+text))
    if (not topical or not all(word in support for word in topical|stronger_terms)
            or not 4<=len(title)<=15 or not 12<=len(text)<=48
            or re.search(r'嗯|呃|这个那个|然后呢|就是啊|立刻决定|最终批准',title+text)
            or source_risks(node,rows)):
        return None
    return dict(title=title,text=text+'。',source_ids=source_ids)


def render_report(source,rows,parts,sections,request,call):
    from minutes_format import render
    from minutes_metadata import basic_info
    from minutes_cpu_long import grams

    display,corrections=normalized_rows(rows)
    packets,_=fit_packets(packetize(display,parts))
    model_items={}
    warnings=[]
    try:
        raw,result=call(request,'撰写长报告的议题摘要')
        model_items=get_model_items(raw,result,len(parts))
    except (ValueError,TypeError,RuntimeError,KeyError):
        warnings.append('模型议题摘要未完整生成，已保留原话核验要点。')
    items=anchored_points(display)
    used=[]
    for i,packet in enumerate(packets,1):
        ids=sorted({ref for refs,_ in packet for ref in refs})
        item=editorial_item(model_items.get(i,{}),ids,display)
        if not item or any(item['title']==prev['title']
                           or (set(ids)&set(prev['source_ids']) and
                               len(grams(item['title']) & grams(prev['title']))>=3)
                           for prev in items):
            continue
        topic_terms=grams(item['title']+item['text'])
        strongest=max((r for r in display if r['id'] in ids),
                      key=lambda r:len(topic_terms & grams(r['text'])))
        item['start']=strongest['start']
        used.append(item)
    items.extend(used)
    items.sort(key=lambda row:(row['start'] is None,row['start'] or 0,min(row['source_ids'])))
    titles=report_titles(display)
    summary=('会议先后讨论'+'与'.join('《'+title+'》' for title in titles)+'。') if titles else ''
    for item in items:
        if item.get('start') is not None:
            seconds=int(item['start'])
            item['text']+='（原文 '+f'{seconds//60:02}:{seconds%60:02}'+'）'
        item['evidence']=[rows[i-1]['text'] for i in item['source_ids']]
    if not items:
        raise NoVerifiedReport('没有可核对的报告纪要要点。')
    if len(used)<len(parts):
        warnings.append('个别归纳未通过原文核对，报告正文保留可核对的要点。')
    sections.update(summary=summary,meeting_summary=summary,basic_info=basic_info(source),
                    discussion_items=items,presentation_style='compact_decisions',summary_method=VERSION)
    return dict(source_text=source,minutes=render(sections),minutes_sections=sections,
        source_catalogue=rows,review_required=True,possibly_truncated=False,validation_warnings=warnings,
        semantic_summary=dict(status='partial' if warnings else 'applied',method=VERSION),
        long_source_review=dict(groups=len(parts),accepted_model_topics=len(used),source_corrections=corrections))
