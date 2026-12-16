"""Bounded Chinese editorial summaries for general long meetings."""
import json
import re

from minutes_concise import source_risks

VERSION = 'cpu-long-evidence-zh-editorial-v2'
PROJECT_VERSION = 'cpu-long-evidence-zh-project-v1'
SOURCE_BUDGET = 476
GROUP_LIMIT = 7
FORMAL_TITLE_MAX = 11
FORMAL_TEXT_MAX = 22
SYSTEM = (
    '按编号整理会议原话。title写中性议题，text用一句简体中文，以“讨论了”开头。'
    '只写本组依据支持的要点，保留提议、估计、质疑和条件。指控改写为待讨论的疑问，标题不写指控。'
    '省略姓名、日期、数值、责任人和承诺。依据不足时两字段均写空字符串。'
)

NOISE = re.compile(
    r'^(?:(?:好(?:的|吧|啊)?|对(?:的|吧|啊)?|是(?:的|吧|啊)?|行|可以|没问题|收到|明白|'
    r'了解|谢谢(?:大家)?|辛苦了|没听清)[，、。！？,.!?\s]*)+$'
)
FILLER = re.compile(r'^(?:(?:然后呢?|那个|这个|就是说|对了?|好的?|我觉得|就是)[，、,\s]+)+')
SIDE_CHAT = re.compile(r'^(?:大家)?(?:能|还)?(?:听得见吗|听得清吗|听得见吧|听得到吗|看得到吗|看得见吗)[？?]?$')
TOPICS = re.compile(
    r'工作需求|交付范围|交付流程|验收标准|验收条件|验收用例|验收方案|测试方案|测试结果|'
    r'上线方案|上线时间|发布流程|产品方案|需求范围|项目进度|项目预算|资源配置|数据口径|'
    r'数据质量|使用反馈|客户反馈|故障排查|培训安排|人员配置|责任分工|风险评估|销售计划|'
    r'销售比例|营业额|销售额|配送范围|配送门槛|配送条件|促销方案|促销政策|陈列调整|'
    r'门店经营|库存管理|库存清理|试用装|导出格式|语音转写|说话人|可追溯性|识别准确率|'
    r'开业|促销|配送|下架|清仓|出清|清理|淘汰|冷藏|陈列|物流|库存|客流|门店|会员|'
    r'果蔬|糕点|烘焙|蛋糕|日化|采购|生产|制造|装修|报价|优惠|销售|售后|运维|'
    r'交付|验收|联调|复测|测试|质检|培训|工单|合同|接口|报表|预算|排期|审批|上报|'
    r'试点|试用|演示|整改|上线|复盘|部署|性能|故障|缺陷|兼容性|权限|供应商|'
    r'隐私|回归验证|反馈渠道|数据来源|设备选型|设备安装|社会影响力|公私协力|跨部门交流|'
    r'评审机制|评审标准|评价指标|团队辅导|资源厂商|云端资源|运算资源|成果展示|数据治理|资料治理|'
    r'报名流程|参赛资格|团队报名|辅导|评审|议程|帐号|账号|云端|决赛|'
    r'投资人保护|公司治理|资本市场|代表诉讼|解任诉讼|救济|不动产|财政划分|财政收支|'
    r'统筹分配|财政分配|税收|补助|基金|拨款|财务'
)
FALLBACK_FOCUS = re.compile(
    r'参与式预算|预算额度|叙奖(?:的)?权限|英文页面|英文那一页|网页亲和力|主计资料更正|资料要作更正|'
    r'利害关系人.{0,2}意见|数位服务政府指引|跨国标准|国际标准|结构化处理|民间捐助|'
    r'审批权限|签署条件|问题复测|品牌陈列|物料补充|培训考核|开放数据'
)
FOCUS_LABELS = {'资料要作更正':'资料更正','英文那一页':'英文页面','叙奖的权限':'叙奖权限'}
SIGNALS = re.compile(
    r'建议|考虑|提议|想法|设想|可能|估计|预计|是否|能否|待核实|待确认|要不要|'
    r'如果|前提|条件|只要|否则|超过|未达到|达到|原因|问题|影响|结果|变化|比较'
)
QUALIFIERS = (
    (re.compile(r'建议|提议|考虑|设想|拟议|想法'), '建议', r'建议|提议|考虑|设想|拟议|想法'),
    (re.compile(r'希望|争取|力争|尽量'), '目标设想', r'希望|争取|力争|尽量|目标'),
    (re.compile(r'估计|预计|可能|或许|大约|大概|推测|猜测'), '估计', r'估计|预计|可能|或许|大约|大概|推测'),
    (re.compile(r'是否|能否|要不要|待确认|待明确|待核对|待核实|暂未确定|能不能|有没有|[？?]'),
     '待确认的问题', r'是否|能否|待确认|待明确|待核对|待核实|问题|疑问|选择'),
    (re.compile(r'如果|要是|只要|否则|前提|条件|(?:达到|超过|收到).{0,12}(?:后|再|才)'),
     '适用条件', r'如果|要是|只要|否则|前提|条件|(?:达到|超过|收到).{0,12}(?:后|再|才)'),
    (re.compile(r'例如|比如|举例'), '示例', r'例如|比如|示例|举例'),
)
DATE = re.compile(
    r'今天|明天|后天|昨天|本周|这周|下周|上周|周[一二三四五六日天末]|'
    r'月[初中末底]|年[初中末底]|季度|[上下本这](?:个?月|半年|年度)|'
    r'(?:\d+|[零〇一二两三四五六七八九十百]+)(?:年|月|日|号|[天周]|点钟)'
)
COMMITMENT = re.compile(
    r'决定|拍板|批准|通过了|达成(?:共识|一致)|一致同意|确认了|已(?:经|确认|通过|完成|落实|'
    r'交付|解决|取消|达成|批准)|(?<!未)确定了|承诺|确保|保证|务必|必须|要求|明确了|负责|牵头|'
    r'跟进人|对接人|发言人|指派|分派|交由|安排给|将于|将会|将由|定于|定在|如期|届时|'
    r'由.{1,10}(?:执行|提交|统筹|协调|落实|推进|处理|对接|跟进|审核|整理)|'
    r'届满|按期|截止|最迟|不晚于|之前完成|按时|^[^，。]{2,5}(?:指出|提出|认为|表示)'
)
CLAIM = re.compile(
    r'提升|提高|上涨|上升|下调|下降|下跌|延长|缩短|增加|减少|取消|维持|恢复|降低|获批|启用|'
    r'变更|优化|缺少|缺乏|不足|延期|提前|推迟|导致|引发|促成|改善|扩大|缩小|切换|停用'
)
ALLEGATION = re.compile(
    r'(?:未依|未按|未遵守|未遵循|不符合|违反|违背|绕过).{0,10}(?:条例|法规|法律|授权|法定|合规|规定|程序)|'
    r'(?:未经|没有|并无|缺少|缺乏|欠缺|未获|未取得|未得到).{0,8}(?:法源|法[定律规]依据|授权)|'
    r'(?:条例|法规|规定|法律).{0,7}(?:并未|未曾|没有|未|无)授权|'
    r'(?:授权(?:范围)?|法[定律规]依据)(?:不足|缺位|缺失|存在瑕疵)|超越授权|越权|违规|违法|违宪|'
    r'不合法|不合规|无权|擅自|非法|'
    r'舞弊|徇私|欺诈|伪造|侵占|挪用|谎报'
)
CONCERN_SCOPE = re.compile(r'质疑|疑虑|疑问|是否|有无|能否|依据|合规性')
BUDGET_AUTHORITY = re.compile(r'预算|编列经费')
LEAD = re.compile(r'^(?:会议)?(?:讨论了?|介绍了?|回顾了?|交流了?|梳理了?|提到|涉及|围绕)')
DATE_OR_ROLE = re.compile(r'同学|同事|老师|经理|总监|主管|主任|组长|先生|女士')
TOKEN = re.compile(r'[A-Za-z][\w.+-]*', re.ASCII)
GENERIC = re.compile(r'^(?:会议|事项|议题|工作|业务|相关|内容|讨论|其他|重点|安排|情况|沟通|问题|总结|方案|进展|建议|回顾|管理|主要|有关|分析|概况)+$')

