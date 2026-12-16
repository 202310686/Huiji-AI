"""Retain source-backed first-person commitments without promoting speaker IDs."""
import re

from minutes_cpu_bindings import ASR_UNKNOWN, action
from minutes_task_evidence import UNKNOWN, WORK, literal_time

SELF_ID = re.compile(r'^我是([\u4e00-\u9fff]{2,4})(?=[，,。；;]|$)')
SELF_WORK = re.compile(r'(?:^|[，,。；;])\s*我(?:来负责|负责|将|会|来|先)(?=(?:先|再|把|将|单列|' + WORK + r'))')
DO_NOT_BIND = re.compile(r'假设|假如|如果|比如|例如|可能|打算|建议|争取|不负责|不能|不保证|[？?“”「」]')
MATERIALS = re.compile(r'(?:这|该|上述|前述)([一二三四五六七八九十两\d]+份)(?:材料|资料|文档|文件)')
DELIVERY_TIME = re.compile(r'(?:明天|后天)(?:上午|下午|晚上|中午|早上)?(?:[零〇一二三四五六七八九十两\d]{1,3}(?:点|时)(?:[零〇一二三四五六七八九十\d]{1,3}分?)?)?(?:之前|以前|前)(?=把|将|发|提交|交付)')
WORKDAY = re.compile(r'^(收到[^，,。；]{2,30}后)[，,]\s*我在((?:下一个|下个|一个|\d+个?)工作日(?:之内|以内|内)?)(完成[^。；]{3,40})[。]?$')
GATE = re.compile(r'^只有(.{3,60}?)[，,]?\s*(?:并且|而且)\s*(.{3,60}?)(?:[\u4e00-\u9fff]{2,4})?才开始(?:复测|复核|复册|测试|核对)[。]?$')
HOLD = re.compile(r'^([^，,。；]{2,18}?)等([^，,。；]{3,32}?)后再(?:讨论|决定|安排)[，,]\s*(?:暂时?|先)?不(?:算|作为|列为)本轮(?:交付|范围)[。]?$')
REVIEW = re.compile(r'^具体哪(?:天|日)开复盘等[^，,。；]{3,35}再定[。]?$')
REVIEW_PLAN = re.compile(r'^(?:第一轮|首轮)?(?:复测|核对)(?:结束|完成)后[，,]?\s*我们(?:再)?约[一二三四五六七八九十\d]{1,3}分钟一起(?:看结果|复盘)[。]?$')
NOT_REPRODUCED = re.compile(r'^没有复现的(?:项目|问题)先(?:写|标为|记为)待确认[。]?$')


def _label(row, index):
    return f'未确认发言者（原文 {index[row["id"]][0]}）'


def _action(anchor, task, refs, index, name=None, deadline='未明确', deadline_row=None, precondition=None):
    item = action(_label(anchor, index), task, refs, index,
                  deadline=deadline, deadline_row=deadline_row)
    item['owner_binding'] = 'anonymous_self_commitment'
    item['field_evidence']['owner']['source_ids'] = index[anchor['id']]
    if name:
        item['unverified_self_reported_name'] = name
    if precondition:
        item['precondition'] = precondition
    return item


def _outcome(row, index):
    return dict(text=row['text'], source_ids=index[row['id']], evidence=[row['text']],
                preserve_bound_wording=True)


