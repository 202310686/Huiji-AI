"""Bounded editorial organization over evidence selected from the full CPU transcript."""
import re

from minutes_concise import MODEL
from minutes_source_catalog import catalogue

CONTEXT = 8192
GROUPS = 7

NOISE = re.compile(r'<(?:sil|%|#|unk|-)>|&(?:嗯|呃)+&|[嗯呃唔]+',re.IGNORECASE)
DECISION = re.compile(r'决定|确定|确认|同意|通过|先按|暂缓|采用|取消|撤回|不再|保留')
WORK = re.compile(r'下季度|需求|上报|交付|提交|负责|核对|跟进|申请|试用|统计|测试|复测|预算|负责人|进度|排期')
MODAL = re.compile(r'是否|建议|提议|考虑|争取|希望|预计|估计|大概|可能|能不能|可不可以|或者|例[如子]|比方|比如')
CONDITION = re.compile(r'如果|要是|只要|否则|未.*完|之后|以前|前提|条件|仍然|还是|仍不|连续|每[天周月日]|剩|未达')
QUANTITY = re.compile(r'(?:[0-9一二两三四五六七八九十百几半]+)(?:个?月|个?工作日|点|层|元|毛|块|公里|位|折|款|岁|次|天|周)')
TOPIC = re.compile(r'营业额|销售|客流|工作需求|清理|清仓|管理|陈列|冷藏|出清|配送|到家|促销|下架|淘汰|门店|优惠|生产|制造|库存|装修|计划|项目|需求|采购|试用|验收|果蔬|蛋糕|糕点|日化|会员|烘焙')
NON_CONTENT = re.compile(r'^(?:(?:好的?|对|是的?|可以|没问题|明白|收到)[，。！？]*|[零〇一二三四五六七八九A-Z\d。]+)$')
FEATURES = {
    'tentative_cause': re.compile(r'(?:估计|可能).{0,24}(?:导致|因为|有关|原因|结束|缓解)'),
    'day_split': re.compile(r'周一至周五|工作日|节假日|周末|周六周日'),
    'coverage': re.compile(r'(?:买够|满|达到).{0,8}[零一二两三四五六七八九十百0-9]+.{0,28}(?:配送|送到家|免费|送货)'),
    'examples': re.compile(r'亲子|烘焙|限下次|回访|场景|验收用例'),
    'trend': re.compile(r'(?:营业额|销售额|销售比例|通过率|成本|数量).{0,15}(?:上去|提高|提升|下降|增长|上调|改善)'),
    'budget': re.compile(r'(?:要是|如果|超出|超过).{0,25}(?:上报|评估|审批)'),
    'alternatives': re.compile(r'(?:是否|考虑|有没有).{0,32}(?:下架|优惠|变更|延期|调整|取消)'),
    'threshold': re.compile(r'(?:满|够|达到|超过|以内|以下).{0,12}[0-9一二两三四五六七八九十百]+|[一二两三四五六七八九十百0-9]+公里.{0,8}(?:或者|或)'),
    'source': re.compile(r'(?:向.{1,14}申请|申请|厂家).{0,18}(?:试用装|试用品|费用|资源|物料|人员)'),
    'procedure': re.compile(r'连续.{0,18}(?:末尾|倒数|仍然|仍不|未达)|(?:促销|整改|处理)后.{0,18}(?:仍|还|未)'),
    'handoff': re.compile(r'(?:收到|拿到|通过|完成).{1,22}(?:之后|后|以后).{0,16}(?:复测|发|提交|核对|再)'),
}
def clean(text):
    text = re.sub(r'\s+',' ',NOISE.sub('',text)).strip()
    text = re.sub(r'(?:咱那个|咱这个|这个那个|嗯嗯)','',text)
    text = re.sub(r'(?:那个|这个)(?=[，。！？])','',text)
    text = re.sub(r'([，、；])([，、；])+',r'\1',text)
    return text.strip('，、；')


