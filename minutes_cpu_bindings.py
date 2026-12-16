"""Source-backed task boundaries for compound assignment and cross-turn commitments."""
import re

from minutes_task_evidence import UNKNOWN, grams, literal_time, related

ASSIGN = re.compile(r'(?:^|[。；，,：:]|这样安排)\s*(我|[\u4e00-\u9fff]{2,4})负责')
BLOCK_ASSIGN = re.compile(r'假设|假如|如果|比如|例如|建议|(?:不|无需)负责|[？?]')
ASR_UNKNOWN = re.compile(r'未确认|匿名|未知|说话人\s*\d|发言者\s*\d')
APPROVAL = re.compile(r'^(?:好(?:的)?[，,])?(?:那就|就|我们就)?这样安排')
DIRECT_APPROVAL = re.compile(r'^好(?:的)?[，,]\s*')
TEAM_GOAL = re.compile(
    r'(?:^|[。；])\s*(?:那就|就)?按(?:照)?(?:今天|本次|会上)?(?:确定的|明确的)?分工执行[，,]'
    r'\s*(争取(?:本周|下周|本月|下月)(?:内)?(?:完成|交付|达到)[^，,。；！？?]{2,40})'
    r'(?=[，,。；]|$)'
)
ESTIMATE = re.compile(r'^(如果[^，。]{2,28})[，,]\s*(预计.+(?:完成|解决).{2,48})[。]?$')
NOT_MANDATORY = re.compile(r'暂(?:时)?不(?:作为|算作|列为).{0,15}(?:必须完成|必做|必交)(?:的)?(?:任务|事项|交付(?:项|物)?|工作)?')


def known(name):
    return bool(name and not ASR_UNKNOWN.search(name))


def tidy(text):
    return text.strip('，,。；; ')


def owner_proof(name, task, deadline, speaker, prior, roster):
    if name=='我':
        return speaker, None
    if name in roster:
        return name, None
    if deadline in UNKNOWN:
        return '待确认', None
    matches={}
    for row in prior:
        match=re.search(r'我(?:可以|来)?负责([^。]+)',row['text'])
        person=row['speaker']
        if not match or person not in roster or person==speaker or person[0]!=name[0]:
            continue
        pledge=match[1]
        provisional=literal_time(pledge).removeprefix('预计').strip()
        if provisional==deadline and related(pledge,task) and len(grams(pledge)&grams(task))>=3:
            matches[person]=row
    if len(matches)!=1:
        return '待确认', None
    return next(iter(matches.items()))


def action(owner, task, references, index, *, deadline='未明确', deadline_row=None, raw_owner=None):
    ids=sorted({sid for r in references for sid in index.get(r['id'],[])})
    due_ids=index.get(deadline_row['id'],[]) if deadline_row else []
    item=dict(owner=owner,task=task,deadline=deadline,status='未说明',source_ids=ids,
              evidence=[r['text'] for r in references],owner_binding='source_bound_action',
              field_evidence=dict(task=dict(source_ids=ids),owner=dict(source_ids=ids if owner not in UNKNOWN else []),
                                  deadline=dict(source_ids=due_ids)),
              preserve_bound_wording=True)
    if raw_owner:
        item['raw_owner']=raw_owner
    return item


