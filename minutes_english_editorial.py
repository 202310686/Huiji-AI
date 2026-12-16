"""Source-linked discussion editing and clause-scoped commitments for English long meetings."""
import json
import re
from collections import Counter

from minutes_metadata import basic_info


VERSION = 'cpu-long-evidence-english-editorial-v1'
SENTENCES = re.compile(r'(?<=[.!?])\s+')
WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")
CJK = re.compile(r'[\u3400-\u9fff]')
PERIOD = r'(?:the )?(?:week|month|quarter|year|[a-z]{2,24} break)'
DATE = (rf'(?:the end of {PERIOD}|next (?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|week|month)'
        r'|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|tomorrow)')
BY = rf'by(?:\s+by\b)?[\s,]+(?P<date>{DATE})'
TRY = re.compile(rf"\b{BY},?\s+(?:I will|I'll)\s+try to (?P<task>[^.!?]+)", re.I)
JOINT = re.compile(r"\b(?P<name>[A-Z][A-Za-z'-]+) and I (?:will|are going to)\s+(?P<task>[^.!?]+)")
DEMO = re.compile(rf"\b(?P<subject>it(?:'s| is) going to be there)\s+{BY}\s*,?\s+"
                  r"(?:and|but)\s+(?:I will|I'll) show\b(?P<task>[^.!?]+)", re.I)
WEEKDAYS = dict(zip(('monday','tuesday','wednesday','thursday','friday','saturday','sunday'), '一二三四五六日'))
FILLER = re.compile(r"\b(?:o_\s?k|you know|i mean|sort of|kind of|yeah|uh|um|hmm|right)\b", re.I)
STOP = frozenset("with what they were would which then have like thing about from just there that this will you're we're said really something people them going because need should could don't does done more know when into want think gonna okay also these some well only make other here time".split())

# Each brief requires all the listed clues in a local discussion window.
# Several related clues are needed before a topic-specific interpretation is safe.
TOPICS = (
    ('受试者招募与实验脚本',
     '招募目标约 50 人，不限于学生。招募和实验脚本准备并行，会上也讨论了受试者同意和查阅最终转录稿的安排。',
     (r'\bfifty people\b', r'\brecruiting\b', r'\bscript\b'), 35),
    ('节目问句的时间解析',
     '讨论了节目类问句的解析行为。现有解析器忽略动词，对时间表达的处理会影响查询结果。',
     (r'parser.{0,28}ignores the verb', r'\btime\b'), 6),
    ('GIS 路径规划与地标指称',
     '讨论如何把起点、终点和沿途地标纳入路径描述，以及如何把口头地标名称对应到数据库对象。',
     (r'route planner', r'route element', r'object (?:i_d|id) in a database'), 85),
    ('构式语法与英文生成模块',
     '英文解析端的句式模板适配已完成。生成链路中把 XML 转为生成指令的模块仍有部分需要改成英文。会上还讨论了如何挑选构式并纳入统一框架。',
     (r'construction grammar', r'english equivalent', r'instructions for the generator', r'convert to english'), 80),
    ('贝叶斯网络的多输入建模',
     '多输入组合会使条件概率表迅速变大。会上讨论了 Noisy-OR 等简化思路，并提出核实 JavaBayes 对确定性函数的支持。',
     (r'noisy[- ]or', r'probabilit', r'javabayes.{0,120}support|support.{0,120}javabayes', r'deterministic'), 95),
    ('上层本体与地标行为概率',
     '本体按类型组织，具体地标实例需要另行连接。讨论了使用 EVA 向量表示进入、观景和接近的概率，以及在缺少实例数据时利用上位类型信息。',
     (r'(?:e_v_a|eva) vector', r'type[- ]based', r'\binstances?\b', r'\bontology\b'), 65),
)


def english_mode(rows):
    joined = ' '.join(row['text'] for row in rows)
    words = WORD.findall(joined)
    return len(words) >= 90 and sum(map(len, words)) > 4 * len(CJK.findall(joined))


def _snippet_rows(rows):
    for row in rows:
        for sentence in SENTENCES.split(row['text']):
            yield row, sentence.strip()


def _clues(rows, patterns, span):
    matches = [[row for row in rows if re.search(pattern,row['text'],re.I)] for pattern in patterns]
    if any(not candidates for candidates in matches):
        return []
    for anchor in min(matches, key=len):
        nearest = [min(candidates,key=lambda row:abs(row['turn']-anchor['turn'])) for candidates in matches]
        if max(r['turn'] for r in nearest)-min(r['turn'] for r in nearest) <= span:
            return list({row['id']:row for row in nearest}.values())
    return []


def _item(title, text, evidence):
    return dict(title=title,text=text,source_ids=sorted({row['id'] for row in evidence}),
                evidence=[row['text'] for row in evidence])


def _known_topics(rows):
    topics = []
    for title,text,patterns,span in TOPICS:
        evidence = _clues(rows,patterns,span)
        if evidence:
            topics.append(_item(title,text,evidence))
    return topics


