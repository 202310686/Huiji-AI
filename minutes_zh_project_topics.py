"""Source-grounded subject and discussion tracks for technical project meetings."""

import re

from minutes_zh_long_editorial import VARIANTS


_NORMAL = VARIANTS.copy()
_NORMAL.update(str.maketrans('後麽麼線護簡單審簽領隊務費國驗欄舊橋備負編輯', '后么么线护简单审签领队务费国验栏旧桥备负编辑'))
_SUBJECT = re.compile(
    r'(?=(?:讨论|建设|推进|改善|改进|介绍|整个|本次|这个|本项目|上线|回顾|筹备|改造|^|[，。；：])'
    r'\s*[「“《]?(?P<name>[\u3400-\u9fffA-Za-z0-9]{2,16}?(?:平台|系统|项目|工程|网站|产品|工具))'
    r'(?=[」”》\s，。；：、为是的中正将要改建升需上线整既]|$))'
)
_SUBJECT_PREFIX = re.compile(r'^(?:(?:我们|目前|本次|新版的|新版|旧版的|原有的|原有|既有的|既有|现行的|现行|相关的|相关|新的|其他的|一个|各个|所有的|全国最大的|全国最大|全国的|全国|这个|那个|整个|讨论|建设|推进|改善|回顾|介绍|更新))+')
_GENERIC_SUBJECT = re.compile(r'^(?:(?:新版|新版的|各|各类|前台|后台|后端|前端|上线|调整|行政|业务|办公|资讯|技术|信息|现有|整合|管理|测试|申请|开放|统一|申请整合|一站式服务){0,4})(?:平台|系统|项目|工程|网站|产品|工具)$')
_GENERIC_ACTIVITY = re.compile(r'接入|介接|对接|联调|开发|部署|上线|升级|改版|验收|排期|封测|测试')
_REVISION = re.compile(r'改造|升级|精进措施|改进措施|改善方向|改版|改善(?:这个)?系统|改(?:善)?这个系统')


# Each subpoint needs a local conjunction of cues. The wording describes what
# the group discussed, so a suggestion or option remains a discussion.
_TRACKS = (
    ('系统对接与过渡方案', '系统对接', (
        (r'API|接口', r'对接|介接|整合|串接|读写|前端|后端|调用|文[档件]',
         '讨论如何通过 API 接入现有系统。'),
        (r'保留|维持|不要改|不改', r'旧版|现有路径|原有路径|现有的路径|原有介面|网站介面|现有界面',
         '比较保留旧版入口作为过渡方案的可行性。'),
        (r'采购|招标', r'经费|预算|金额|时程|时间|程序',
         '评估采购程序、经费或工期对方案实施的影响。'),
    )),
    ('申请流程与业务规则', '业务流程', (
        (r'申请(?:表单|流程|内容|欄位|栏位)|(?:流程|表单|栏位).{0,9}申请',
         r'审查|审核|修改|弹性|自订|自行|调整|必填|附[档件]|补件',
         '讨论各系统的申请表单和后续处理如何衔接。'),
        (r'会员制|领队', r'抽签|中签|多笔订单|公平性',
         '讨论会员和领队规则，以及重复申请对抽签公平性的影响。'),
        (r'申请完成|申请完[了后之]?|申办完成', r'进度|查[询看]|补件|下载|审查|通知',
         '梳理申请提交后，前台需要提供哪些后续服务。'),
    )),
    ('双语页面与内容维护', '双语支持', (
        (r'英文版|英文翻译|机器翻译|自动翻译|中英文|双语', r'网页|网站|按钮|页面|页签|公告|法规',
         '讨论英文页面和原站内容如何维护。'),
        (r'公告|法规', r'机器翻译|自动翻译|中英文.{0,2}对照',
         '讨论公告和法规等内容的翻译方式。'),
    )),
    ('分阶段测试与上线', '分阶段上线', (
        (r'封测|封闭测试|closed beta|试用|易用性测试|有限.{0,4}测试',
         r'公开|上线|使用者|用户|测试者',
         '讨论有限用户测试和公开上线的先后安排。'),
        (r'验收', r'开发|前端|后端|接口|API|上线',
         '梳理系统开发与验收安排。'),
    )),
    ('交付范围与资源安排', '交付安排', (
        (r'交付|里程碑|排期', r'人手|工期|预算|资源|依赖|范围|顺序',
         '讨论交付范围和进度，并评估资源或依赖对执行的影响。'),
        (r'验收标准|验收条件|验收用例', r'交付|测试|复测|缺陷|上线',
         '讨论交付验收所需的测试与检查。'),
    )),
    ('部署风险与运维安排', '部署与运维', (
        (r'发布|部署|切换|上线', r'回滚|回退|灰度|监控|故障|权限',
         '讨论部署时的故障处理或运行保障。'),
        (r'资安|安全检测|安全测试|权限|隐私', r'系统|网站|平台|资料|数据|账号',
         '讨论系统运行中的安全、权限或数据保护要求。'),
    )),
)


def _normalized(text):
    return text.translate(_NORMAL)