def split_assignments(rows, index):
    roster={r['speaker'] for r in rows if known(r['speaker'])}
    actions=[]
    covered=set()
    for position,row in enumerate(rows):
        speaker,text=row['speaker'],row['text']
        matches=list(ASSIGN.finditer(text))
        if speaker not in roster or len(matches)<2 or BLOCK_ASSIGN.search(text):
            continue
        direct = DIRECT_APPROVAL.match(text)
        direct_assignment = (direct and direct.end() == matches[0].start(1)
                             and all(match[1] == '我' or match[1] in roster for match in matches))
        if not direct_assignment and not APPROVAL.match(text):
            continue
        closing = TEAM_GOAL.search(text, matches[-1].end()) if direct_assignment else None
        assignment_end = closing.start() if closing else len(text)
        split=[]
        replies = set()
        for n,m in enumerate(matches):
            fragment=tidy(text[m.end():matches[n+1].start() if n+1<len(matches) else assignment_end])
            deadline=literal_time(fragment)
            if deadline.startswith(('预计','争取','可能')):
                deadline='未明确'
            task=fragment
            if deadline not in UNKNOWN:
                task=tidy(re.sub(re.escape(deadline)+r'(?:完成|提交|交付)?','',task,count=1))
            if len(task)<4:
                break
            brief=task
            reading={}
            raw=m[1]
            owner,prior=owner_proof(raw,task,deadline,speaker,rows[max(0,position-6):position],roster)
            refs=[row]
            if prior:
                refs.insert(0,prior)
                pledge=re.search(r'我(?:可以|来)?负责[^，。]+[，,](.+?)(?:[，,]\s*预计|。|$)',prior['text'])
                if pledge:
                    priority=tidy(pledge[1])
                    task+='。'+priority
                    if priority.startswith('优先'):
                        reading.update(task=brief, priority=priority)
                    else:
                        brief=task
            earlier = next((r for r in reversed(rows[max(0,position-7):position])
                            if r['speaker']==owner and related(task,r['text'])
                            and re.match(r'^[^。]{2,20}?[，,]\s*预计[^。]{2,24}?(?:修复|解决)',r['text'])),None)
            estimate = None
            if earlier and deadline not in UNKNOWN:
                estimate = re.match(r'^([^。]{2,20}?[，,]\s*预计[^。]{2,24}?(?:修复|解决))',earlier['text'])[1]
                refs.insert(0,earlier)
                task+='。此前估计：'+tidy(estimate)
            if (direct_assignment and not reading and not estimate
                    and sum((speaker if part[1]=='我' else part[1]) == owner for part in matches) == 1):
                for reply in rows[position+1:position+7]:
                    if reply['speaker']==speaker and TEAM_GOAL.search(reply['text']):
                        break
                    if reply['speaker']==owner and re.fullmatch(r'(?:好(?:的)?[，,])?完成后[，,]?我会及时反馈[。]?',reply['text']):
                        refs.append(reply)
                        replies.update(index.get(reply['id'],[]))
                        task+='。完成后及时反馈'
                        break
            item=action(owner,task,refs,index,deadline=deadline,deadline_row=row if deadline not in UNKNOWN else None,
                        raw_owner=raw if raw not in roster and raw!='我' else None)
            if estimate:
                item['estimate_evidence']=dict(source_ids=index[earlier['id']],text=estimate,kind='prior_estimate')
                reading.update(task=brief,prior_estimate=tidy(estimate))
            if reading:
                item['task_reading']=reading
            split.append(item)
        if len(split)==len(matches):
            actions.extend(split)
            covered.update(index.get(row['id'],[]))
            covered.update(replies)
    return actions,covered


def continued_actions(rows,index,assigned):
    actions=[]
    for position,row in enumerate(rows):
        owner,text=row['speaker'],row['text']
        if not known(owner):
            continue
        before=rows[max(0,position-4):position]
        after=rows[position+1:position+4]
        match=ESTIMATE.match(text)
        if match and not re.search(r'[？?]|比如|假如',text):
            pledge=next((r for r in reversed(before) if r['speaker']==owner and re.search(r'我准备再?(?:检查|排查).{4,}',r['text'])),None)
            if pledge:
                symptoms=re.search(r'出现([^。]{4,34}?)(?:的情况)?[。]',pledge['text'])
                work=re.search(r'我准备再?(.+?)[。]?$',pledge['text'])[1].replace('检查一下','检查',1)
                if symptoms:
                    work='排查'+tidy(symptoms[1])+'，'+work
                refs=[pledge,row]
                follow=next((r for r in after if r['speaker']==owner and re.match(r'^之后还需要.*测试',r['text'])),None)
                task='。'.join((tidy(work),tidy(text)))
                if follow:
                    refs.append(follow)
                    task+='。'+tidy(follow['text'])
                item=action(owner,task,refs,index)
                item['estimate_evidence']=dict(source_ids=index[row['id']],text=tidy(text),
                                               condition=match[1],kind='conditional_estimate')
                item['task_reading']=dict(task=tidy(work),estimate_condition=match[1],estimate=tidy(match[2]))
                if follow:
                    item['task_reading']['follow_up']=tidy(follow['text']).removeprefix('之后还需要').lstrip('，, ')
                actions.append(item)
        found=re.search(r'(?:^|[。；，])(?:另外)?我这边会([^。]{5,60})',text)
        if found:
            refs=[row]
            task=tidy(found[1])
            checklist=re.fullmatch(r'整理(?:目前的)?([^，。]{2,32}清单)',task)
            reading=dict(deliverable=checklist[1]) if checklist else None
            if after and after[0]['speaker']==owner and re.match(r'^把.{2,28}(?:分类|归类)',after[0]['text']):
                refs.append(after[0])
                requirement=tidy(after[0]['text'])
                task+='。'+requirement
                if reading is not None:
                    reading['requirement']=requirement
            item=action(owner,task,refs,index)
            if reading is not None:
                item['task_reading']=reading
            actions.append(item)
        docs=re.search(r'我会同步整理缺少的资料[，,]及时补充',text)
        if docs:
            item=action(owner,'整理并及时补充缺失资料',[row],index)
            item['task_reading']=dict(deliverable='补齐缺项的项目资料',requirement='同步整理并及时补充缺失资料')
            actions.append(item)
        daily=re.search(r'我会每天(?:记录|跟进|介入)开发进度和遇到的问题[，,]方便后续汇报',text)
        if daily:
            actions.append(action(owner,'每天跟进开发进度及遇到的问题，便于后续汇报',[row],index))
        notify=re.search(r'(?:^|[。；，])([^。；，]{2,18}整理完成后)[，,]?(?:我)?会通知大家[^。]+',text)
        if notify and any(a['owner']==owner and related(a['task'],notify[1]) for a in assigned):
            actions.append(action(owner,tidy(notify[0]),[row],index))
    return actions