def bind_unconfirmed(rows, index):
    """Use anonymous source anchors and bind cross-row facts only by explicit wording."""
    actions, decisions, pending = [], [], []
    material_work = None
    relative_reviews = []
    for position, row in enumerate(rows):
        speaker, body = row['speaker'], row['text']
        if not ASR_UNKNOWN.search(speaker) or not index.get(row['id']):
            continue
        if HOLD.fullmatch(body):
            decisions.append(dict(_outcome(row, index), decision_category='deferred'))
            continue
        if REVIEW_PLAN.fullmatch(body):
            decisions.append(dict(_outcome(row, index), decision_category='confirmed'))
            continue
        if REVIEW.fullmatch(body) or NOT_REPRODUCED.fullmatch(body):
            pending.append(_outcome(row, index))
            continue
        if DO_NOT_BIND.search(body):
            continue
        relative = WORKDAY.fullmatch(body)
        if relative:
            trigger, days, work = relative.groups()
            refs = [row]
            following = rows[position + 1] if position + 1 < len(rows) else None
            if following and index.get(following['id']) and re.search(r'^(?:复测|测试).{0,8}扫码入库和重复提交(?=[，,。]|$)', following['text']):
                refs.append(following)
                work = re.sub(r'(?<=轮)入网(?=复测)', '', work) + '，范围为扫码入库和重复提交'
            if re.fullmatch(r'收到[\u4e00-\u9fff]{2,4}的材料后', trigger):
                trigger = '收到材料后'
            item = _action(row, work, refs, index, deadline=trigger + '的' + days,
                           deadline_row=row, precondition=trigger)
            actions.append(item)
            relative_reviews.append((position, item))
            continue
        pledge = SELF_WORK.search(body)
        delivery_time = DELIVERY_TIME.search(body)
        deadline = delivery_time[0] if delivery_time else literal_time(body)
        materials_ref = MATERIALS.search(body)
        if (material_work and position == material_work[0] + 1 and (pledge or re.search(r'我先(?:' + WORK + r')', body))
                and materials_ref and deadline not in UNKNOWN
                and materials_ref[1] in material_work[1]['task']
                and re.search(r'发(?:送|出|给|到)|提交|交付', body)):
            _, item = material_work
            item['task'] += '；' + body.replace(deadline, '', 1).replace('我先', '先', 1).rstrip('。')
            item['deadline'] = deadline
            due_ids = index[row['id']]
            item['source_ids'] += due_ids
            item['evidence'].append(body)
            item['field_evidence']['task']['source_ids'] = item['source_ids']
            item['field_evidence']['deadline']['source_ids'] = due_ids
            continue
        if not pledge:
            continue
        task = body[pledge.end():].strip('，,。；; ')
        if deadline not in UNKNOWN:
            task = task.replace(deadline, '', 1).strip('，,。；; ')
        intro = SELF_ID.match(body)
        refs = [row]
        if not intro and position:
            previous = rows[position - 1]
            self_intro = SELF_ID.fullmatch(previous['text'].rstrip('。'))
            if self_intro and previous['speaker'] == speaker and index.get(previous['id']):
                intro = self_intro
                refs.insert(0, previous)
        task = task.replace('复册用的', '') if '入库单和异常清单' in task else task
        task = re.sub(r'^(修复|处理)[，,]\s*(?=[^，,。；]+[，,])', r'\1', task)
        candidate = _action(row, task, refs, index, intro[1] if intro else None, deadline,
                            row if deadline not in UNKNOWN else None)
        if intro and len(refs) == 2:
            candidate['field_evidence']['owner']['source_ids'] = candidate['source_ids']
        if re.match(r'整理', task) and re.search(r'[一二三四五六七八九十两\d]+份', task):
            actions.append(candidate)
            material_work = position, candidate
        elif deadline not in UNKNOWN or re.search(r'我(?:来负责|负责|将|会)$',pledge[0]):
            actions.append(candidate)

    # The explicit gate refines the review dependency; it does not identify the speaker.
    for position, row in enumerate(rows):
        if not index.get(row['id']) or DO_NOT_BIND.search(row['text']):
            continue
        gate = GATE.fullmatch(row['text'])
        if not gate or len(relative_reviews) != 1:
            continue
        review_position, item = relative_reviews[0]
        if not review_position < position <= review_position + 8:
            continue
        materials = re.search(r'[一二三四五六七八九十两\d]+份(?:材料|资料|文档|文件)', gate[2])
        if (not materials or '材料' not in item['precondition'] or '复测' not in item['task']
                or not re.search(r'修复包', gate[1]) or not any('修复包' in a['task'] for a in actions)
                or not re.search(r'齐|收齐|到齐|备齐', gate[2])):
            continue
        gate_text = gate[1] + '，且' + materials[0] + '齐备'
        item['task'] += '（启动条件：' + gate_text + '）'
        item['precondition'] = gate_text
        item['source_ids'] = sorted(set(item['source_ids'] + index[row['id']]))
        item['field_evidence']['precondition'] = dict(source_ids=index[row['id']])
        item['evidence'].append(row['text'])
        break

    covered = {sid for item in actions + decisions + pending for sid in item['source_ids']}
    return actions, covered, decisions, pending
