"""Source-backed milestones for Chinese software rollout discussions."""

from datetime import date, timedelta
import re

from minutes_zh_long_actions import ACTION_VARIANTS


_VARIANTS = dict(ACTION_VARIANTS)
_VARIANTS.update(str.maketrans('橋開發驗收連結閉測導殼盤擬鏈佈併組', '桥开发验收连结闭测导壳盘拟链布并组'))
_DATE = r'(?:20[0-9]{2}\s*年\s*)?[0-9]{1,2}\s*月\s*[0-9]{1,2}\s*[日号]'
_CLAUSE = r'[^，,。！？；;]'
_FRONT_DEMO = (
    rf'(?:(?P<due>{_DATE})\s*{_CLAUSE}{{0,32}}(?:前端|前台)|(?:前端|前台)\s*(?:在|于)\s*(?P<front_due>{_DATE}))'
    rf'{_CLAUSE}{{0,32}}(?:一个壳|雏形(?:版本)?|演示(?:版|原型)?|原型|样机)'
)
_FRONT_FEEDBACK = (
    rf'(?P<due>{_DATE})\s*(?:前\s*)?(?:请|由|让)\s*(?P<owner>前端(?:团队)?|前台(?:团队)?)'
    rf'\s*{_CLAUSE}{{0,15}}(?:意见|反馈|报告|清单|结果)'
)
_BACKEND = (
    rf'(?P<owner>后端(?:桥接|接口|介接|对接)(?:的)?(?:工项|工作|团队)?)'
    rf'[^。！？]{{0,34}}?(?P<development>{_DATE})\s*(?:前\s*)?(?:要|须|需|应)?'
    rf'\s*(?:完成开发|开发完成|开发完毕)[，,、；;]\s*'
    rf'(?P<acceptance>{_DATE})\s*(?:前\s*)?(?:要|须|需|应)?\s*(?:完成验收|验收完成|验收完毕)'
)
_ANNOUNCEMENT = (
    rf'(?P<due>{_DATE})\s*(?P<owner>{_CLAUSE}{{2,12}}?)\s*(?:要能|将|会|须|应|可以|要)?'
    rf'\s*(?:宣布|公告|公布).{{0,8}}?(?P<relative>明天|次日|隔天|第二天|翌日|{_DATE})'
    rf'\s*(?:将|会|就|即)?\s*(?:开始|启动)?(?:进行)?'
    rf'(?P<scope>[^，,。！？；;]{{0,12}}?(?:封测|封闭测试|内测|限量测试|小范围测试|闭测))'
)
_PUBLIC_TARGET = (
    rf'(?:希望|目标(?:是|为)?|计划(?:是|为)?|拟(?:定为)?)\s*(?:在|于)?\s*(?P<due>{_DATE})'
    rf'\s*(?:前|是|起|可以|能|就|开始|正式|对外|面向|向|所有|全世界|全国|公众|用户|的人|都|开放|可|供){{0,16}}'
    r'(?:上线|开放|使用|可以用|可用|对外发布)'
)
_PUBLIC_LIMIT = rf'(?:不可以|不能|不应|不得|不宜|最迟|最晚)\s*(?:晚于|超过|到|为|是)?\s*(?P<due>{_DATE})'
_FRONT_CLOSEOUT = (
    r'(?:前端|前台)(?:的)?(?:案子|项目|工项|工作|结案|收尾|验收)'
    r'.{0,12}?(?:另行讨论|另作讨论|另议|另外讨论|待定|待确认|尚未确定|再议)'
)
_LINK_AFTER_LAUNCH = (
    rf'(?:等到|待|等)\s*(?P<service>{_CLAUSE}{{2,28}}?)\s*(?:正式)?(?:上线|开放)(?:了|后|之后)?'
    rf'[，,]\s*(?:也|再|就|请|将|把|则|要|麻烦|需要|应|在|同步|把这个|这个){{0,10}}'
    rf'(?P<link>[^，,。！？；;]{{0,16}}?(?:连结|链接|入口|跳转))\s*'
    r'(?:改到|改成|改为|更换|更新|调整|指向|替换|切换)'
)
_SHORT_TERM = (
    r'(?P<plan>Plan\s+[A-Za-z][0-9]*|方案\s*[A-Za-z0-9一二三四五六七八九十甲乙丙丁])'
    r'\s*(?:是|属于|仅用于|作为|只用于)\s*(?:一个|一种)?\s*(?:短期|过渡|临时|应急)'
)


def _norm(text):
    return text.translate(_VARIANTS)


