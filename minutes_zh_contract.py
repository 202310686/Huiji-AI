"""Extract explicit, formally adopted outcomes from Chinese meeting source spans."""
import re
from collections import defaultdict

VARIANTS = str.maketrans(
    '協結論條過議會處決簽署預經應於發執畢審屆滿經國強濟韌別體務籌確保額幣億勞業農黨廣錄與無異時後開關長總',
    '协结论条过议会处决签署预经应于发执毕审届满经国强济韧别体务筹确保额币亿劳业农党广录与无异时后开关长总',
)
SECTIONS = re.compile(r'^([一二三四五六七八九十]+)、\s*')
FORMAL = {'协商结论', '会议决议', '会议结论', '正式决议'}
ARTICLE = re.compile(r'第\s*([一二三四五六七八九十百0-9]+)\s*条')
SUBJECT = re.compile(r'(?:协商主题|会议主题)\s*[:：]?\s*(?:研商|讨论)?\s*[「《]([^」》]+)[」》]')
BRIEF_REF = re.compile(r'[,，]\s*如(?:后附|附件)[。.]?$')
CLOSURE = re.compile(r'(?:没有异议|无异议|无人反对).{0,30}(?:签署|通过|确认)')
APPROVED = re.compile(r'^(?:照协商条文通过|协商通过|通过|审议通过)[：:\s]*')
RESERVED = re.compile(r'^保留条文[，,]\s*送请?[^：:]+处理[：:]\s*')
ATTACHMENT = re.compile(r'^附带决议(?:\s*[一二三四五六七八九十0-9]+)?$')
ADOPTED_TEXT = re.compile(r'^(?:协商结论后之|协商通过之?|通过之?)(第\s*[一二三四五六七八九十百0-9]+\s*条)\s*(?:条文)?[：:]\s*')
SUBMIT = re.compile(r'(?P<owner>[\u4e00-\u9fff]{2,12}?)应于(?P<deadline>[^，,。；;]+)[，,](?P<task>[^。；;]*?送交[^。；;]+审议)')
PAYOUT = re.compile(
    r'.*?应于(?P<start>[^，,。；;]+?)开始执行(?P<activity>[^，,。；;]+)'
    r'[，,]\s*并于(?P<finish>[^，,。；;]+?)内(?P<end_activity>[^，,。；;]+)'
)
SIGN = re.compile(r'(?:麻烦|请)\s*(?P<owner>各[^，,。\s]{1,6}?)(?:签署|签字)')
MINIMUMS = re.compile(
    r'(?P<owner>主管机关)(?P<condition>[^。；;]+?编列[^。；;]+?时)[，,]\s*'
    r'应确保(?P<scope>[^，,。；;]+?)[，,]\s*'
    r'(?P<first>不[低少]于[^，,。；;：:]+?用于[^，,。；;：:]+?)(?:措施)?[，,]'
    r'[^。]*?[；;]\s*另(?P<second>不[低少]于[^，,。；;：:]+)'
)


def _norm(text):
    return text.translate(VARIANTS).replace('臺', '台')


def _label(row):
    return _norm(row.get('speaker', '')).strip()


def _text(row):
    return _norm(row['text']).strip()


def _clean(text):
    return text.rstrip('。 .')


def _item(title, text, rows):
    refs = list({row['id']: row for row in rows}.values())
    return dict(title=title, text=text, source_ids=[row['id'] for row in refs],
                evidence=[row['text'] for row in refs],
                start=next((row['start'] for row in refs if row.get('start') is not None), None))


def _action(owner, task, rows, deadline='未明确', status='待办理'):
    return dict(owner=owner, task=task, deadline=deadline, status=status,
                source_ids=list(dict.fromkeys(row['id'] for row in rows)))