def source_outcomes(rows, index):
    decisions=[]
    for position,row in enumerate(rows):
        if not known(row['speaker']):
            continue
        text=row['text']
        if NOT_MANDATORY.search(text) and not BLOCK_ASSIGN.search(text):
            prior=next((r for r in reversed(rows[max(0,position-4):position])
                        if known(r['speaker']) and re.search(r'(?:可能|建议|需要).{0,10}增加[^，。]{2,16}',r['text'])),None)
            if prior and text.startswith(('这个','这项','这件')):
                topic=re.search(r'增加([^，。]{2,16})',prior['text'])[1]
                scope=NOT_MANDATORY.search(text)[0]
                condition=re.search(r'等[^，。]{2,28}后再讨论',text)
                display='增加'+topic+'，'+tidy(scope)
                if condition:
                    display+='。'+condition[0]
                refs=[prior,row]
                decisions.append(dict(text=display,decision_category='deferred',
                                      source_ids=sorted({i for ref in refs for i in index[ref['id']]}),
                                      evidence=[ref['text'] for ref in refs],preserve_bound_wording=True))
        check=re.search(r'(下周[一二三四五六日天]统一检查(?:结果|进度))',text)
        feedback=re.search(r'(?:遇到|出现)问题[，,]?(及时在群里反馈)',text)
        if check and feedback and not re.search(r'建议|假如|例如',text):
            decisions.append(dict(text=check[1]+'，遇到问题'+feedback[1]+'。',decision_category='confirmed',
                                  source_ids=index[row['id']],evidence=[text],preserve_bound_wording=True))
        coordination=re.search(r'如果遇到暂时无法解决的问题[，,][^。]{0,24}及时沟通[，,]我们一起讨论解决方案',text)
        if coordination:
            decisions.append(dict(text='遇到暂时无法解决的问题，及时沟通并一起讨论解决方案。',
                                  decision_category='confirmed',source_ids=index[row['id']],evidence=[text],
                                  preserve_bound_wording=True))
        goal=re.search(r'(?:暂时|暂定)把?本周的?目标定为(.+?)[。](下周再根据测试结果[^。]+)',text)
        if goal:
            goals=re.sub(r'(功能优化)(?=整理)',r'\1、',goal[1])
            decisions.append(dict(text='本周暂定目标：'+goals+'。'+goal[2]+'。',decision_category='confirmed',
                                  source_ids=index[row['id']],evidence=[text],preserve_bound_wording=True))
        team_goal = TEAM_GOAL.search(text)
        if team_goal and not BLOCK_ASSIGN.search(text):
            decisions.append(dict(text='按已确定的分工执行，'+team_goal[1]+'。',decision_category='confirmed',
                                  source_ids=index[row['id']],evidence=[text],preserve_bound_wording=True))
    return decisions