# Compare frequent transcript variants without editing the actual evidence.
VARIANTS = str.maketrans({
    '這': '这', '個': '个', '會': '会', '議': '议', '題': '题', '說': '说', '關': '关',
    '於': '于', '為': '为', '與': '与', '後': '后', '發': '发', '現': '现', '過': '过',
    '來': '来', '讓': '让', '對': '对', '應': '应', '聽': '听', '見': '见', '嗎': '吗',
    '請': '请', '謝': '谢', '討': '讨', '論': '论', '則': '则', '認': '认', '確': '确',
    '預': '预', '慮': '虑', '點': '点', '斷': '断', '結': '结', '復': '复', '測': '测',
    '試': '试', '軟': '软', '體': '体', '國': '国', '網': '网', '帳': '帐', '號': '号',
    '雲': '云', '運': '运', '廠': '厂', '資': '资', '數': '数', '驗': '验', '據': '据',
    '學': '学', '計': '计', '畫': '画', '門': '门', '團': '团', '隊': '队', '協': '协',
    '參': '参', '賽': '赛', '評': '评', '審': '审', '輔': '辅', '導': '导', '響': '响',
    '際': '际', '達': '达', '險': '险', '準': '准', '時': '时', '間': '间', '員': '员',
    '責': '责', '項': '项', '進': '进', '釋': '释', '輸': '输', '處': '处', '錄': '录',
    '顯': '显', '樂': '乐', '齡': '龄', '態': '态', '張': '张', '劉': '刘', '陳': '陈',
    '臺': '台', '灣': '湾', '務': '务', '報': '报', '變': '变', '動': '动', '機': '机',
    '優': '优', '擇': '择', '終': '终', '開': '开', '實': '实', '隨': '随', '條': '条',
    '預': '预', '權': '权', '規': '规', '違': '违', '憲': '宪', '編': '编', '質': '质',
    '偽': '伪', '謊': '谎', '無': '无', '獲': '获', '繞': '绕', '訟': '讼', '護': '护',
    '劃': '划', '統': '统', '籌': '筹', '濟': '济', '財': '财', '補': '补', '撥': '拨',
})