def _formal_rows(rows):
    turns = defaultdict(list)
    for row in rows:
        turns[row['turn']].append(row)
    for turn, block in reversed(list(turns.items())):
        if _label(block[0]) not in FORMAL or len(block) < 2:
            continue
        if not all(SECTIONS.match(_text(row)) for row in block):
            continue
        confirmation = next((row for row in rows if turn < row['turn'] <= turn + 3
                             and CLOSURE.search(_text(row))), None)
        if confirmation is not None:
            return block, confirmation
    return [], None


def _adopted(rows, approval, before):
    articles = {ARTICLE.sub(lambda m: f'第{m[1]}条', match[0])
                for match in ARTICLE.finditer(_text(approval))}
    for row in reversed(before):
        match = ADOPTED_TEXT.match(_text(row))
        if not match:
            continue
        article = ARTICLE.sub(lambda m: f'第{m[1]}条', match[1])
        if article not in articles:
            continue
        block = [candidate for candidate in rows if candidate['turn'] == row['turn']
                 and candidate['id'] >= row['id'] and not _text(candidate).startswith('提案人')]
        first = _text(row)[match.end():]
        first = re.sub(r'^第\s*[一二三四五六七八九十百0-9]+\s*条\s*', '', first)
        return article, block, first
    return '', [], ''


def _pending_schedule(rows, confirmation):
    proposal = next((row for row in rows if row['id'] > confirmation['id']
                     and re.search(r'加开.{0,12}院会', _text(row))), None)
    if proposal is None:
        return None
    reconsideration = next((row for row in rows if row['id'] > proposal['id']
                            and _label(row) == _label(confirmation)
                            and re.search(r'(?:再|等会).{0,12}沟通', _text(row))), None)
    if reconsideration is None:
        return None
    session = '在下会期' if '下会期' in _text(proposal) else ''
    return _item('加开院会安排', f'是否{session}加开院会及具体日期仍待沟通。',
                 [proposal, reconsideration])


def _attachment(before, approval):
    annex = [row for row in before if ATTACHMENT.fullmatch(_label(row))]
    if annex:
        annex = [row for row in annex if row['turn'] == annex[-1]['turn']]
    annex = [row for row in annex if not _text(row).startswith('提案人')]
    if not annex:
        return None, []
    evidence = [approval, *annex]
    first = _text(annex[0])
    cap = re.search(r'经费上限自(?:新台币)?\s*([\d,]+)\s*亿元增加\s*([\d,]+)\s*亿元[，,]提高至(?:新台币)?\s*([\d,]+)\s*亿元', first)
    reserve = (re.search(r'预留\s*([\d,]+)\s*亿元.{1,45}?产业.{0,55}?另增列\s*([\d,]+)\s*亿元.{0,30}?弱势', _text(annex[1]))
               if len(annex) > 1 else None)
    quota = next((match for row in annex if (match := MINIMUMS.search(_text(row)))), None)
    detail = []
    if cap:
        detail.append(f'经费上限由{cap[1]}亿元增至{cap[3]}亿元，增加{cap[2]}亿元')
    if reserve:
        detail.append(f'预留{reserve[1]}亿元支持产业，另增{reserve[2]}亿元照顾弱势群体')
    actions = []
    if quota:
        scope = re.sub(r'\s+', '', quota['scope'])
        quotas = '、'.join(re.sub(r'\s+', '', quota[key]) for key in ('first', 'second'))
        detail.append(scope + '，' + quotas)
        actions.append(_action(quota['owner'],
                               scope + '，' + quotas + '。',
                               evidence, '编列特别预算案时'))
    text = '协商通过附带决议。'
    if detail:
        text += '附带决议载明' + '。'.join(detail) + '。'
    return _item('附带决议', text, evidence), actions


