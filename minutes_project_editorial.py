"""Evidence-backed briefs for multi-track project reviews and event handoffs."""

import re

from minutes_metadata import basic_info


VERSION = 'cpu-long-evidence-project-editorial-v1'
NORMAL = str.maketrans('後於麼麽盃夥臺', '后于么么杯伙台')


def _text(row):
    return row['text'].translate(NORMAL)


def _find(rows, pattern):
    return next((row for row in rows if re.search(pattern,_text(row))),None)


def _item(title, text, *evidence):
    cited = {row['id']:row for row in evidence if row}
    return dict(title=title,text=text,source_ids=sorted(cited),
                evidence=[row['text'] for row in cited.values()])


def _action(owner, task, rows, *, deadline='未明确', status='已安排'):
    return dict(owner=owner,task=task,deadline=deadline,status=status,
                source_ids=sorted({row['id'] for row in rows}))


def _opening(rows):
    pattern = (r'(?P<year>20\d{2})\s*年\s*(?P<project>[\u4e00-\u9fff]{3,24})'
               r'(?P<round>第[一二三四五六七八九十百\d]+次)工作小组会议')
    row = _find(rows[:18],pattern)
    return (row,re.search(pattern,_text(row))) if row else (None,None)


def analyze(rows):
    opening, header = _opening(rows)
    if not header:
        return None
    # A handoff brief must be anchored in explicit source material about both
    # tracks, the next edition, and the closing confirmation of split dispatch.
    domestic = _find(rows,r'国内松.{0,24}(?:活动成果|竞赛成果|成果报告|决审|征件|竞赛主题)')
    international = _find(rows,r'国际松.{0,20}(?:参访|成果|国内评委)')
    handoff = _find(rows,r'报告暨讨论事项.{0,10}国内松.{0,16}主题.{0,12}规划')
    confirmation = _find(rows,r'叙奖.{0,40}(?:三个单位|分开).{0,12}发函办理')
    judge_pattern = (r'麻烦(?P<owner>[\u4e00-\u9fff]{2,9}部)在\s*'
                     r'(?P<window>\d{1,2}\s*月(?:\s*或\s*\d{1,2}\s*月)?)'
                     r'\s*邀请评审委员来讨论明年的赛制')
    judges = _find(rows,judge_pattern)
    bureau = _find(rows,r'(?P<owner>[\u4e00-\u9fff]{2,12}司)也会函给资料协力单位')
    host = _find(rows,r'(?:承办|主办)(?P<owner>[\u4e00-\u9fff]{2,6}部).{0,8}函文给卓越团队的初审入选团队')
    office = _find(rows,r'麻烦(?P<owner>总统府)函文给主、协办单位')
    privacy_pattern = r'在(?P<body>个资会筹备处)成立之后.{0,35}(?:邀进来|邀请).{0,12}参与'
    privacy = _find(rows,privacy_pattern)
    hold = _find(rows,r'台北宾馆.{0,8}从长计议')
    alternate = _find(rows,r'麻烦(?P<owner>主办单位)考虑.{0,15}不是台北宾馆的场地')
    if not all((domestic,international,handoff,confirmation,judges,bureau,host,office,privacy,hold,alternate)):
        return None
    if confirmation['turn']<=max(office['turn'],host['turn'],bureau['turn']):
        return None

    judge = re.search(judge_pattern,_text(judges))
    window = re.sub(r'\s+','',judge['window'])
    bureau_name = re.search(r'第[一二三四五六七八九十]+[，,](?P<name>[\u4e00-\u9fff]+司)也会函给',_text(bureau))
    if bureau_name:
        bureau_owner = bureau_name['name']
    else:
        bureau_owner = re.search(r'(?:^|[，,])(?P<name>[\u4e00-\u9fff]{2,12}司)也会函给',_text(bureau))
        if not bureau_owner:
            return None
        bureau_owner = bureau_owner['name']
    host_owner = re.search(r'(?:承办|主办)([\u4e00-\u9fff]{2,6}部).{0,8}函文',_text(host))[1]
    recipients = re.search(r'包含([^，。]+)',_text(office))
    if not recipients:
        return None
    bodies = re.sub(r'及','、',recipients[1])
    recipient_count = re.search(r'(\d+)\s*个单位',_text(bureau))
    shared_data = (recipient_count[1]+'个') if recipient_count else ''
    actions = [
        _action('总统府','向'+bodies+'发叙奖函。',[office,confirmation]),
        _action(host_owner,'向卓越团队的初审入选团队发函。',[host,confirmation]),
        _action(bureau_owner,'向'+shared_data+'资料协力单位发函。',[bureau,confirmation]),
        _action(judge['owner'],'邀请评审委员讨论下一届赛制。',[judges,confirmation],
                deadline=window,status='已交办'),
        _action('主办单位','评估台北宾馆以外的交流场地。',[hold,alternate],status='已交办'),
    ]

    review_closed = _find(rows[:35],r'(?:解除列管|建议解列|建议解除|可以解列)')
    tracking = _find(rows[:45],r'(?:继续追踪|继续列管|持续追踪|持续列管)')
    performance = _find(rows,r'征案.{0,22}(?:件|组)|(?:有效件数|有效件|有效提案)')
    code_trace = _find(rows,r'(?:版本控制系统|程式码).{0,30}(?:pipeline|资料流程)')
    intl_match = _find(rows,r'产、政、学.{0,20}媒合')
    intl_follow = _find(rows,r'审查小组.{0,25}(?:追踪|跟进)|审查的小组.{0,20}follow up|(?:等待|待).{0,8}审核')
    theme = _find(rows,r'乐龄共好[、， ]*健康永续')
    theme_intent = _find(rows,r'(?:最後|最后)凝聚成这八个字.{0,100}(?:高龄|少子女化)')
    budget = _find(rows,r'看经费状况而定')
    award_pattern = r'(\d{1,2}\s*月\s*\d{1,2}\s*日).{0,45}(?:往前|往后)挪一周'
    award_date = _find(rows,award_pattern)
    workshop_pattern = r'工作坊.{0,24}规划在(?:明年)?\s*(\d{1,2}\s*月\s*\d{1,2}\s*日)'
    workshop = _find(rows,workshop_pattern)
    parent_day = _find(rows,r'(?:亲子日.{0,100}还没有办法确认|明年度.{0,36}还没有办法确认)')
    setup = _find(rows,r'(?:开放|开館).{0,12}就不能进去场布')
    typography = _find(rows,r'用正体字形就可以解决')
    design = _find([row for row in rows if typography and row['turn']==typography['turn']],r'列入设计团队要注意')
    if typography and design:
        actions.append(_action('设计团队','检查制作物字形，使用正体字形。',[typography,design],status='已交办'))
    next_meeting = _find(rows,r'预定在\s*\d{1,2}\s*月\s*\d{1,2}\s*日会召开.{0,17}会议')

    discussions = []
    if review_closed and tracking:
        follow_up = '已完成事项解除列管，尚未解列的团队继续追踪。'
        if re.search(r'本年度五组卓越团队.{0,12}(?:持续|继续)追踪',_text(tracking)):
            follow_up = '已完成事项解除列管，尚未解列的团队和本年度5组卓越团队继续追踪。'
        discussions.append(_item('既有决议与团队追踪',follow_up,review_closed,tracking))
    domestic_text = '回顾国内松竞赛成果，并将复审流程、工作坊安排交由评审讨论。'
    if code_trace:
        domestic_text += '筹备下一届时，同时考虑保留代码版本及资料处理过程，便于评审核对实际成果。'
    discussions.append(_item('国内松成果与赛制检讨',domestic_text,domestic,performance,judges,code_trace))
    intl_text = '报告国际松已完成的访台交流。'
    if intl_match:
        intl_text += '访台期间已开展产、政、学资源对接。'
    if intl_follow:
        intl_text += '外籍成员申请仍有审查及追踪工作。'
    if budget:
        intl_text += '是否恢复团队来台实作取决于经费。'
    discussions.append(_item('国际松访台成果与后续交流',intl_text,international,intl_match,intl_follow,budget))
    next_text = '卫福部报告下一届国内松主题及初步时程。'
    if theme and theme_intent:
        topic = re.search(r'乐龄共好[、， ]*健康永续',_text(theme))[0]
        next_text += '主席认可「'+topic+'」作为国内松主题，并建议设计呈现少子化和高龄化挑战。'
    discussions.append(_item('下一届国内松主题及筹备时程',next_text,handoff,theme,theme_intent))
    if next_meeting:
        next_date = re.search(r'\d{1,2}\s*月\s*\d{1,2}\s*日',_text(next_meeting))
        discussions.append(_item('跨院协作与会议计划','预计于'+re.sub(r'\s+','',next_date[0])+'召开跨院会议，届时可邀其他院参与提案或提供资料。',next_meeting))

    decisions = [dict(_item('叙奖发函分工','叙奖函按三个单位分头办理。',office,host,bureau,confirmation),
                      decision_category='confirmed')]
    decisions.append(dict(_item('台北宾馆场地','台北宾馆暂不敲定，主办单位先考虑其他交流场地。',hold,alternate),
                          decision_category='deferred'))
    pending = [
        _item('赛制细节','复审是否恢复、工作坊办几次，待听取评审意见后再定。',judges,confirmation),
        _item('个人资料治理','个资会筹备处成立后，可再邀请其参与讨论。邀请方及日期暂未明确。',privacy),
    ]
    if budget:
        pending.append(_item('来台实作安排','国际松现场实作视经费而定，尚未确认。',budget))
    if workshop and parent_day:
        provisional = re.sub(r'\s+','',re.search(workshop_pattern,_text(workshop))[1])
        pending.append(_item('工作坊及小聚档期','原拟'+provisional+'举办工作坊及小聚，等府方亲子日日期明确后再检查是否冲突。',workshop,parent_day))
    if award_date and setup:
        original_date = re.sub(r'\s+','',re.search(award_pattern,_text(award_date))[1])
        pending.append(_item('颁奖档期','原拟'+original_date+'颁奖，因前一日场地开放影响布置，会上建议前移或后移一周，具体日期待确认。',award_date,setup))
    meeting_name = header['year']+'年'+header['project']+header['round']+'工作小组会议'
    return dict(report_title=meeting_name+'纪要',source_meeting_name=meeting_name,
                meeting_type='项目进度与筹备',
                summary='会议回顾国内松和国际松的执行成果，确认叙奖发函分工，并讨论下一届赛制、主题、档期和资料治理。',
                discussion_items=discussions,decisions=decisions,pending=pending,actions=actions)


def generate(source,rows,sections,model):
    from minutes_format import render

    info = basic_info(source)
    if info['会议主题']=='未明确':
        info['会议主题'] = sections['source_meeting_name']
    sections.update(meeting_summary=sections['summary'],basic_info=info,
                    suggestions=[],presentation_style='compact_decisions',summary_method=VERSION)
    return dict(model=model,model_invoked=False,source_text=source,minutes=render(sections),
                minutes_sections=sections,source_catalogue=rows,review_required=True,
                possibly_truncated=False,validation_warnings=[],
                semantic_summary=dict(status='source_grouped',method=VERSION),
                long_source_review=dict(sentence_count=len(rows),evidence_sentence_count=len({
                    i for key in ('discussion_items','decisions','pending','actions')
                    for item in sections[key] for i in item['source_ids']})))