def groups(rows):
    total = sum(len(row['text']) for row in rows)
    # Balanced by spoken text, with a bias toward actual speaker/topic boundaries.
    marks = [0]
    prefix = [0]
    for row in rows:
        prefix.append(prefix[-1]+len(row['text']))
    for group in range(1,GROUPS):
        target = total*group/GROUPS
        possible = [i for i in range(marks[-1]+1,len(rows)-(GROUPS-group)+1)
                    if abs(prefix[i]-target)<=total/(GROUPS*3)]
        if not possible:
            continue
        cut = min(possible,key=lambda i:abs(prefix[i]-target)
                  - (100 if rows[i-1]['speaker']!=rows[i]['speaker'] else 0))
        marks.append(cut)
    marks.append(len(rows))
    return [rows[a:b] for a,b in zip(marks,marks[1:]) if a<b]


def grams(text):
    value = re.sub(r'[^\w\u4e00-\u9fff]','',text)
    return {value[i:i+2] for i in range(len(value)-1)}


def select(group):
    candidates = []
    seen = set()
    for pos,row in enumerate(group):
        signal = clean(row['text'])
        if len(signal)<5 or NON_CONTENT.fullmatch(signal):
            continue
        lo = pos
        hi = pos+1
        important = bool(FEATURES['procedure'].search(signal) or FEATURES['coverage'].search(signal))
        if pos and group[pos-1]['speaker']==row['speaker'] and (
            len(signal)<42 or re.match(r'^(?:如果|否则|一般|比如|也是|还有|另外|然后|那|再|这|也)',signal)
        ):
            lo -= 1
        if hi<len(group) and group[hi]['speaker']==row['speaker'] and (
            len(signal)<45 or not signal.endswith(('。','！','？','?'))
            or (QUANTITY.search(signal) and CONDITION.search(signal))
        ):
            hi += 1
        if (QUANTITY.search(signal) or CONDITION.search(signal)) and hi<len(group) and group[hi]['speaker']==row['speaker']:
            next_text=clean(group[hi]['text'])
            if important or len(signal)+len(next_text)<95:
                hi+=1
        subset = group[lo:hi]
        text = ''.join(clean(x['text']) for x in subset)
        if not 13<=len(text)<=175 or text in seen:
            continue
        seen.add(text)
        ids = [x['id'] for x in subset]
        score = min(len(text),75)/30 + 1.5*min(len(set(TOPIC.findall(text))),3)
        score += 2.8*bool(DECISION.search(text))+2.5*bool(WORK.search(text))
        score += 2.3*bool(MODAL.search(text))+3.6*bool(CONDITION.search(text))
        score += 1.7*min(len(set(QUANTITY.findall(text))),3)
        features = {key for key,match in FEATURES.items() if match.search(text)}
        score += 4.5*len(features)
        if any(len(x['text'])<10 for x in subset):
            score -= .3
        candidates.append(dict(text=text,source_ids=ids,quote=[x['text'] for x in subset],
                               speaker=row['speaker'],start=subset[0]['start'],score=score,keys=grams(text),features=features))
    selections = []
    pool = list(candidates)
    while pool and len(selections)<6:
        def value(item):
            similarity=max((len(item['keys']&other['keys'])/max(1,min(len(item['keys']),len(other['keys'])))
                            for other in selections),default=0)
            known = {feature for other in selections for feature in other['features']}
            return item['score']-15*similarity+3.2*len(item['features']-known)
        chosen = max(pool,key=value)
        selections.append(chosen)
        pool = [item for item in pool if not (set(item['source_ids'])&set(chosen['source_ids']))]
    return selections


def source_rows(source):
    if not isinstance(source,str) or not source.strip() or len(source.strip())>50000:
        raise ValueError('会议文字需为1至50000字，不会自动截断。')
    rows = catalogue(source)
    if not rows:
        raise ValueError('会议原文为空。')
    return rows