def _subject(rows, text):
    candidates = []
    for index, sentence in enumerate(text[:24]):
        for match in _SUBJECT.finditer(sentence):
            name = _SUBJECT_PREFIX.sub('', match['name'])
            if len(name) < 4 or _GENERIC_SUBJECT.fullmatch(name) or re.search(
                r'目前|希望|各位|还[有是]|主要|没有|今天|谢谢|就|的|来说|打开|现有|参加', name
            ):
                continue
            occurrences = [row['id'] for row, normalized in zip(rows, text) if name in normalized]
            prefix = sentence[match.start():match.start('name')]
            explicit = match.start() == 0 or bool(re.search(r'讨论|介绍|整个|本项目|建设', prefix))
            if not explicit and len(occurrences) < 2:
                if not re.match(r'[是为].{0,26}(?:重要|主要|重点|核心).{0,8}(?:项目|工作|目标)', sentence[match.end('name'):]):
                    continue
            descriptive = bool(re.search(r'申请|办理|预订|预约|管理|监测|控制|服务|交易|报送|加工|教育|开发', name[:-2]))
            score = 4 * descriptive + 2 * explicit + min(len(occurrences), 4) - index / 15
            candidates.append((score, name, list(dict.fromkeys([rows[index]['id'], *occurrences]))[:3]))
    return max(candidates, default=(0, '', []), key=lambda item: item[0])[1:]


def _support(rows, sentences, first, second):
    """Find the two cues together, or in neighboring turns of the conversation."""
    left = re.compile(first, re.IGNORECASE)
    right = re.compile(second, re.IGNORECASE)
    pairs = []
    for index, sentence in enumerate(sentences):
        if not left.search(sentence):
            continue
        lo = max(index - 2, 0)
        hi = min(index + 3, len(rows))
        for other in range(lo, hi):
            if (abs(rows[index]['turn'] - rows[other]['turn']) <= 2
                    and right.search(sentences[other])):
                refs = tuple(sorted({index, other}))
                if refs not in pairs:
                    pairs.append(refs)
    return sorted(pairs, key=lambda pair: (len(pair), pair[0]))


def _describe(rows, sentences):
    topics = []
    for title, short, subpoints in _TRACKS:
        details = []
        refs = set()
        matched = set()
        for first, second, wording in subpoints:
            sources = _support(rows, sentences, first, second)
            if sources:
                details.append(wording)
                refs.update(sources[0])
                matched.update(i for pair in sources for i in pair)
        # Independent mentions are needed even for a single matching subpoint.
        if len({rows[i]['turn'] for i in matched}) < 2:
            continue
        evidence = [rows[i] for i in sorted(refs)]
        topics.append((short, dict(
            title=title, text=''.join(details), source_ids=[row['id'] for row in evidence],
            start=next((row['start'] for row in evidence if row['start'] is not None), None),
            editorial_origin='project_source', evidence=[row['text'] for row in evidence],
        )))
    return topics


def analyze(rows):
    if len(rows) < 16:
        return None
    sentences = [_normalized(row['text']) for row in rows]
    name, refs = _subject(rows, sentences)
    if not name or len({row['turn'] for row, txt in zip(rows, sentences) if _GENERIC_ACTIVITY.search(txt)}) < 5:
        return None
    topics = _describe(rows, sentences)
    if len(topics) < 3:
        return None
    short_titles = [short for short, _ in topics]
    project_scope = [short for short in ('系统对接', '分阶段上线', '交付安排', '部署与运维') if short in short_titles]
    headings = project_scope[:2] or short_titles[:1]
    entries = [entry for _, entry in topics]
    revision = next((row for row, txt in zip(rows[:24], sentences[:24])
                     if name in txt and _REVISION.search(txt)), None)
    if revision:
        refs.append(revision['id'])
    subject = name + ('改造' if revision and not name.endswith(('改造', '升级')) else '')
    summary = f'会议围绕{subject}展开，讨论了' + '、'.join(short_titles[:-1]) + '及' + short_titles[-1] + '。'
    return dict(
        report_title=subject + ('：' if revision else '') + '与'.join(headings) + '会议纪要', summary=summary,
        discussion_items=entries, title_source_ids=sorted(set(refs).union(
            ref for short, entry in topics if short in headings for ref in entry['source_ids']
        )), summary_source_ids=sorted(set(refs).union(
            ref for entry in entries for ref in entry['source_ids']
        )),
    )


def model_packet(rows):
    """Choose a complete local clause with a concrete, reusable project cue."""
    first, second, _ = _TRACKS[0][2][0]
    sentences = [_normalized(row['text']) for row in rows]
    selected = []
    for refs in _support(rows, sentences, first, second):
        if len(refs) != 1:
            continue
        index = refs[0]
        sentences_original = re.split(r'[。！？；]', rows[index]['text'])
        for sentence in sentences_original:
            clauses = re.split(r'[，,]', sentence.strip())
            windows = [clause for clause in clauses]
            windows.extend('，'.join(clauses[i:i+2]) for i in range(len(clauses)-1))
            for span in windows:
                normalized = _normalized(span)
                if not (18 <= len(span) <= 85 and re.search(first, normalized, re.I)
                        and re.search(second, normalized, re.I)):
                    continue
                if re.search(r'例[如子]|比如|比方|（笑）|假装|如果|假设|也许|不必|不用|不需要|不会', normalized):
                    continue
                score = 2 * len(set(re.findall(second, normalized, re.I))) + min(len(span), 55) / 55
                selected.append((rows[index]['id'], span, score))
    return [max(selected, key=lambda item: item[2])] if selected else []