def _clauses(row):
    from minutes_cpu_long import clean

    qualifier = ''
    for clause in re.findall(r'[^。！？!?，,、；;]+[？?]?', clean(row['text'])):
        clause = FILLER.sub('', clause.strip())
        normalized = clause.translate(VARIANTS)
        if 2 <= len(clause) < 5 and any(pattern.fullmatch(normalized) for pattern, _, _ in QUALIFIERS):
            qualifier = clause + '，'
            continue
        if (len(clause) >= 5 and not NOISE.fullmatch(normalized) and not SIDE_CHAT.fullmatch(normalized)
                and re.search(r'[\u3400-\u9fffA-Za-z]', clause)):
            yield qualifier + clause
            qualifier = ''


def _terms(text):
    return set(TOPICS.findall(text.translate(VARIANTS)))


def _signal(text):
    return 4 * len(_terms(text)) + 2 * bool(SIGNALS.search(text.translate(VARIANTS))) + min(len(text), 40) / 20


def _samples(group, selected, budget):
    ranks = {}
    for rank, item in enumerate(selected):
        for source_id in item['source_ids']:
            ranks.setdefault(source_id, max(1, 6 - rank))

    choices = []
    for row in group:
        clauses = list(_clauses(row))
        for position, clause in enumerate(clauses):
            if len(clause) > budget:
                continue
            candidates = [clause]
            if position:
                joined = clauses[position - 1] + '，' + clause
                if len(joined) <= budget:
                    candidates.append(joined)
            for sample in candidates:
                score = _signal(sample) + ranks.get(row['id'], 0) * 0.4
                choices.append((row['id'], sample, score))

    if not choices:
        return []
    first = max(choices, key=lambda entry: entry[2])
    samples = [first]
    space = budget - len(first[1])
    alternatives = [
        entry for entry in choices
        if len(entry[1]) <= space and entry[1] not in first[1] and first[1] not in entry[1]
        and (entry[0] != first[0] or not _terms(entry[1]) & _terms(first[1]))
    ]
    if alternatives:
        other = max(alternatives, key=lambda entry: entry[2])
        samples.append(other)
    return sorted(samples, key=lambda entry: entry[0])


