"""Bind explicit Chinese meeting instructions to their original transcript rows."""
import re

from minutes_zh_long_editorial import VARIANTS


ACTION_VARIANTS = dict(VARIANTS)
ACTION_VARIANTS.update(str.maketrans({
    '華': '华', '別': '别', '護': '护', '會': '会', '請': '请', '連': '连',
    '頁': '页', '頒': '颁', '釐': '厘', '給': '给', '補': '补', '順': '顺',
    '務': '务', '繼': '继', '續': '续', '長': '长', '籌': '筹', '帶': '带',
    '辦': '办', '權': '权', '員': '员', '屆': '届', '內': '内', '匯': '汇',
    '屬': '属', '閉': '闭', '啟': '启', '層': '层', '實': '实', '際': '际',
    '寫': '写', '擬': '拟', '個': '个', '專': '专', '單': '单', '復': '复',
    '構': '构', '資': '资', '訊': '讯', '問': '问',
    '歸': '归', '檔': '档', '檢': '检', '審': '审', '議': '议', '錄': '录',
    '體': '体', '業': '业', '國': '国', '計': '计', '統': '统', '擔': '担',
    '為': '为', '將': '将', '轉': '转', '劃': '划',
}))
ACTOR = r'[^，,。！？；：\s]{2,14}?(?:委员会|工作组|小组|团队|办公室|中心|部门|科|处|室|司|局|组|署)'
SUBMIT = r'(?:提出|另提|提交|提供|递交|送交|补送|拟具|起草|研拟|准备|单独提|单独送|单独报|提案)'
DATE = (
    r'(?:\d{1,2}\s*月\s*(?:底|末|初|\d{1,2}\s*[日号])|'
    r'(?:本|下|这)月(?:底|末|初)|下(?:一)?次(?:[\u3400-\u9fff]{0,8}会议)?(?:前)?|'
    r'(?:(?:本|下|这)周|礼拜|星期|周)[一二三四五六日天](?:上午|下午|晚上)?(?:前)?|'
    r'(?:明天|后天)(?:上午|下午|晚上)?(?:前)?)'
)
DEADLINE = re.compile(r'(?P<date>'+DATE+r')\s*(?:要|须|需|必须|应)?\s*(?:完成|交付|提交|送出|送交|发出|定稿|办妥)')
HYPOTHETICAL = re.compile(r'比如|例如|假设|假如|举例|是否|是不是|能不能|可不可以|有没有|有无|要不要|建议|考虑|争取|预计|可能')
DIRECT_LINK = re.compile(
    r'(?P<left>[^，,。！？；：]{2,32}?)\s*(?:应(?:该)?(?:要)?|需要|要|请)?\s*'
    r'(?:直接)?\s*(?:连到|链接到|跳转到|连至|链接至|跳转至)\s*'
    r'(?P<right>[^，,。！？；：]{2,40})'
)
DELEGATE = re.compile(r'(?:要|再|就|也)?请\s*(?P<owner>'+ACTOR+r')(?:这(?:个|一)?|的)?(?:小组|团队)?\s*(?:来)?(?:处理|办理|跟进|调整|修正)')
JOINT_DIRECTIVE = re.compile(
    r'(?:就|再|也|要)?请\s*(?P<first>'+ACTOR+r')\s*(?:跟|和|与|及)\s*(?P<second>'+ACTOR+r')'
    r'\s*(?:一起|共同|协同)合作[，,]\s*(?:就是|先)?从(?P<focus>[^，,。！？]{2,28}?)(?:的部分)?(?:出发|入手)'
)
DISPOSITION = re.compile(
    r'(?:^|[，,])\s*(?:如果|若|只要)?\s*(?P<condition>下次[^，,。！？]{2,24}?[前内][^，,。！？]{2,16}?)'
    r'(?:的话|[，,]\s*(?:那么|则|就))\s*[，,]?\s*(?P<result>[^，,。！？]{0,14}'
    r'(?:解除|移出|取消|退出|继续|不再)(?:列管|追踪|跟踪|跟进))'
)
TIMER = re.compile(
    r'(?P<record>(?:会议)?(?:议事录|会议记录|会议纪要|纪要)(?:经[^，,。！？]{1,14}?)?(?:确定|确认|审定|通过))'
    r'\s*(?:以)?后\s*[，,]?[^。！？]{0,24}?(?:期限[^，,。！？]{0,9}?(?:开始算|起算|开始计算)|'
    r'(?:才|再|即)开始计算[^，,。！？]*期限)'
)
DESIGNATION = re.compile(
    r'(?:组成|成立|设立)(?P<group>[^，,。！？]{0,12}(?:工作圈|工作组|小组|专班))'
    r'[，,]\s*(?:就|再)?由\s*(?P<owner>[^，,。！？\s]{2,12}?)(?:来)?(?:带领|牵头|召集|主持)'
)
REVISION_HANDOFF = re.compile(
    r'(?:更正|修正|修订)[^。！？]{0,35}(?P<item>资料|材料|文件|简报|报告|清单)[^。！？]{0,38}?'
    r'(?:我|我们|本单位)?\s*(?:重新)?(?P<work>整理|更正|修正|修订)(?:之|以)?后(?:就|将|会)(?:再)?'
    r'(?:给|交给|交回|提交给|送交|送给)(?P<target>'+ACTOR+r')'
)
SELF_SUPPLEMENT = re.compile(
    r'(?:本席|主席|我|我们)\s*(?P<first>会|将|届时|也会|再|可以)?\s*'
    r'(?:到|在|等到|等|提到|提送)?\s*(?P<occasion>院会|大会|全体会议|全体会|全会|下次会议)'
    r'\s*(?:时|上|后)?[，,]?\s*(?P<second>会|将|再|也|就|来|补充|说明)'
    r'(?P<verb>补充说明|补充报告|补充|说明)?'
)
SUPPLEMENT_FIRST = re.compile(
    r'(?:本席|主席|我|我们)\s*(?:会|将|届时|也会|再)\s*(?:再)?\s*(?:补充说明|补充报告|补充)'
    r'(?P<context>[^，,。！？]{0,22})?\s*(?:到|在)\s*(?P<occasion>院会|大会|全体会议|全体会|全会|下次会议)'
)
ASSIGNED_SUPPLEMENT = re.compile(
    r'(?P<occasion>(?:院会|大会|全体会议|全体会|全会|下次会议)(?:讨论|审议|开会|召开)?时)'
    r'\s*由(?P<owner>本席|本人|我|主席)\s*(?:作|做|进行)?(?:补充说明|补充报告|补充)'
)
ADDRESSED_PROPOSAL = re.compile(
    r'(?:跟|向|对)(?P<role>[\u3400-\u9fff]{1,4}委员)(?:报告|说明)[，,][^。！？]{0,120}?'
    r'(?:是不是|能不能|能否|可否)?请你\s*(?P<date>下(?:一)?次)\s*(?:再|另行|单独)?'
    r'(?:提|提出|提交)(?:出)?(?:一个|一份|一项)?(?:单独的|独立的)?(?:新)?提案'
)
ACCEPTANCE = re.compile(r'^(?:好(?:的)?|可以|没问题|同意|我会(?:再)?提)[，,。！\s]*(?:谢谢[。！]?)?$')