def evidence(source):
    rows = source_rows(source)
    return rows,[(group,select(group)) for group in groups(rows)]


def source_editorial_route(rows):
    from minutes_agenda_editorial import analyze as agenda
    from minutes_project_editorial import analyze as project

    if agenda(rows):
        return True
    if project(rows):
        return 'project'
    from minutes_zh_long_practical import analyze as practical
    if practical(rows):
        return 'practical'
    return None


def uses_source_editorial(source):
    """Match the standalone CPU dispatcher before skipping model RAM checks."""
    if not isinstance(source,str) or not 1500<len(source.strip())<=50000:
        return False
    from minutes_cpu import fits as compact_fits
    from minutes_cpu_dense import fits as dense_fits
    from minutes_english_editorial import english_mode

    if compact_fits(source) or dense_fits(source):
        return False
    rows = source_rows(source)
    return bool(rows) and not english_mode(rows) and source_editorial_route(rows) is not None


def build_request(source):
    rows = source_rows(source)
    import minutes_english_editorial as english
    if english.english_mode(rows):
        return english.build_request(rows,groups(rows),MODEL)
    route = source_editorial_route(rows)
    if route:
        return dict(model=MODEL,options={},source_editorial=route)
    from minutes_report_editorial import build_report_request,report_mode
    from minutes_zh_long_editorial import build_request as build_editorial_request
    from minutes_zh_contract import analyze as formal_closure
    report = report_mode(rows)
    formal = not report and bool(formal_closure(rows))
    if not report and not formal:
        from minutes_zh_project_topics import analyze, model_packet
        from minutes_zh_project_milestones import analyze as milestones
        if milestones(rows) and analyze(rows):
            packet = model_packet(rows)
            if packet:
                from minutes_zh_long_editorial import project_request
                return project_request(packet, MODEL)
    parts = [(group,select(group)) for group in groups(rows)]
    if report:
        return build_report_request(rows,parts,MODEL)
    return build_editorial_request(rows,parts,MODEL,formal_outcomes=formal)


def literal_sections(rows):
    """Run the established task/decision binder on the complete transcript."""
    from minutes_cpu import build_sections
    from minutes_names import roster_names,verify_names

    by_line = {}
    for row in rows:
        entry = by_line.setdefault(row['turn'],(row['speaker'],[]))
        entry[1].append(row['text'])
    plain = '\n'.join((speaker+'：' if speaker else '')+''.join(text)
                      for speaker,text in by_line.values())
    normalized = catalogue(plain)
    if [(r['speaker'],r['text']) for r in normalized]!=[(r['speaker'],r['text']) for r in rows]:
        raise ValueError('原话依据编号无法对齐，未写入纪要。')
    sections=build_sections(plain)
    protect_commitments(sections,plain,set(roster_names(plain)))
    return verify_names(sections,plain)