def _find(rows, pattern):
    for row in reversed(rows):
        match = re.search(pattern, _norm(row['text']), flags=re.IGNORECASE)
        if match:
            return row, match
    return None


def _near(rows, anchor, before=0, after=0):
    turn = anchor.get('turn', anchor['id'])
    return [row for row in rows if turn - before <= row.get('turn', row['id']) <= turn + after]


def _deadline(match, key='due'):
    return re.sub(r'\s+', '', match[key])


def _test_start(announcement, relative):
    if re.fullmatch(_DATE, relative):
        return re.sub(r'\s+', '', relative)
    numbers = [int(part) for part in re.findall(r'[0-9]+', announcement)]
    month, day = numbers[-2:]
    if len(numbers) == 2 and (month, day) == (2, 28):
        return relative
    try:
        next_day = date(numbers[0] if len(numbers) == 3 else 2000, month, day) + timedelta(days=1)
    except ValueError:
        return relative
    year = f'{next_day.year}年' if len(numbers) == 3 else ''
    return f'{year}{next_day.month}月{next_day.day}日'


def _item(title, text, *rows, **fields):
    sources = {row['id']: row for row in rows if row}
    return dict(title=title, text=text, source_ids=list(sources),
                evidence=[row['text'] for row in sources.values()],
                start=next((row['start'] for row in sources.values() if row.get('start') is not None), None),
                **fields)


def _action(owner, task, deadline, status, *rows, owner_row=None, deadline_rows=()):
    sources = {row['id']: row for row in rows if row}
    return dict(owner=owner, task=task, deadline=deadline, status=status,
                source_ids=list(sources), evidence=[row['text'] for row in sources.values()],
                field_evidence=dict(task=dict(source_ids=list(sources)),
                                    owner=dict(source_ids=[owner_row['id']] if owner_row else []),
                                    deadline=dict(source_ids=[row['id'] for row in deadline_rows])))