def _normalize(text):
    return text.translate(ACTION_VARIANTS).replace('　', ' ').strip()


def _surname_and_given(label):
    match = re.fullmatch(r'([\u3400-\u9fff])委员([\u3400-\u9fff]{1,3})', label)
    return match[1]+match[2] if match else label.removesuffix('委员') or label


def _known_people(rows):
    people = {}
    for row in rows:
        label = _normalize(row['speaker'])
        if not label:
            continue
        name = _surname_and_given(label)
        for alias in {label, name, name+'委员' if name != label else name}:
            people[alias] = name
    return people


def _polish(text):
    return re.sub(r'\s*([，。])\s*', r'\1', text.strip(' ，,。！？；;'))


def _action(owner, task, rows, owner_rows, date='', due_rows=(), *, status='未说明'):
    evidence = {row['id']: row['text'] for row in rows}
    return dict(owner=owner, task=_polish(task), deadline=date or '未明确', status=status,
                source_ids=list(evidence), evidence=list(evidence.values()), field_evidence=dict(
                    task=dict(source_ids=list(evidence)),
                    owner=dict(source_ids=[row['id'] for row in owner_rows]),
                    deadline=dict(source_ids=[row['id'] for row in due_rows])))


def _pending(text, row):
    return dict(text=_polish(text)+'。', source_ids=[row['id']], evidence=[row['text']], review_required=True)