def protect_commitments(sections,plain,roster):
    """Carry explicit recaps and cross-turn gates without inferring firm times."""
    from minutes_cpu_dense import evidence_deadline, literal_constraints, recap_tasks, same_task, turns

    indexed=turns(plain)
    actions=[]
    for entry in sections['actions']:
        due=entry.get('deadline','')
        if re.search(r'^(?:那|我们).{0,16}记成备选',entry['task']):
            continue
        bare_duration=bool(re.fullmatch(r'[零一二两三四五六七八九十0-9]+(?:分钟|小时)',due))
        if bare_duration or not evidence_deadline(due,entry.get('evidence',[])):
            entry['deadline']='未明确'
            entry.setdefault('field_evidence',{})['deadline']=dict(source_ids=[])
        actions.append(entry)

    observations=literal_constraints(indexed,roster)
    for proposal in recap_tasks(indexed,roster):
        matching=[item for item in actions if item['owner']==proposal['owner']
                  and (same_task(item['task'],proposal['text']) or item['deadline']==proposal['due'])]
        if matching:
            continue
        observations.append(('tasks',dict(proposal,kind='recap')))

    for category,raw in observations:
        references=raw['refs']
        ids=sorted({i for ref in references for i in indexed[ref]['ids']})
        evidence=[indexed[ref]['text'] for ref in references]
        if category=='tasks':
            task,due,owner=raw['text'],raw.get('due',''),raw['owner']
            kind=raw.get('kind','')
            if kind=='sequence':
                actions=[item for item in actions if not (item['owner']==owner
                         and ('复测' in item['task'] or '先用' in item['task'])
                         and (set(ids) & set(item['source_ids']) or same_task(task,item['task'])))]
            if kind=='review':
                gate = re.search(r'两轮|全部|所有',task)
                if gate:
                    for item in actions:
                        if item['owner']!=owner and re.search(gate[0],item['task']):
                            item['task']=re.sub(r'(?:。|，)'+gate[0]+r'.{0,32}复盘[^。]*(?:。|$)','。',item['task'])
                    actions=[item for item in actions if not (item['owner']==owner and '复盘' in item['task']
                             and gate[0] in item['task'] and re.search(r'我(?:来)?(?:约|组织|安排)',item['task']))]
            actions.append(dict(task=task,deadline=due or '未明确',owner=owner,status='未说明',
                source_ids=ids,evidence=evidence,field_evidence=dict(task=dict(source_ids=ids),
                    owner=dict(source_ids=ids),deadline=dict(source_ids=ids if due else []))))
        else:
            row=dict(text=raw['text'],source_ids=ids,evidence=evidence)
            key='pending' if category=='pending' else 'decisions'
            if category=='deferred':
                row['decision_category']='deferred'
            if not any(item.get('text')==row['text'] for item in sections[key]):
                sections[key].append(row)
    sections['actions']=actions


def unresolved_options(rows):
    """Keep ambiguity as a review item, tied to the actual source wording."""
    pending = []
    number = r'[零一二两三四五六七八九十百千万0-9]+(?:[.点][0-9一二三四五六七八九]+)?'
    unit = r'公里|千米|米|分钟|小时|工作日|天'
    alternatives = re.compile(r'('+number+r')('+unit+r')\s*(?:或者|还是|或)(?:是)?\s*('+number+r')\2')
    for row in rows:
        text=clean(row['text'])
        match=alternatives.search(text)
        if not match or match[1]==match[3] or re.search(r'比如|例如|举例',text[:match.start()]):
            continue
        label='配送范围' if re.search(r'配送|送到家|送货',text) else '数值口径'
        pending.append(dict(text=f'{label}待核对：此处原话同时提到“{match[1]+match[2]}”和“{match[3]+match[2]}”。',
                            source_ids=[row['id']],evidence=[row['text']],review_required=True))
    for i,row in enumerate(rows):
        text=clean(row['text'])
        if not re.search(r'(?:下季度|下一轮|下阶段).{0,16}(?:销售|计划|安排|测试|调整)',text):
            continue
        context=[r for r in rows[i:i+18] if r['speaker']==row['speaker']]
        related=[]
        for pos,evidence in enumerate(context):
            scoped=clean(evidence['text'])
            if '是否' not in scoped:
                continue
            bundle=context[pos:pos+2]
            quote=''.join(clean(r['text']) for r in bundle)
            pattern=r'是否.{0,25}(?:下架|优惠|延期|取消|纳入|调整)'
            if re.search(pattern,scoped):
                related.append(evidence)
            elif re.search(pattern,quote):
                related.extend(bundle)
        related=list({r['id']:r for r in related}.values())
        if not related:
            continue
        key=re.search(r'下季度|下一轮|下阶段',text)[0]
        ids={row['id']}|{r['id'] for r in related}
        pending.append(dict(text=key+'调整，原话在征询意见：'+' '.join(clean(r['text']) for r in related),
                            source_ids=sorted(ids),evidence=[r['text'] for r in context if r['id'] in ids],
                            review_required=True))
    return pending


