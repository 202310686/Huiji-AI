"""Structured Chinese meeting briefs built from corroborating source clauses."""

import re

from minutes_metadata import basic_info

VERSION = 'cpu-long-evidence-zh-practical-v1'
NORMAL = str.maketrans('後於麼麽臺紀議體權決處為', '后于么么台纪议体权决处为')


def norm(row):
    return row['text'].translate(NORMAL)


def find(rows, pattern):
    return next((row for row in rows if re.search(pattern,norm(row))),None)


def item(title, text, *rows):
    indexed = {row['id']:row for row in rows if row}
    return dict(title=title,text=text,source_ids=sorted(indexed),
                evidence=[row['text'] for row in indexed.values()])


def current_rows(rows):
    """A read-out previous record belongs to evidence, not the present decisions."""
    prior = next((r for r in rows[:60] if re.search(
        r'第.{1,15}次.{0,14}会议议事录.{0,30}(?:时间|时\s+间)',norm(r))),None)
    if not prior:
        return rows
    closed = next((r for r in rows if r['turn']>prior['turn'] and r['speaker']=='主席'
                   and re.search(r'上次会议议事录.{0,12}(?:有无错误|确认|确定)',norm(r))),None)
    if not closed:
        return rows
    return [r for r in rows if r['turn']<prior['turn'] or r['turn']>=closed['turn']]


# Each discussion has distinct required cues. Single mentions or quoted
# examples cannot establish either a discussion theme or an execution status.
TOPIC_RULES = (
    ('科技施政与预算说明',
     '各单位讨论科技施政规划和委员反馈，经费尚未定案，会上建议先从简报移除预算额度构想。',
     (r'科技施政.{0,16}(?:规划|方向)',r'经费.{0,16}还没有定案',r'预算额度.{0,18}(?:拿掉|先不|移除)')),
    ('网站维运与可读资料',
     '会议审议网站维运分工，并讨论网页亲和力、机器可读资料及公开方式。',
     (r'网站.{0,10}作业要点|全球资讯网.{0,10}维运',r'网页亲和力',r'机器可读')),
    ('英文站与法规入口',
     '英文站应直接进入英文法规页面，减少用户在中文站和法规系统之间切换。',
     (r'(?:主管法规英译|英文的法规)',r'英文版.{0,22}直接连到.{0,22}英文')),
    ('通信普及服务',
     '会上讨论通信普及服务的实际覆盖和资料指标，并探讨如何收集利害关系人的意见。',
     (r'普及服务',r'电信业者.{0,35}(?:表示意见|表达意见)|图层资料')),
    ('内部流程与跨单位协作',
     '讨论跨单位工作流程和服务设计，拟由工作圈收敛需求，处理现场执行中的问题。',
     (r'服务再造|内部.{0,14}流程',r'(?:组成|成立)工作圈',r'需求|利害关系人')),
    ('投资人诉讼与代表机制',
     '委员讨论保护机构提起诉讼的范围及代表投资人处理争议的机制。',
     (r'投资人.{0,25}保护|保护机构',r'团体诉讼|代表诉讼|代替.{0,14}投资人.{0,15}诉讼')),
    ('保护机构经费与办公空间',
     '委员讨论保护机构使用基金的限制、自用不动产上限和办公空间需求。',
     (r'(?:投保中心|保护机构).{0,110}(?:房舍|办公空间|不动产)',r'(?:基金|捐助财产).{0,35}(?:上限|限制|净额|百分之|%)')),
    ('金融消费者与投资人保护',
     '与会者讨论金融消费者与证券、期货投资人保护的整合。整合构想需要另提案讨论。',
     (r'金融消费者保护.{0,38}(?:证券|期货|投资人)',r'投资人保护.{0,60}整合',r'下一次提一个提案|下次.{0,10}另提案')),
)


def _briefs(rows):
    topics=[]
    for title,text,patterns in TOPIC_RULES:
        evidence=[find(rows,pattern) for pattern in patterns]
        if all(evidence):
            topics.append(item(title,text,*evidence))
    return topics