def _packets(parts):
    parts = parts[:GROUP_LIMIT]
    budget = SOURCE_BUDGET // max(1, len(parts))
    return [_samples(group, selected, budget) for group, selected in parts]


def _model_packets(packets, formal_outcomes):
    eligible = {i: packet for i, packet in enumerate(packets) if packet}
    if not eligible:
        return {}
    if not formal_outcomes:
        slots = list(eligible)
        if len(slots) > 3:
            slots = [slots[0], slots[len(slots)//2], slots[-1]]
        return {i: eligible[i] for i in slots}

    # Outcome sections already carry decisions and follow-ups. Supplement them
    # with the strongest coherent discussion passage and one distinct passage.
    ranked = sorted(((i, max(packet, key=lambda sample: sample[2])) for i, packet in eligible.items()),
                    key=lambda entry: -entry[1][2])
    first, strongest = ranked[0]
    themes = _terms(strongest[1])
    selected = {first: [strongest]}
    for i, sample in ranked[1:]:
        other = _terms(sample[1])
        if themes and other and not themes & other and sample[2] >= 5:
            selected[i] = [sample]
            break
    return dict(sorted(selected.items()))


def build_request(rows, parts, model, *, formal_outcomes=False):
    packets = list(_model_packets(_packets(parts), formal_outcomes).values())
    content = '\n'.join(
        f'{i}. ' + ' / '.join(text for _, text, _ in packet)
        for i, packet in enumerate(packets, 1)
    )
    item = dict(type='object', properties=dict(
        title=dict(type='string', maxLength=FORMAL_TITLE_MAX if formal_outcomes else 15),
        text=dict(type='string', maxLength=FORMAL_TEXT_MAX if formal_outcomes else 38)),
        required=['title', 'text'], additionalProperties=False)
    schema = dict(type='object', properties=dict(zh_topics=dict(
        type='array', items=item, minItems=len(packets), maxItems=len(packets))),
        required=['zh_topics'], additionalProperties=False)
    return dict(model=model, messages=[dict(role='system', content=SYSTEM), dict(role='user', content=content)],
                format=schema, think=False, stream=True, options=dict(
                    num_ctx=8192, num_predict=(43 if formal_outcomes else 64)*len(packets)+12,
                    num_thread=4, temperature=0, seed=0, num_gpu=0))


def _read_response(raw, result, count):
    if not result.get('done') or result.get('done_reason') == 'length':
        raise ValueError('议题摘要输出未完整结束。')
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) != {'zh_topics'}:
        raise ValueError('议题摘要结构无效。')
    items = data['zh_topics']
    if not isinstance(items, list) or len(items) != count:
        raise ValueError('议题摘要数量与原文分组不符。')
    return items


def _unsupported_terms(text, support):
    terms = set(TOPICS.findall(text)) | set(CLAIM.findall(text)) | set(TOKEN.findall(text))
    return any(term.lower() not in support.lower() for term in terms)


def _editorial_item(item, packet, indexed, participants, *, formal_outcomes=False):
    from minutes_cpu_long import grams

    if not isinstance(item, dict) or set(item) != {'title', 'text'}:
        return None
    title, text = item['title'], item['text']
    if not isinstance(title, str) or not isinstance(text, str):
        return None
    title = title.strip(' 。')
    text = text.strip().rstrip('。')
    joined = (title + ' ' + text).translate(VARIANTS)
    max_title, max_text = (FORMAL_TITLE_MAX, FORMAL_TEXT_MAX) if formal_outcomes else (15, 38)
    if not 4 <= len(title) <= max_title or not 11 <= len(text) <= max_text or not LEAD.match(text):
        return None
    if GENERIC.fullmatch(title.translate(VARIANTS)) or re.search(r'[\r\n。！？!?：:；;]', joined):
        return None
    if DATE.search(joined) or DATE_OR_ROLE.search(joined) or COMMITMENT.search(joined) or re.search(r'\d', joined):
        return None
    if ALLEGATION.search(joined):
        return None
    if any(name in joined for name in participants):
        return None

    snippets = [sample.translate(VARIANTS) for _, sample, _ in packet]
    support = '。'.join(snippets)
    title_keys = grams(title.translate(VARIANTS))
    body = LEAD.sub('', text.translate(VARIANTS), count=1)
    source_has_allegation = bool(ALLEGATION.search(support))
    if source_has_allegation and not CONCERN_SCOPE.search(body):
        return None
    body_keys = grams(body)
    source_keys = grams(support)
    if not title_keys or len(title_keys & source_keys) < max(2, (len(title_keys) + 2) // 3):
        return None
    if len(body_keys & source_keys) < max(3, (len(body_keys) + 2) // 3) or _unsupported_terms(joined, support):
        return None
    if any(body in s for s in snippets) or any(
        len(s) >= 12 and s in body for s in snippets
    ):
        return None
    for pattern, label, wording in QUALIFIERS:
        if (pattern.search(body) and not pattern.search(support)
                and not (source_has_allegation and label == '待确认的问题')):
            return None
        if pattern.search(support) and not re.search(wording, joined):
            return None
    refs = sorted({source_id for source_id, _, _ in packet})
    if source_risks(dict(title=title, text=text, refs=refs), indexed.values()):
        return None
    return _topic(title, text + '。', refs, indexed, origin='model')


def _topic(title, text, refs, indexed, *, origin='lexical'):
    evidence = [indexed[source_id] for source_id in refs]
    start = next((row['start'] for row in evidence if row['start'] is not None), None)
    return dict(title=title, text=text, source_ids=refs, start=start, editorial_origin=origin,
                evidence=[row['text'] for row in evidence])


def _source_item(packet, indexed, participants):
    terms = {}
    for source_id, sample, score in packet:
        normalized = sample.translate(VARIANTS)
        if ALLEGATION.search(normalized) and BUDGET_AUTHORITY.search(normalized) and '授权' in normalized:
            return _topic('预算编列的授权依据', '讨论了预算编列的授权依据，发言涉及合规性疑问。',
                          [source_id], indexed)
        focus = FALLBACK_FOCUS.findall(normalized)
        labels = [FOCUS_LABELS.get(term,term.replace('的意见','意见')) for term in focus]
        named = labels or TOPICS.findall(normalized)
        for term in dict.fromkeys(named):
            if any(name in term for name in participants):
                continue
            terms.setdefault(term, []).append((source_id, sample, score))
    if not terms:
        return None
    ranked = sorted(terms, key=lambda term: (
        not bool(FALLBACK_FOCUS.search(term) or term in FOCUS_LABELS.values() or term=='利害关系人意见'),
        -len(terms[term]), -max(row[2] for row in terms[term]), -len(term)))
    primary = ranked[0]
    selected = [primary]
    primary_samples = {(row[0], row[1]) for row in terms[primary]}
    for term in ranked[1:]:
        if term in primary or primary in term:
            continue
        if any((source_id, sample) in primary_samples for source_id, sample, _ in terms[term]):
            selected.append(term)
            break
    matches = [row for term in selected for row in terms[term]]
    support = '。'.join(row[1] for row in matches).translate(VARIANTS)
    refs = sorted({row[0] for row in matches})
    title = '与'.join(selected) if len(selected) == 2 else primary + '讨论'
    qualifiers = [label for pattern, label, _ in QUALIFIERS if pattern.search(support)]
    if ALLEGATION.search(support):
        qualifiers.append('合规性疑问')
    tail = '，其中提及' + '、'.join(qualifiers) if qualifiers else ''
    return _topic(title, '讨论了' + '和'.join(selected) + tail + '。', refs, indexed)


def _similar(first, second):
    from minutes_cpu_long import grams

    if first['title'] == second['title']:
        return True
    a, b = grams(first['title']), grams(second['title'])
    return min(len(a), len(b)) >= 4 and len(a & b) / min(len(a), len(b)) >= 0.8


def _render_topics(rows, packets, items, omitted=0, *, model_packets=None, formal_outcomes=False):
    indexed = {row['id']: row for row in rows}
    participants = {row['speaker'].translate(VARIANTS) for row in rows if len(row['speaker']) >= 2}
    topics = []
    fallback = 0
    for i, (packet, item) in enumerate(zip(packets, items)):
        topic = None
        if item is not None:
            supplied = model_packets.get(i, packet) if model_packets is not None else packet
            topic = _editorial_item(item, supplied, indexed, participants, formal_outcomes=formal_outcomes)
        if topic is None:
            topic = _source_item(packet, indexed, participants)
            fallback += topic is not None
        if topic is None:
            omitted += 1
        elif not any(_similar(topic, previous) for previous in topics):
            topics.append(topic)
    warnings = []
    if fallback:
        warnings.append(f'{fallback} 组议题摘要仅保留了原文可核对的讨论对象和语气。')
    if omitted:
        warnings.append(f'{omitted} 组发言未找到足以生成摘要的原文依据。')
    return topics, warnings


def fallback_topics(rows, parts):
    """Return source-only discussions and warnings without invoking the model."""
    packets = _packets(parts)
    return _render_topics(rows, packets, [None] * len(packets), len(parts) - len(packets))


def summarize(rows, parts, request, call):
    packets = _packets(parts)
    if not any(packets):
        return [], ['未找到可核对的议题摘要依据。']
    warnings = []
    items = [None] * len(packets)
    schema = request.get('format', {}).get('properties', {}).get('zh_topics', {})
    text_schema = schema.get('items', {}).get('properties', {}).get('text', {})
    formal_outcomes = text_schema.get('maxLength') == FORMAL_TEXT_MAX
    model_packets = _model_packets(packets, formal_outcomes)
    try:
        raw, response = call(request, '概括长会议的主要议题')
        for index,item in zip(model_packets,_read_response(raw,response,len(model_packets))):
            items[index] = item
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
        warnings.append('模型议题摘要未完整生成。')
    topics, review = _render_topics(rows, packets, items, len(parts) - len(packets),
                                   model_packets=model_packets, formal_outcomes=formal_outcomes)
    return topics, warnings + review


def project_request(packet, model):
    fields = dict(title=dict(type='string', maxLength=15),
                  text=dict(type='string', maxLength=38))
    topic = dict(type='object', properties=fields, required=list(fields), additionalProperties=False)
    schema = dict(type='object', properties=dict(zh_project_topic=topic),
                  required=['zh_project_topic'], additionalProperties=False)
    prompt = '按项目原话写中性议题和一句中文概括，text以“讨论了”开头。保留条件，不加人名、日期或承诺。'
    return dict(model=model, messages=[dict(role='system', content=prompt),
                                      dict(role='user', content='。'.join(text for _,text,_ in packet))],
                format=schema, think=False, stream=True, options=dict(
                    num_ctx=8192, num_predict=86, num_thread=4, temperature=0, seed=0, num_gpu=0))


def project_summary(rows, packet, request, call):
    try:
        raw, finish = call(request, '归纳项目背景')
        if not finish.get('done') or finish.get('done_reason') == 'length':
            raise ValueError('项目议题输出未完整结束。')
        item = json.loads(raw)['zh_project_topic']
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
        return None, ['模型议题摘要未完整生成，已保留可核对的项目纪要。']
    indexed = {row['id']:row for row in rows}
    participants = {row['speaker'].translate(VARIANTS) for row in rows if len(row['speaker']) >= 2}
    topic = _editorial_item(item, packet, indexed, participants)
    return topic, []