def _drop_retrospective_actions(actions):
    kept = []
    for action in actions:
        task = action.get('task','')
        presentation = re.search(r'(?:由我来|我来)(?:说明|报告|汇报|介绍).{0,38}(?:成果|回顾|进展|情形)',task)
        new_work = re.search(r'(?:会后|明天|后天|下周|下一步|接下来我们将).{0,28}(?:提交|发送|处理|整理|核对|完成|跟进|审批)',task)
        turn_cue = re.fullmatch(
            r'(?:现在|接下来|等一下)?(?:有)?请[^，。！？；]{1,22}(?:准备|发言|上台|入席|举手|作说明)[。！？]?',
            task.strip(),
        )
        deliberation = (len(task)>420 and not action.get('task_quote')
                        and not action.get('time_constraint')
                        and not action.get('field_evidence',{}).get('deadline',{}).get('source_ids')
                        and len(re.findall(r'我(?:觉得|认为|相信|想)|有没有意见|对不对|我希望|首先|谢谢院长',task))>=3)
        if turn_cue or deliberation or (presentation and not new_work):
            continue
        kept.append(action)
    return kept

def generate(source,request,call):
    from minutes_format import render
    from minutes_metadata import basic_info

    if request.get("source_editorial") == "practical":
        import minutes_zh_long_practical as practical
        rows = source_rows(source)
        sections = practical.analyze(rows)
        if sections is None:
            raise ValueError('通用长会整理所需的原文依据无法核对。')
        return practical.generate(source,rows,sections,request['model'])
    if request.get("source_editorial") == "project":
        import minutes_project_editorial as project
        rows = source_rows(source)
        sections = project.analyze(rows)
        if sections is None:
            raise ValueError('项目进度纪要所需的原文依据无法核对。')
        return project.generate(source,rows,sections,request['model'])
    if request.get("source_editorial"):
        import minutes_agenda_editorial as agenda
        rows = source_rows(source)
        sections = agenda.analyze(rows)
        if sections is None:
            raise ValueError('议程整理所需的原文依据无法核对。')
        return agenda.generate(source,rows,sections,request['model'])
    if 'english_topics' in request.get('format',{}).get('properties',{}):
        import minutes_english_editorial as english
        rows = source_rows(source)
        return english.generate(source,rows,groups(rows),request,call)
    if request.get('format', {}).get('required') == ['zh_project_topic']:
        return _generate_project(source, source_rows(source), request, call)
    rows,parts=evidence(source)
    from minutes_zh_contract import analyze as formal_closure
    if 'zh_topics' in request.get('format',{}).get('properties',{}):
        formal = formal_closure(rows)
        if formal:
            return _generate_formal(source,rows,parts,formal,request,call)
    sections=literal_sections(rows)
    import minutes_zh_long_editorial as editorial
    if 'items' in request.get('format',{}).get('properties',{}):
        from minutes_report_editorial import NoVerifiedReport,render_report
        try:
            return dict(model=MODEL,**render_report(source,rows,parts,sections,request,call))
        except NoVerifiedReport:
            discussions,warnings=editorial.fallback_topics(rows,parts)
            warnings.insert(0,'报告归纳未通过校验，已保留能核对的简要议题。')
    else:
        discussions,warnings=editorial.summarize(rows,parts,request,call)
    sections['actions']=_drop_retrospective_actions(sections['actions'])
    titles=list(dict.fromkeys(item['title'] for item in discussions))
    summary='会议讨论了'+'、'.join(titles)+'。' if titles else '议题摘要依据不足，可按会议原文核对。'
    report_title='、'.join(titles[:2])+'会议纪要' if titles else '会议纪要'
    sections['pending'].extend(unresolved_options(rows))
    sections.update(summary=summary,meeting_summary=summary,basic_info=basic_info(source),
                    discussion_items=discussions,presentation_style='compact_decisions',summary_method=editorial.VERSION,report_title=report_title)
    return dict(model=MODEL,source_text=source,minutes=render(sections),minutes_sections=sections,
                source_catalogue=rows,review_required=True,possibly_truncated=False,validation_warnings=warnings,
                semantic_summary=dict(status='partial' if warnings else 'source_grouped',method=editorial.VERSION),
                long_source_review=dict(sentence_count=len(rows),groups=len(parts),
                                        editorial_candidates=sum(len(items) for _,items in parts),
                                        evidence_sentence_count=len({i for d in discussions for i in d['source_ids']})))