def _directive_with_link(turn, position, row, text, known):
    directive = DELEGATE.search(text)
    if not directive or HYPOTHETICAL.search(text[:directive.start()]):
        return None
    context = turn[max(0, position-1):position+1]
    for source in reversed(context):
        match = DIRECT_LINK.search(_normalize(source['text']))
        if not match:
            continue
        left = re.sub(r'^(?:我的意思是|刚才说的|这里|现在|我们|请|把|将)\s*', '', match['left'])
        left = re.sub(r'\s*(?:应(?:该)?(?:要)?|需要|要)\s*$', '', left)
        right = re.sub(r'^(?:我们|咱们)的\s*', '', match['right'])
        owner = known.get(directive['owner'], directive['owner'])
        refs = [source] if source is row else [source, row]
        date = ''
        due_rows = []
        for following in turn[position:position+2]:
            due = DEADLINE.search(_normalize(following['text']))
            if due and not HYPOTHETICAL.search(_normalize(following['text'])[:due.start()]):
                date = due['date']
                due_rows = [following]
                if following is not row:
                    refs.append(following)
                break
        right = re.sub(r'的英文那页$', '的英文页面', right)
        return _action(owner, '将 '+left.strip()+'直接链接到 '+right.strip(), refs, [row], date, due_rows,
                       status='已交办')
    return None


def _joint_directive(turn, position, row, text):
    match = JOINT_DIRECTIVE.search(text)
    if not match or HYPOTHETICAL.search(text[max(0, match.start()-10):match.start()]):
        return None
    owners = '、'.join([match['first'], match['second']])
    focus = re.sub(r'（[^）]{1,20}）', '', match['focus'])
    refs = [row]
    task = '从'+focus+'入手开展合作'
    if position:
        previous = turn[position-1]
        prior = _normalize(previous['text'])
        if re.search(r'网页[^。！？]{0,20}连(?:到|接至)机器可读(?:的)?格式', prior):
            task = '从'+focus+'入手，处理网页到机器可读格式的链接标注'
            refs.insert(0, previous)
    return _action(owners, task, refs, [row], status='已交办')


def _dated_request(row, text, people, pattern):
    if pattern is None or not re.search(r'请|麻烦', text):
        return None
    for clause in re.split(r'[。；！？]', text):
        request = pattern.search(clause)
        if not request or HYPOTHETICAL.search(clause[:request.start()]):
            continue
        task = re.split(r'[，,]|好不好|可以吗|请问|谢谢', request['task'])[0]
        if SUBMIT.search(task) and len(task) <= 50:
            return _action(people[request['owner']], task, [row], [row], request['date'], [row], status='已交办')
    return None


def _row_action(turn, position, row, text, people, dated_pattern):
    linked = _joint_directive(turn, position, row, text) or _directive_with_link(turn, position, row, text, people)
    if linked:
        return linked
    explicit = _dated_request(row, text, people, dated_pattern)
    if explicit:
        return explicit
    owner = _surname_and_given(_normalize(row['speaker']))
    if not owner:
        return None
    handoff = REVISION_HANDOFF.search(text)
    if handoff:
        return _action(owner, '更正'+handoff['item']+'后送交'+handoff['target'], [row], [row], status='已承诺')
    lead = DESIGNATION.search(text)
    if lead and lead['owner'] in people and not HYPOTHETICAL.search(text[max(0, lead.start()-12):lead.start()]):
        return _action(people[lead['owner']], '带领'+lead['group'], [row], [row], status='已交办')
    assigned = ASSIGNED_SUPPLEMENT.search(text)
    if assigned and not HYPOTHETICAL.search(text[max(0, assigned.start()-12):assigned.start()]):
        if assigned['owner'] == '主席':
            owner = people.get('主席', '主席')
        return _action(owner, '作补充说明', [row], [row], assigned['occasion'], [row], status='已承诺')
    supplement = SELF_SUPPLEMENT.search(text) or SUPPLEMENT_FIRST.search(text)
    if supplement and not HYPOTHETICAL.search(text[max(0, supplement.start()-15):supplement.start()]):
        words = supplement.groupdict()
        if words.get('verb') or words.get('second') in ('补充', '说明') or supplement.re is SUPPLEMENT_FIRST:
            return _action(owner, '在'+supplement['occasion']+'作补充说明', [row], [row], status='已承诺')
    return None


