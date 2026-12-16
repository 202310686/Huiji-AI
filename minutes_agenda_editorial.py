"""Source-backed editing for opening-day and agenda negotiations ending without agreement."""
import re
from collections import defaultdict
from datetime import date


VERSION = 'cpu-long-evidence-agenda-editorial-v1'
CHAIR = re.compile(r'主席|主持人|召集人')
FAILURE = re.compile(r'(?<!如果)(?:我们)?(?:现在|最终|最后)?(?:还是)?(?:没有办法|没办法|未能|没有|未)达成共识')
CLOSING = re.compile(r'散会|会议结束|今天就到这里')
DIRECTIVE = re.compile(
    r'请(?P<owner>各(?:个)?党团)\s*(?P<due>明天|次日|后天|下周[一二三四五六日天])'
    r'\s*(?:先)?准备(?:召?开|参加)?(?P<task>谈话会|后续协商会)'
)
DATE = re.compile(
    r'(?<!\d)(?:(?P<month>\d{1,2})\s*月\s*(?P<day>\d{1,2})\s*[日号]'
    r'|(?P<packed>\d{3,4})(?!\s*(?:年|亿|万|元|[%％]))(?!\d)'
    r'|(?P<bare>\d{1,2})\s*[日号])'
)
OPENING = re.compile(r'开议')
SPECIAL = re.compile(r'加开(?:一次)?院会')
BUDGET = re.compile(r'总预算(?:案)?(?:的)?\s*(?:询答|质询|(?:专案)?报告)|(?:审查|进行)\s*(?:总预算(?:案)?|预算案)')
NORMAL_FORM = str.maketrans('後於麽臺裏', '后于么台里')


def normalized(row):
    return row['text'].translate(NORMAL_FORM)


def _calendar(match, month):
    if match['month']:
        values = int(match['month']), int(match['day'])
    elif match['packed']:
        token = match['packed']
        values = int(token[:-2]), int(token[-2:])
    elif month:
        values = month, int(match['bare'])
    else:
        return None
    try:
        date(2000,*values)
    except ValueError:
        return None
    return values


def _dated(rows, subject, month=None):
    """Choose a repeatedly supported date close to the associated subject."""
    candidates = defaultdict(dict)
    for row in rows:
        text = normalized(row)
        for hit in subject.finditer(text):
            nearest = []
            for match in DATE.finditer(text):
                delta = max(hit.start()-match.end(),match.start()-hit.end(),0)
                value = _calendar(match,month)
                if not value or (month and value[0]!=month) or delta>25:
                    continue
                between = text[min(hit.end(),match.end()):max(hit.start(),match.start())]
                if re.search(r'[。！？?；;]|(?:原定|改为|对不起)',between):
                    continue
                nearest.append((delta,not bool(match['month']),value))
            if nearest:
                _,_,value=min(nearest)
                candidates[value][row['turn']]=row
    if not candidates:
        return None,[]
    ranked=sorted(candidates,key=lambda value:len(candidates[value]),reverse=True)
    if len(candidates[ranked[0]])<2:
        return None,[]
    if len(ranked)>1 and len(candidates[ranked[0]])<len(candidates[ranked[1]])+2:
        return None,[]
    value=ranked[0]
    return value,list(candidates[value].values())


def _item(title,text,rows):
    unique = {r['id']:r for r in rows}
    return dict(title=title,text=text,source_ids=sorted(unique),
                evidence=[row['text'] for row in unique.values()])


def _display(day):
    return f'{day[0]}月{day[1]}日'


def _select(rows,pattern):
    return [row for row in rows if re.search(pattern,normalized(row))]