def _generate_project(source, rows, request, call):
    from minutes_format import render
    from minutes_metadata import basic_info
    from minutes_zh_long_editorial import PROJECT_VERSION, project_summary
    from minutes_zh_project_milestones import analyze as milestones
    from minutes_zh_project_topics import analyze, model_packet

    project = analyze(rows)
    events = milestones(rows)
    if project is None or events is None:
        raise ValueError('项目里程碑及议题的原文依据无法核对。')
    topic, warnings = project_summary(rows, model_packet(rows), request, call)
    discussions = project['discussion_items']
    used_model = bool(topic and not any(
        len(grams(topic['title']) & grams(item['title'])) >= 2 for item in discussions))
    if used_model:
        discussions.append(topic)

    literal = literal_sections(rows)
    actions = events['actions']
    event_refs = {ref for action in actions for ref in action['source_ids']}
    for action in _drop_retrospective_actions(literal['actions']):
        fields = action.get('field_evidence', {})
        verified_assignment = all(fields.get(key, {}).get('source_ids')
                                  for key in ('task', 'owner', 'deadline'))
        if verified_assignment and not event_refs.intersection(action['source_ids']):
            actions.append(action)
    sections = dict(project, decisions=events['timeline'], pending=events['pending'],
                    actions=actions, meeting_summary=project['summary'],
                    basic_info=basic_info(source), presentation_style='compact_decisions',
                    summary_method=PROJECT_VERSION)
    return dict(model=MODEL, source_text=source, minutes=render(sections), minutes_sections=sections,
                source_catalogue=rows, review_required=True, possibly_truncated=False,
                validation_warnings=warnings,
                semantic_summary=dict(status='partial' if warnings else 'source_grouped', method=PROJECT_VERSION),
                long_source_review=dict(sentence_count=len(rows), project_milestones_verified=True,
                                        project_model_topic_used=used_model))


def _generate_formal(source,rows,parts,sections,request,call):
    """Keep verified closing facts independent of the model's optional outline."""
    from minutes_format import render
    from minutes_metadata import basic_info
    from minutes_zh_long_editorial import VERSION, summarize

    topics,warnings=summarize(rows,parts,request,call)
    discussions=sections['discussion_items']
    for topic in topics:
        if topic.get('editorial_origin')!='model':
            continue
        words=grams(topic['title'])
        if any(len(words & grams(d['title'])) >= max(2,len(words)//2) for d in discussions):
            continue
        discussions.append(topic)
        break
    # Lexical fallbacks from the optional model outline do not replace the
    # verified meeting structure or imply that any formal action is partial.
    warnings=[w for w in warnings if '模型议题摘要未完整' in w]
    sections.update(meeting_summary=sections['summary'],basic_info=basic_info(source),
                    presentation_style='compact_decisions',summary_method=VERSION)
    return dict(model=MODEL,source_text=source,minutes=render(sections),minutes_sections=sections,
                source_catalogue=rows,review_required=True,possibly_truncated=False,
                validation_warnings=warnings,
                semantic_summary=dict(status='partial' if warnings else 'source_grouped',method=VERSION),
                long_source_review=dict(sentence_count=len(rows),groups=len(parts),formal_closure_verified=True))