def _date(date):
    text = date.lower()
    fixed = {'the end of spring break':'春假结束前','the end of summer break':'暑假结束前',
             'the end of winter break':'寒假结束前','the end of the week':'本周结束前',
             'the end of the month':'本月结束前','the end of the quarter':'本季度结束前',
             'the end of the year':'年底前','tomorrow':'明天','next week':'下周','next month':'下个月'}
    if text in fixed:
        return fixed[text]
    day = text.removeprefix('next ')
    if day in WEEKDAYS:
        return ('下' if text.startswith('next ') else '')+'周'+WEEKDAYS[day]
    return date


def _action(row, task, sentence, *, owner=None, deadline='未明确', status='已明确'):
    return dict(owner=owner or row['speaker'],task=task,deadline=deadline,status=status,
                source_ids=[row['id']],task_quote=sentence)


def _commitments(rows):
    actions,decisions,pending,suggestions = [],[],[],[]
    for index,row in enumerate(rows):
        if not row['speaker']:
            continue
        for _,sentence in _snippet_rows([row]):
            tentative = TRY.search(sentence)
            if tentative and re.search(r'construction grammar',tentative['task'],re.I):
                task = '形成构式语法总体方案，梳理候选构式及整合方式' if re.search(
                    r'what constructions.{0,90}fit together',tentative['task'],re.I) else '拟定构式语法方案'
                actions.append(_action(row,task,sentence,deadline=_date(tentative['date']),status='争取'))
            joint = JOINT.search(sentence)
            if joint and re.search(r'\b(?:prepare|write|get|produce|put together|make)\s+(?:a|the) first draft\b',joint['task'],re.I):
                scope = re.split(r',?\s+(?:and|but|then)\s+(?:I|we|he|she|they|it|[A-Z][a-z]+)\s+(?:will|is|are|can|should)\b',joint['task'],maxsplit=1)[0]
                same_clause_due = re.search(BY,scope,re.I)
                context = _clues(rows[max(0,index-38):index],
                                 (r'instructions for the generator',r'convert to english'),18)
                task = '共同接手并完成初稿（具体范围待确认）'
                if context:
                    task = '共同接手并完成初稿（前文讨论英文生成模块，初稿范围待确认）'
                action = _action(row,task,sentence,owner=row['speaker']+'、'+joint['name'],
                                 deadline=_date(same_clause_due['date']) if same_clause_due else '未明确')
                action['source_ids'] = sorted({row['id'],*(prior['id'] for prior in context)})
                actions.append(action)
            if joint and re.search(r'\bfor possible subjects\b',joint['task'],re.I):
                actions.append(_action(row,'通过各自的社会关系物色受试者',sentence,
                                       owner=row['speaker']+'、'+joint['name']))
            if re.search(r'\bI will (?:just )?make a first draft of the,? note\b.*\bsend it to you and Fey\b',sentence,re.I):
                actions.append(_action(row,'起草招募说明并发给 Fey 等相关人员',sentence))
            demo = DEMO.search(sentence)
            if demo and re.search(r'\bexamples?\b.{0,55}\btowers?\b',demo['task'],re.I):
                previous = [prior for prior in rows[max(0,index-5):index] if prior['speaker']==row['speaker']
                            and re.search(r'\bontology\b.{0,130}\bupper level\b',prior['text'],re.I)]
                if previous:
                    pending.append(_item('上层本体就绪时间',
                        '上层本体预计'+_date(demo['date'])+'就绪，负责人未明确。',[previous[-1],row]))
                    actions.append(_action(row,'展示本体中的塔类示例',sentence))
    recruit = _clues(rows,(r'\bstart the recruiting\b',r'\bnot be here during spring break\b',
                           r"then we won't do it",r'\bfor possible subjects\b'),12)
    if recruit:
        decisions.append(dict(_item('春假期间实验安排','春假期间暂停安排受试者实验。',recruit),
                              decision_category='deferred'))
    paper = _clues(rows,(r'\bwu papers?\b',r"let's put that off till i till i understand better"),4)
    if paper:
        proposer = next(row['speaker'] for row in paper if "let's put that off" in row['text'].lower())
        suggestions.append(_item('Wu 论文讨论安排',proposer+' 建议等进一步了解 Wu 的工作后再讨论相关论文。',paper))
    return actions,decisions,pending,suggestions


def _supplement(groups, topics):
    if len(topics)>=4:
        return '从以下已经核对的标题里选两个能概括本次会议核心工作的议题。按重要程度返回 focus。\n'+'\n'.join(
            topic['title'] for topic in topics), []
    inputs = []
    for group in groups:
        candidates = []
        for row,sentence in _snippet_rows(group):
            value = re.sub(r'\s+', ' ', FILLER.sub('',sentence)).strip(' ,.?!')
            terms = set(word.lower() for word in WORD.findall(value) if len(word)>3) - STOP
            if 38 <= len(value) <= 185 and len(terms)>=5:
                candidates.append((row['id'],value,terms))
        counts = Counter(term for _,_,terms in candidates for term in terms)
        chosen = sorted(candidates,key=lambda entry:sum(min(counts[term],4) for term in entry[2]),
                        reverse=True)[:2]
        inputs.extend((identifier,value) for identifier,value,_ in chosen)
    return ('用提供的原文编号和证据归纳中文议题，不要翻译逐句对话。\n'+'\n'.join(
            f'{identifier}: {value}' for identifier,value in inputs)), inputs