def _accepted_proposal(rows, position, row, text, people):
    request = ADDRESSED_PROPOSAL.search(text)
    if not request:
        return None
    role = request['role'].removesuffix('委员')
    candidates = {name for name in people.values() if name == role or (len(role) == 1 and name.startswith(role))}
    response = next((peer for peer in rows[position+1:position+4] if peer['turn'] != row['turn']), None)
    if not response or not ACCEPTANCE.fullmatch(_normalize(response['text'])):
        return None
    owner = _surname_and_given(_normalize(response['speaker']))
    if owner not in candidates:
        return None
    preceding = [
        source for source in rows[max(0, position-4):position]
        if _surname_and_given(_normalize(source['speaker'])) == owner
    ]
    for source in reversed(preceding):
        subject = re.search(r'(?:把|将)(?:相关的)?(?P<topic>[^，,。！？]{2,16}?)的(?:思维|方案|做法|考虑)'
                            r'\s*(?:能够|可以|加以)?整合', _normalize(source['text']))
        if subject:
            return _action(owner, '就整合'+subject['topic']+'另提提案',
                           [source, row, response], [row, response], request['date'], [row], status='已交办')
    return _action(owner, '就刚才讨论的事项另提提案', [row, response],
                   [row, response], request['date'], [row], status='已交办')


def _row_pending(row, text):
    disposition = DISPOSITION.search(text)
    if disposition:
        condition = disposition['condition'].replace('前就', '前')
        result = re.sub(r'^(?:我们)?(?:在这次|这次|本次)?(?:就)?', '', disposition['result'])
        timing = '本次' if re.search(r'这次|本次', disposition['result']) else ''
        return _pending('如在'+condition+'，'+timing+'即'+result, row)
    timer = TIMER.search(text)
    if timer:
        earlier = text[:timer.start()]
        item = '书面报告的' if '书面报告' in earlier else ''
        task = item+'期限从'+timer['record']+'后开始计算'
        delivery = re.search(r'先(?:把)?(?P<item>资料|材料|报告)?送给(?P<recipient>'+ACTOR+r'|[^，,]{2,16}委员)'
                             r'[，,](?:然后|再)副知(?P<copy>'+ACTOR+r')', text[timer.end():])
        if delivery:
            task += '，先送交'+delivery['recipient']+'，再副知'+delivery['copy']
        return _pending(task, row)
    return None


def actions_and_pending(rows):
    """Keep explicit assignments, self-commitments and operative conditions."""
    people = _known_people(rows)
    candidates = '|'.join(map(re.escape, sorted(people, key=lambda token: (-len(token), token))))
    dated_pattern = re.compile(
        r'(?:请|麻烦)\s*(?P<owner>'+candidates+r')\s*[，,]?\s*(?:可以|能否)?\s*'
        r'(?P<date>'+DATE+r')\s*(?:再|要|请|另外|另行|单独|就)?\s*(?P<task>.+)'
    ) if candidates else None
    positions = {row['id']: position for position, row in enumerate(rows)}
    turns = {}
    for row in rows:
        turns.setdefault(row['turn'], []).append(row)
    actions = []
    pending = []
    for turn in turns.values():
        for position, row in enumerate(turn):
            text = _normalize(row['text'])
            task = (_row_action(turn, position, row, text, people, dated_pattern)
                    or _accepted_proposal(rows, positions[row['id']], row, text, people))
            if task and not any(item['owner'] == task['owner'] and item['task'] == task['task'] for item in actions):
                actions.append(task)
            issue = _row_pending(row, text)
            if issue and not any(item['text'] == issue['text'] for item in pending):
                pending.append(issue)
    return actions, pending