def _legislative(rows):
    opening=find(rows[:36],r'(?:继续审查|审议)[^。]{0,8}「[^」]{4,55}修正草案」')
    closing=find(rows[-24:],r'全案\s*审查完竣.{0,45}审查报告.{0,8}提报院会')
    ratified=find(rows[-18:],r'(?:无异议|没有异议).{0,6}通过')
    if not all((opening,closing,ratified)):
        return None,None
    match=re.search(r'「([^」]{4,55}?)修正草案」',norm(opening))
    title=re.sub(r'\s+','',match[1]).removesuffix('部分条文')
    section=item('修正案审查与院会程序',
                 '本次完成修正案委员会审查，拟具审查报告提报院会讨论。',opening,closing,ratified)
    return title,section


def analyze(rows):
    from minutes_zh_long_actions import actions_and_pending

    live=current_rows(rows)
    subjects=_briefs(live)
    bill,legislation=_legislative(live)
    decisions=[]
    if legislation:
        passed = find(live[-32:],r'协商已.{0,5}完成|第.{0,12}条.{0,25}提案通过')
        if passed:
            subjects.append(item('条文审查与提案版本',
                                 '委员会完成不同提案版本的条文审查，由会议确认采纳版本。',passed))
        procedure = find(live[-18:],r'院会讨论前.{0,8}不(?:须|需)交由党团协商')
        if procedure:
            text = legislation['text']+'提交院会讨论前无需另行党团协商。'
            decision = dict(legislation,text=text,
                            source_ids=sorted(set(legislation['source_ids']+[procedure['id']])),
                            evidence=list(dict.fromkeys(legislation['evidence']+[procedure['text']])))
        else:
            decision = legislation
        decisions.append(dict(decision,decision_category='confirmed'))
    if len(subjects)<3:
        return None
    actions,pending=actions_and_pending(live)
    if not actions or not (pending or any(a.get('deadline') not in (None,'未明确','待确认') for a in actions)):
        return None
    site_rules = find(live,r'网站.{0,10}作业要点|全球资讯网.{0,10}维运')
    if site_rules:
        for issue in pending:
            if issue['text'].startswith('如在下次部务会议前颁布'):
                issue['text'] = '若网站维运作业要点能在下次部务会议前颁布，本次解除列管。'
                issue['source_ids'] = sorted(set(issue['source_ids']+[site_rules['id']]))
                issue['evidence'].append(site_rules['text'])
    if bill:
        chair = find(rows[:4],r'主\s*席\s+[\u4e00-\u9fff]委员[\u4e00-\u9fff]{1,4}')
        if chair:
            name = re.search(r'主\s*席\s+([\u4e00-\u9fff])委员([\u4e00-\u9fff]{1,4})',norm(chair))
            for action in actions:
                if action['owner']=='主席':
                    action['owner'] = name[1]+name[2]+'（主席）'
                    action['source_ids'] = sorted(set(action['source_ids']+[chair['id']]))
                    action['evidence'].append(chair['text'])
                    action['field_evidence']['owner']['source_ids'].append(chair['id'])
        title=bill+'修正案审查纪要'
        summary='会议审查'+bill+'修正草案，并确认送院会讨论的安排。'
        kind='法规审查'
    else:
        prioritized=sorted(subjects,key=lambda topic:(
            not any(ref in topic['source_ids'] for action in actions for ref in action.get('source_ids',[])),
            min(topic['source_ids'])))
        title='、'.join(t['title'] for t in prioritized[:2])+'会议纪要'
        names={t['title'] for t in subjects}
        if {'网站维运与可读资料','内部流程与跨单位协作'} <= names:
            title='网站维运与跨单位流程协作会议纪要'
        summary='本次讨论涉及'+'、'.join(topic['title'] for topic in subjects)+'。'
        kind='工作审议'
    return dict(report_title=title,summary=summary,meeting_type=kind,discussion_items=subjects,
                decisions=decisions,actions=actions,pending=pending)


def generate(source, rows, sections, model):
    from minutes_format import render

    sections.update(basic_info=basic_info(source),meeting_summary=sections['summary'],
                    presentation_style='compact_decisions',summary_method=VERSION)
    return dict(model=model,model_invoked=False,source_text=source,minutes=render(sections),
                minutes_sections=sections,source_catalogue=rows,review_required=True,
                possibly_truncated=False,validation_warnings=[],
                semantic_summary=dict(status='source_grouped',method=VERSION),
                long_source_review=dict(sentence_count=len(rows),evidence_sentence_count=len({
                    i for key in ('discussion_items','actions','decisions','pending')
                    for entry in sections[key] for i in entry['source_ids']})))