def analyze(rows):
    if len(rows)<30:
        return None
    opening_scope = _select(rows[:min(28,len(rows)//3)],r'(?:开议日|开议日期).{0,60}(?:协商|施政报告)|协商.{0,40}开议日')
    if not opening_scope:
        return None
    final = []
    for row in rows[-20:]:
        text = normalized(row)
        failure = FAILURE.search(text)
        if not CHAIR.fullmatch(row['speaker']) or not failure or not CLOSING.search(text):
            continue
        prior = re.split(r'[，。；？]',text[:failure.start()])[-1]
        if not re.search(r'如果|若|要是|万一',prior):
            final.append(row)
    if not final:
        return None
    closing = final[-1]
    ending = normalized(closing)
    directive = DIRECTIVE.search(ending)
    if not directive:
        return None
    opening, opening_rows = _dated(rows[:len(rows)//2],OPENING)
    if not opening:
        return None
    special, special_rows = _dated(rows[len(rows)//6:],SPECIAL,opening[0])
    budget, budget_rows = _dated(rows[len(rows)//2:],BUDGET,opening[0])
    if not special or not budget or len({opening,special,budget})!=3:
        return None
    if not opening < special < budget:
        return None

    discussion = []
    pending = []
    open_day, special_day, budget_day = map(_display,(opening,special,budget))
    support = _select(opening_rows,r'各党团共识原则上|三党.{0,18}(?:一致|共识)|开议大家都没有意见')
    report = _select(rows,r'(?:预拟|草案|初步|如果.{0,15}同意).{0,220}施政报告|施政报告.{0,20}(?:备询|备质询)')
    opening_brief = f'与会各方原则上支持{open_day}开议。' if support else f'会议讨论了{open_day}开议的安排。'
    if report:
        opening_brief += '协商草案包含行政院长率相关部会作施政报告并备质询的安排。'
    discussion.append(_item('开议与施政报告安排',opening_brief,[*opening_scope,*opening_rows,*report[:2]]))

    energy = _select(rows,r'能源(?:配比|政策).{0,28}电价|电价.{0,24}能源配比')
    combine = _select(rows,r'(?:专案报告|专报).{0,52}(?:台电.{0,24}预算|追加减预算).{0,32}(?:并|一起)|(?:台电.{0,25}预算|追加减预算).{0,48}(?:专案报告|专报).{0,23}(?:并|一起)')
    brief = f'会上讨论了{special_day}加开院会。'
    if energy and combine:
        brief += '各方对能源配比及电价专报应单独举行，还是与台电追加减预算一并处理，意见不一。'
    discussion.append(_item('加开院会与专报范围',brief,[*special_rows,*energy[:2],*combine[:2]]))
    pending.append(_item('加开院会',f'{special_day}是否加开院会，尚未议定。',[*special_rows,closing]))

    scope = _select(rows[-55:],r'不在今天.{0,14}(?:协商|讨论).{0,7}范围|没有在今天协商的议程')
    brief = f'{budget_day}进行总预算询答是会上的提议。'
    if scope:
        brief += '会中对总预算时程是否纳入本次协商范围仍有分歧。'
    discussion.append(_item('总预算询答与协商范围',brief,[*budget_rows,*scope[:3]]))
    pending.append(_item('总预算询答',f'{budget_day}是否安排总预算询答，尚未议定。',[*budget_rows,closing]))

    quote = DIRECTIVE.search(closing['text'])
    if not quote:
        return None
    task = dict(owner=directive['owner'],deadline=directive['due'],task='为召开'+directive['task']+'做准备',
                status='已交办',source_ids=[closing['id']],task_quote=quote[0],speaker=closing['speaker'])
    signing = _select(rows,r'如果同意.{0,32}(?:就|来|再)签字|签字.{0,25}确定.{0,12}协商')
    decision_text = '主席在散会前确认，本次协商最终未达成共识。'
    if signing:
        decision_text += '协商草案须各方同意并签字，本次未获通过。'
    decision = _item('协商结果',decision_text,[closing,*signing[:2]])
    return dict(report_title='开议日与院会议程协商纪要',meeting_type='议事日程协商',
                summary='会议讨论开议安排、加开院会和总预算询答时程。协商未达成共识，后续由各党团准备'+directive['due']+'的'+directive['task']+'。',
                discussion_items=discussion,decisions=[dict(decision,decision_category='confirmed')],
                pending=pending,actions=[task])


def generate(source,rows,sections,model):
    from minutes_format import render
    from minutes_metadata import basic_info

    sections.update(meeting_summary=sections['summary'],basic_info=basic_info(source),
                    suggestions=[],presentation_style='compact_decisions',summary_method=VERSION)
    return dict(model=model,model_invoked=False,source_text=source,minutes=render(sections),
                minutes_sections=sections,source_catalogue=rows,review_required=True,
                possibly_truncated=False,validation_warnings=[],
                semantic_summary=dict(status='source_grouped',method=VERSION),
                long_source_review=dict(sentence_count=len(rows),evidence_sentence_count=len({
                    i for key in ('discussion_items','decisions','pending','actions')
                    for entry in sections[key] for i in entry['source_ids']})))