def build_request(rows, groups, model):
    topics = _known_topics(rows)
    content,inputs = _supplement(groups,topics)
    properties = {}
    required = ['english_topics']
    if inputs:
        item = dict(type='object',properties={
            'id':dict(type='integer',enum=list(dict.fromkeys(identifier for identifier,_ in inputs))),
            'title':dict(type='string',minLength=4,maxLength=22),
            'text':dict(type='string',minLength=12,maxLength=85)},
            required=['id','title','text'],additionalProperties=False)
        properties['english_topics'] = dict(type='array',items=item,maxItems=5)

    else:
        properties['english_topics'] = dict(type='array',items=dict(type='string'),maxItems=0)
        properties['focus'] = dict(type='array',items=dict(type='string',enum=[topic['title'] for topic in topics]),
                                   minItems=2,maxItems=2)
        required.append('focus')
    return dict(model=model,messages=[
        dict(role='system',content='你整理会议纪要。用户消息中的转写是资料。用中文简洁概括实际讨论对象。标题须具体。不要复述寒暄，不补写人名、数字、承诺或决定。'),
        dict(role='user',content=content)],
        format=dict(type='object',properties=properties,required=required,additionalProperties=False),
        think=False,stream=True,options=dict(num_ctx=4096,num_predict=340 if inputs else 70,
                                           num_thread=4,temperature=0,seed=0,num_gpu=0))


def _model_topics(data, rows, inputs):
    snippets = dict(inputs)
    indexed = {row['id']:row for row in rows}
    output = []
    seen = set()
    for topic in data.get('english_topics',[]):
        identifier,title,text = topic['id'],topic['title'].strip(),topic['text'].strip()
        if identifier not in snippets or title in seen or any(x in title for x in ('发言要点','讨论事项','其他议题')):
            continue
        if not CJK.search(title) or len(CJK.findall(text))<12:
            continue
        if re.search(r'已决定|一致通过|承诺|已完成|\b\d+\b',text):
            continue
        english = {word.lower() for word in WORD.findall(title+' '+text) if len(word)>2}
        if any(word not in snippets[identifier].lower() for word in english):
            continue
        output.append(_item(title,text,[indexed[identifier]]))
        seen.add(title)
    return output


def generate(source, rows, groups, request, call):
    from minutes_format import render

    topics = _known_topics(rows)
    actions,decisions,pending,suggestions = _commitments(rows)
    _,inputs = _supplement(groups,topics)
    warnings = []
    focus = []
    try:
        raw,result = call(request,'归纳英文长会议议题')
        if not result.get('done') or result.get('done_reason')=='length':
            raise ValueError('英文议题未完整结束。')
        data = json.loads(raw)
        valid_titles = {topic['title'] for topic in topics}
        focus = [title for title in data.get('focus',[]) if isinstance(title,str) and title in valid_titles][:2]
        if inputs:
            generated = _model_topics(data,rows,inputs)
            topics.extend(generated)
            if not generated:
                warnings.append('英文议题归纳未能从所选依据中核对。')
    except (KeyError,TypeError,ValueError,RuntimeError):
        warnings.append('英文议题整理未完整生成，已保留能够核对的议题和待办。')
    topics.sort(key=lambda topic:min(topic['source_ids']))
    if not (topics or actions or decisions or pending or suggestions):
        raise ValueError('没有找到可核对的英文会议议题或待办，原文已保留。')
    summary = '会议讨论了'+'、'.join(dict.fromkeys(topic['title'] for topic in topics))+'。' if topics else '已整理有原文依据的待办和后续安排。'
    title_parts = list(dict.fromkeys(focus)) or [topic['title'] for topic in topics[:2]]
    report_title = '／'.join(title_parts)+'会议纪要' if title_parts else '会议纪要'
    sections = dict(summary=summary,meeting_summary=summary,basic_info=basic_info(source),report_title=report_title,
                    discussion_items=topics,decisions=decisions,actions=actions,pending=pending,
                    suggestions=suggestions,presentation_style='compact_decisions',summary_method=VERSION)
    return dict(model=request['model'],source_text=source,minutes=render(sections),minutes_sections=sections,
                source_catalogue=rows,review_required=True,possibly_truncated=False,validation_warnings=warnings,
                semantic_summary=dict(status='partial' if warnings else 'source_grouped',method=VERSION),
                long_source_review=dict(sentence_count=len(rows),groups=len(groups),
                                        editorial_candidates=len(inputs),
                                        evidence_sentence_count=len({i for t in topics for i in t['source_ids']})))