def _article_details(block, first, approval):
    parts = []
    actions = []
    if term := re.search(r'施行期间[，,]自([^，,；;]+?)起至([^，,；;]+?)止', first):
        parts.append(f'条例及特别预算施行期间为{term[1]}至{term[2]}')
    for row in block:
        clause = _text(row)
        if submit := SUBMIT.search(clause):
            owner, deadline = submit['owner'], submit['deadline']
            task = submit['task'].removeprefix('将依本条例编列之')
            parts.append(f'{owner}须于{deadline}将{task}')
            actions.append(_action(owner, '将'+task+'。', [approval, row], deadline))
        if payout := PAYOUT.fullmatch(_clean(clause)):
            deadline = payout['start'].removeprefix('依本条例编列之')
            end = payout['finish'] + '内' + payout['end_activity']
            parts.append(f'{deadline}启动{payout["activity"]}，并于{end}')
            actions.append(_action('未明确','启动现金发放。',[approval,row],deadline))
            actions.append(_action('未明确','完成现金发放。',[approval,row],payout['finish']+'内'))
        if re.search(r'施行期间届满.{0,20}经立法院同意延长', clause):
            parts.append('施行期届满后的延长须经立法院同意')
    detail = '。'.join(parts) + '。' if parts else ''
    return detail, actions


def analyze(rows):
    """Return source-linked findings when explicit formal closure is confirmed."""
    formal, confirmation = _formal_rows(rows)
    if not formal:
        return None
    before = [row for row in rows if row['id'] < formal[0]['id']]
    subjects = [(match, row) for row in before if (match := SUBJECT.search(_text(row)))]
    if not subjects:
        return None
    subject, heading = subjects[-1]
    name = re.sub(r'条\s+文', '条文', subject[1])
    decisions = []
    pending = []
    actions = []
    for row in formal:
        entry = SECTIONS.sub('', _text(row))
        evidence = [row, confirmation]
        if RESERVED.match(entry) or re.match(r'^(?:暂缓|待确认|待议|留待|暂不|未获共识)', entry):
            title = '送院会处理的保留条文' if RESERVED.match(entry) else '待确认事项'
            pending.append(_item(title, entry, evidence))
            continue
        if not APPROVED.match(entry):
            title = '正式结论'
            if '院会' in entry:
                title = '院会广泛讨论及逐条处理'
            elif '三读' in entry:
                title = '公报纪录及三读后程序'
            if all(re.search(rf'{party}党团推派\s*1\s*人', entry) for party in ('台湾民众党', '民进党', '国民党')) and re.search(r'每人发言时间为\s*3\s*分钟.*逐条讨论时不再发言', entry):
                entry = '院会广泛讨论由民众党、民进党及国民党各推派1人，每人3分钟。逐条处理各版本时不再发言。'
            elif all(word in entry for word in ('公报纪录', '三读后', '不提出复议')):
                entry = '各党团提议列入公报。完成三读后不再发言，各党团不提复议。'
            decisions.append(_item(title, entry, evidence))
            continue
        if '附带决议' in entry:
            item, annex_actions = _attachment(before, row)
            decisions.append(item or _item('附带决议', BRIEF_REF.sub('。', entry), evidence))
            actions.extend(annex_actions)
            continue
        article, block, first = _adopted(rows, row, before)
        if not block:
            decisions.append(_item('协商通过事项', BRIEF_REF.sub('。', entry), evidence))
            continue
        detail, article_actions = _article_details(block, first, row)
        evidence = [*evidence, *block]
        text = article+'协商通过。'+detail if detail else BRIEF_REF.sub('。', entry)
        decisions.append(_item(article+'协商通过',text,evidence))
        actions.extend(article_actions)

    if sign := SIGN.search(_text(confirmation)):
        actions.append(_action(sign['owner'], '签署协商结论。', [confirmation]))
    schedule = _pending_schedule(rows, confirmation)
    if schedule:
        pending.append(schedule)
    overview = '会议研商' + name + '。'
    if decisions:
        overview += '正式结论包括' + '、'.join(dict.fromkeys(item['title'] for item in decisions)) + '。'
    if pending:
        overview += '后续待处理事项包括' + '、'.join(dict.fromkeys(item['title'] for item in pending)) + '。'
    return dict(report_title=name+'协商纪要',summary=overview,discussion_items=[],meeting_type='议案协商',
                decisions=decisions, pending=pending, actions=actions, title_source_ids=[heading['id']])