def analyze(rows):
    """Return dated milestones, assignments and unresolved items with original source IDs."""
    backend = _find(rows, _BACKEND)
    announcement = _find(rows, _ANNOUNCEMENT)
    feedback = _find(rows, _FRONT_FEEDBACK)
    if not backend or not (announcement or feedback):
        return None

    timeline = []
    actions = []
    pending = []
    front_demo = _find(rows, _FRONT_DEMO)
    if front_demo:
        row, match = front_demo
        due = _deadline(match, 'due' if match['due'] else 'front_due')
        nearby = _near(rows, row, before=2)
        optional_api = _find(nearby, r'不一定.{0,10}(?:后端的?API|后端接口)')
        task = '准备可演示的前端雏形'
        if optional_api:
            task += '，可暂用未接通后端接口的页面'
        evidence = (row, optional_api[0]) if optional_api else (row,)
        timeline.append(_item('前端雏形', f'{due}准备前端雏形' + ('，接口可暂未接通。' if optional_api else '。'), *evidence))
        actions.append(_action('前端', task, due, '计划', *evidence, owner_row=row, deadline_rows=(row,)))

    row, match = backend
    development = _deadline(match, 'development')
    acceptance = _deadline(match, 'acceptance')
    owner = re.sub(r'(?:的)?(?:工项|工作|团队)$', '', match['owner'])
    timeline.append(_item('后端开发与验收', f'{owner}安排在{development}完成开发，{acceptance}完成验收。', row))
    actions.extend([
        _action(owner, f'完成{owner}开发', development, '已安排', row, owner_row=row, deadline_rows=(row,)),
        _action('未明确', f'完成{owner}验收', acceptance, '已安排', row, deadline_rows=(row,)),
    ])

    if announcement:
        row, match = announcement
        due = _deadline(match)
        test_start = _test_start(due, match['relative'])
        scope = re.sub(r'^(?:一些|有限度的|有限范围的|小范围|限量)+', '', match['scope'])
        start_label = f'次日（{test_start}）' if not re.fullmatch(_DATE, match['relative']) and test_start != match['relative'] else test_start
        timeline.append(_item('公布有限测试安排', f'拟于{due}由{match["owner"]}宣布{start_label}启动限量{scope}。', row))
        actions.append(_action(match['owner'], f'宣布{start_label}启动限量{scope}', due, '计划',
                               row, owner_row=row, deadline_rows=(row,)))
        nearby = _near(rows, row, before=8, after=3)
        manual = _find(nearby, r'手动整合|人工(?:协调|处理|操作|录入|整合|协助)')
        fallback = _find(nearby, rf'{re.escape(due)}.{{0,15}}(?:如果|若|如).{{0,12}}(?:不行|接不通|没接通|未就绪)')
        api = _find(nearby, r'(?:接不上|未接通|未就绪|没接通).{0,22}(?:API|接口)|不一定.{0,10}(?:后端的?API|后端接口)')
        if manual and fallback and api:
            limit_testers = re.search(r'(?:先|仅)(?:开放|邀请|安排)\s*(?P<count>\d+)\s*(?:个)?人(?:参加)?测试', _norm(fallback[0]['text']))
            detail = '后端接口未就绪时，可通过人工协调完成封测中的必要操作'
            if limit_testers:
                detail += f'，也可先缩小测试范围，例如开放{limit_testers["count"]}人测试'
            timeline.append(_item('封测备用流程', detail + '。',
                                  fallback[0], manual[0], api[0], row, decision_category='conditional'))

    if feedback:
        row, match = feedback
        due = _deadline(match)
        issue = re.search(r'API.{0,22}(?:修改|调整)|接口.{0,22}(?:修改|调整)', _norm(row['text']), re.I)
        task = '汇总并提交封测结果'
        refs = [row]
        if announcement:
            refs.append(announcement[0])
        if issue:
            task += '，向后端说明接口接通情况及待调整项'
        timeline.append(_item('封测结果反馈', f'{due}{task}。', *refs))
        actions.append(_action(match['owner'], task, due, '已安排', *refs, owner_row=row, deadline_rows=(row,)))

    anchor = announcement[0] if announcement else (feedback or backend)[0]
    launch_rows = _near(rows, anchor, before=8, after=8)
    public = _find(launch_rows, _PUBLIC_TARGET)
    if public:
        row, match = public
        due = _deadline(match)
        public_limit_rows = [item for item in launch_rows if item['id'] == row['id'] or
                             re.search(r'公众|公开上线|对外开放|全量开放|(?:大家|所有人|全世界的人)都可以(?:来|用)', _norm(item['text']))]
        limit = _find(public_limit_rows, _PUBLIC_LIMIT)
        detail = f'争取于{due}向公众开放'
        refs = [row]
        if limit:
            limit_row, limit_match = limit
            detail += f'，具体日期视测试情况而定，最晚{_deadline(limit_match)}'
            refs.append(limit_row)
        timeline.append(_item('公开上线目标', detail + '。', *refs))

    closeout = _find(_near(rows, backend[0], before=2, after=3), _FRONT_CLOSEOUT)
    if closeout:
        row, _ = closeout
        pending.append(_item('前端收尾', '前端项目验收与结案安排待另议。', row, backend[0],
                             decision_category='deferred', review_required=True))

    link = _find(rows, _LINK_AFTER_LAUNCH)
    if link:
        row, match = link
        nearby = _near(rows, row, before=6, after=2)
        accepted = next((item for item in nearby if item.get('turn', item['id']) == row.get('turn', row['id']) + 1
                         and item.get('speaker') and item['speaker'] != row.get('speaker')
                         and re.fullmatch(r'(?:好|好的|可以|没问题)[。！!\s]*', _norm(item['text']))), None)
        if accepted:
            org = _find(nearby, r'(?P<org>[\u4e00-\u9fff]{2,8}(?:署|局|部门|中心|委员会))\s*'
                        r'(?:将来|未来|目前|现在)?\s*(?:是|负责|主管)')
            org_name = re.sub(r'^(?:所以|那么|此外|关于|至于|还有)+', '', org[1]['org']) if org else ''
            context = f'{org_name}相关页面' if org_name else '相关页面'
            service = re.sub(r'申请(?:的)?(?:许可)?证$', '申请服务', match['service'])
            due = f'{service}上线后'
            task = f'把{context}的链接改到新服务入口'
            refs = (row, accepted, org[0]) if org else (row, accepted)
            timeline.append(_item('更新服务链接', f'{due}，{task}。', *refs, decision_category='conditional'))
            actions.append(_action(accepted.get('speaker') or '未明确', task, due, '条件触发', *refs,
                                   owner_row=accepted if accepted.get('speaker') else None, deadline_rows=(row,)))

    plan = _find(rows, _SHORT_TERM)
    if plan:
        row, match = plan
        continued = _find(_near(rows, row, before=2, after=2),
                          r'后续开发.{0,12}(?:资安检测|安全检测)')
        task = f'{match["plan"]}作为短期安排'
        refs = [row]
        if continued:
            task += '，后续开发和安全检测继续进行'
            refs.append(continued[0])
        timeline.append(_item('过渡方案', task + '。', *refs))

    return dict(timeline=timeline, actions=actions, pending=pending)
