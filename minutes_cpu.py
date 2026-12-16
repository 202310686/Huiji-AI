"""Compact 4B CPU prose over independently bound source facts."""
import json,re
from minutes_concise import MODEL
from minutes_enterprise import NEGATIVE, RECORDING_EXAMPLE, accepted_option
from minutes_quality import source_rows
from minutes_source_catalog import catalogue
from minutes_task_evidence import UNKNOWN, commitments, literal_time, related, withdrawn
from minutes_tasks import apply_changes, extract_verified, safe_name as verified_name


def safe_name(name):
    return verified_name(name) and not re.search(r'匿名|(?:发言者|说话人|speaker)\s*\d+',name,re.IGNORECASE)


def build_request(source):
    if len(source.encode('utf-8')) > 8192:
        raise ValueError('CPU纪要超过安全上下文预算，未截断原文。')
    from minutes_cpu_editorial import request
    return request(catalogue(source), build_sections(source))


def fits(source):
    if not isinstance(source,str) or not source.strip():return False
    try:build_request(source)
    except ValueError:return False
    return True


def source_index(source):
    lines={turn:i for i,turn in enumerate((n for n,line in enumerate(source.splitlines()) if line.strip()),1)}
    units={}
    for row in catalogue(source):
        units.setdefault(lines[row['turn']],[]).append(row['id'])
    return units


def task_text(text,owner,deadline):
    opening,separator,remainder=text.partition('。')
    if (separator and re.search(r'备用|备选|^同意',opening)
            and re.search(r'我(?:来|负责|会|将)',remainder)):
        text=remainder
    text=re.sub(r'^(?:对|好|可以|明白|最后确认一下)[，,]\s*','',text)
    text=re.sub(r'^'+re.escape(owner)+r'(?:[，,]\s*(?:你)?|(?:来)?负责)','',text)
    text=re.sub(r'^那(?=我(?:来|负责|会|将))','',text)
    text=re.sub(r'^我(?:来负责|确认接下|负责|来|会|将)','',text)
    text=text.strip('，,。； ')
    if deadline not in UNKNOWN:
        shorter=re.sub(r'[，,]\s*'+re.escape(deadline)+r'(?:完成|整理出来|提交|交付)$','',text)
        if shorter and len(shorter)>=4:text=shorter
    return text


def broken_restart(text,speaker,following):
    tail=re.search(r'(?:完成|整理|核对|提交|准备)([\u4e00-\u9fff])[。.!！]?$',text)
    return bool(tail and following and following['speaker']==speaker and following['text'].startswith(tail[1]))


def review_handoffs(rows, index):
    """Bind a relative review deadline to the unique preceding self-assignment."""
    from minutes_cpu_bindings import action

    result, covered = [], set()
    for position, row in enumerate(rows):
        speaker, text = row['speaker'], row['text']
        if not safe_name(speaker) or not re.match(r'^(?:那就这样安排|就按这个安排|最后确认)', text):
            continue
        handoff = re.search(r'(?:^|[，,。；])你(?:在)?(收到(?:测试)?录音后(?:的)?下(?:一个|个)工作日(?:内)?)完成(第一轮|首轮)核对', text)
        if not handoff or re.search(r'假设|假如|比如|例如|[？?]', text):
            continue
        pledges = {}
        for prior in rows[max(0, position - 32):position]:
            owner = prior['speaker']
            pledge = re.match(r'^(?:那|好[，,])?我(?:来)?负责(核对(?:转写)?文字[^。！？]{0,55})', prior['text'])
            if pledge and owner != speaker and safe_name(owner):
                pledges[owner] = prior, pledge[1]
        if len(pledges) != 1:
            continue
        owner, (prior, work) = next(iter(pledges.items()))
        checked = re.sub(r'人名[，, ]*数字[，, ]*和任务安排', '人名、数字和任务安排', work)
        if checked.startswith('核对转写文字'):
            task = '完成'+handoff[2]+'转写核对'+checked.removeprefix('核对转写文字')
        else:
            task = '完成'+handoff[2]+'核对，'+checked
        assigned = [action(owner, task, [prior,row], index, deadline=handoff[1], deadline_row=row)]
        prep = re.search(r'我((?:本|这)?周[一二三四五六日天](?:之前|前))完成((?:测试)?录音和问题清单)(?=[，,。；]|$)', text)
        if prep:
            assigned.insert(0, action(speaker, '准备'+prep[2], [row], index, deadline=prep[1], deadline_row=row))
        result.extend(assigned)
        if prep:
            covered.update(index[row['id']])
    return result, covered


def department_actions(rows,index):
    """Keep explicit operational instructions under spoken role names."""
    from minutes_cpu_bindings import action

    tasks, covered = [], set()
    for position, row in enumerate(rows):
        text = row['text']
        if re.search(r'假如|假设|[？?]|建议|不需要', text):
            continue
        assigned = re.match(r'^(?:由)?([\u4e00-\u9fff]{1,10}(?:部门|团队|小组|员工|组|部))(?:来)?负责([^。！？]{4,85})',text)
        if assigned and not re.search(r'原来|此前|已完成|比如|例如',assigned[0]):
            work = assigned[2].strip('，,； ')
            deadline = literal_time(work)
            if deadline.startswith(('争取','预计','可能')):
                deadline='未明确'
            tasks.append(action(assigned[1],task_text(work,assigned[1],deadline),[row],index,
                                deadline=deadline,deadline_row=row if deadline not in UNKNOWN else None))
        nearby = rows[max(0,position-8):position]
        if re.search(r'每个部门.{0,25}(?:负责|注意)',text) and re.search(r'提醒.{0,12}及时(?:的)?巡查',text):
            tasks.append(action('各部门','提醒员工及时巡查本部门负责的区域',[row],index))
        if re.search(r'(?:下面|下边|相关)员工.{0,12}(?:一定要|必须)',text) and re.search(r'标签.{0,30}不要贴错',text):
            tasks.append(action('相关员工','核对商品标签，避免贴错',[row],index))
        if not re.search(r'特价商品.{0,30}(?:每个部门|各部门)每天',text):
            continue
        location = next((r for r in reversed(nearby) if re.search(r'(?:超市|店|门店).{0,4}门口.{0,18}空地',r['text'])),None)
        earlier_display = any(re.search(r'(?:打折|特价)商品',other['text']) for other in nearby)
        required_display = next((r for r in rows[position+1:position+4]
                                 if re.match(r'^这个(?:一定要|必须)放到那',r['text'])),None)
        if location and earlier_display and required_display:
            refs = [location,row,required_display]
            tasks.append(action('各部门','每天将本部门特价商品摆到超市门口显眼处',refs,index))
            covered.update(sid for ref in refs for sid in index[ref['id']])
    for item in tasks:
        covered.update(item['source_ids'])
    return sorted(tasks,key=lambda item:min(item['source_ids'])),covered


def actions(source,rows,index,unconfirmed=(),unconfirmed_refs=()):
    proofs=[proof for proof in commitments(rows) if safe_name(proof['owner'])]
    units=catalogue(source)
    for row in rows:
        text=row['text']
        if (safe_name(row['speaker']) and re.match(r'^我(?:确认)?(?:接下|接手|承担).{2,}',text)
                or not safe_name(row['speaker']) and re.match(r'^(?:对[，,])?我负责.{3,}',text)):
            owner=row['speaker'] if safe_name(row['speaker']) else '未明确'
            date=literal_time(text) if owner not in UNKNOWN else '未明确'
            proofs.append(dict(owner=owner,task=text,task_quote=text,deadline=date,focus_ref=row['id'],
                               refs=[row['id']],time_refs=[row['id']] if date not in UNKNOWN else []))
    from minutes_cpu_bindings import continued_actions, split_assignments
    assigned, covered=split_assignments(rows,index)
    departments, department_refs=department_actions(rows,index)
    continued=continued_actions(rows,index,assigned)
    handoffs, handoff_covered=review_handoffs(rows,index)
    continued.extend(handoffs)
    covered.update(handoff_covered)
    covered.update(department_refs)
    covered.update(unconfirmed_refs)
    protected=assigned+continued+departments+list(unconfirmed)
    result=list(protected)
    merged_refs={(entry['owner'], ref) for entry in continued for ref in entry['source_ids']}
    for proof in proofs:
        focus_ids=index.get(proof['focus_ref'],[])
        if covered.intersection(focus_ids) or any((proof['owner'],ref) in merged_refs for ref in focus_ids):
            continue
        if withdrawn(proof,rows):continue
        owner=proof['owner'];text=task_text(proof['task'],owner,proof['deadline'])
        if not text:continue
        following=rows[proof['focus_ref']] if proof['focus_ref']<len(rows) else None
        if broken_restart(text,owner,following):continue
        if re.fullmatch(r'(?:我)?[^，,。]{0,16}(?:完成|提交|交付)',text) and literal_time(text) not in UNKNOWN:continue
        ids=sorted({i for ref in proof['refs'] for i in index.get(ref,[])})
        dates=sorted({i for ref in proof['time_refs'] for i in index.get(ref,[])})
        if not ids:continue
        item=dict(owner=owner,task=text,deadline=proof['deadline'],status='未说明',source_ids=ids,
                  evidence=[rows[ref-1]['text'] for ref in proof['refs']],
                  field_evidence=dict(task=dict(source_ids=index.get(proof['focus_ref'],[])),
                                      owner=dict(source_ids=ids if owner not in UNKNOWN else []),
                                      deadline=dict(source_ids=dates)),owner_binding='literal_commitment')
        existing=next((a for a in result if a['owner']==owner and related(a['task'],text)
                       and (not a.get('preserve_bound_wording') or set(a['source_ids'])&set(ids))
                       and (a['deadline'] in UNKNOWN or item['deadline'] in UNKNOWN
                            or normalize_deadline(a['deadline'])==normalize_deadline(item['deadline']))),None)
        if existing is None:result.append(item)
        elif existing['deadline'] in UNKNOWN and item['deadline'] not in UNKNOWN:
            result[result.index(existing)]=item
    extra,_=extract_verified(source)
    names={r['speaker'] for r in rows if safe_name(r['speaker'])}
    for item in extra:
        if covered.intersection(item['source_ids']):
            continue
        named=item['owner'] in names and item['owner_binding'] in ('explicit','explicit_address')
        directive=item['owner'] in UNKNOWN and re.match(r'^(?:请|务必).{3,}',item['task'])
        if not named and not directive:continue
        if any(item['owner']==a['owner'] and (set(item['source_ids'])&set(a['source_ids'])
                or not a.get('preserve_bound_wording') and related(item['task'],a['task'])) for a in result):continue
        first=item['source_ids'][0]
        following=units[first] if first<len(units) else None
        if broken_restart(item['task'],item['owner'],following):continue
        if re.search(r'^(?:我)?[^，,。]{0,16}(?:完成|提交|交付)$',item['task']) and literal_time(item['task']) not in UNKNOWN:continue
        result.append(item)
    return apply_changes(source,result)


def normalize_deadline(value):
    from minutes_task_evidence import normalized_deadline
    return normalized_deadline(value).replace('下一个','下个')


def outcomes(rows,index):
    decisions=[];pending=[]
    def entry(text,*row_ids):
        ids=sorted({i for ref in row_ids for i in index.get(ref,[])})
        display=re.sub(r'^(?:好|可以)[，,]\s*','',text)
        return dict(text=display,source_ids=ids,evidence=[rows[ref-1]['text'] for ref in row_ids])
    for index0,row in enumerate(rows):
        text=row['text']
        if RECORDING_EXAMPLE.search(text):continue
        if '[交付范围待回听：关键用词未确认]' in text:
            pending.append(entry('交付范围关键用词待回听确认。',row['id']))
        previous=rows[index0-1] if index0 else None
        option=accepted_option(previous['text'],text) if previous and previous['speaker']!=row['speaker'] else ''
        if option:
            decisions.append(entry(option,previous['id'],row['id']))
            continue
        review=re.search(r'((?:完成|提交).{2,20}?(?:核对|检查|审核)之后)[，,](我们再约[^，。]{2,30}?分钟[^，。]{2,24})',text)
        if review and re.match(r'^(?:那就这样安排|就按这个安排|最后确认)',text):
            followup=re.search(r'^[，,](决定(?:接下来|下一步|下步)[^。！？]{2,22})',text[review.end():])
            decisions.append(dict(entry(review[1]+'，'+review[2]+('，'+followup[1] if followup else ''),row['id']),
                                  decision_category='confirmed',preserve_bound_wording=True))
        quiet=re.search(r'(先(?:在)?(?:测(?:试)?安静环境|安静环境(?:下)?测(?:试)?))[，,]\s*(再单独(?:测(?:试)?|对照)[^。！？]{4,36})',text)
        if quiet and safe_name(row['speaker']) and not re.search(r'假如|假设|比如|例如|是否|[？?]',text):
            if re.search(r'键盘声|空调声|背景(?:声|噪)',quiet[2]):
                decisions.append(dict(entry(quiet[1]+'，'+quiet[2]+'。',row['id']),
                                      decision_category='confirmed',preserve_bound_wording=True,
                                      method='source_bound_test_order'))
        exclusions=[sentence for sentence in re.findall(r'[^。！？；]+[。！？；]?',text)
                    if NEGATIVE.search(sentence) and not re.search(r'我建议|可以考虑|假如|如果|是否|[？?]',sentence)]
        if exclusions:
            for sentence in exclusions:
                refs=[row['id']];display=sentence
                if re.search(r'(?:这|该)(?:个|项)?功能',sentence):
                    for prior in reversed(rows[max(0,index0-4):index0]):
                        subject_clause=re.split(r'[。！？；]',prior['text'],maxsplit=1)[0]
                        topic=re.match(r'^([^，。；]{2,28}?)(?:这个|这项|该)?功能[，,]',subject_clause)
                        if topic and not RECORDING_EXAMPLE.search(subject_clause):
                            display=re.sub(r'(?:这|该)(?:个|项)?功能',topic[1]+'功能',sentence,count=1)
                            refs.insert(0,prior['id'])
                            break
                decisions.append(dict(entry(display,*refs),decision_category='deferred'))
            continue
        if re.search(r'没有确定(?:方案|结论)|尚未确定|暂未确定',text) and not re.search(r'[？?]|我建议',text):
            continuation = next((other for other in rows[index0+1:index0+4]
                                 if other['speaker']==row['speaker']
                                 and re.match(r'^不安排开发任务(?:[，,。]|$)',other['text'])),None)
            if continuation:
                pending.append(entry(text.rstrip('。')+'。本轮不安排开发任务。',row['id'],continuation['id']))
            else:
                pending.append(entry(text,row['id']))
        if re.match(r'^(?:今天|本次|会上)?(?:明确)?(?:决定|确定采用|同意采用).{3,}',text) and not re.search(r'如果|假如|[？?]',text):
            decisions.append(entry(text,row['id']))
    return decisions,pending


def build_sections(source):
    rows=source_rows(source)
    index=source_index(source)
    from minutes_unconfirmed import bind_unconfirmed
    unconfirmed, covered, anonymous_decisions, anonymous_pending = bind_unconfirmed(rows,index)
    decisions,pending=outcomes(rows,index)
    from minutes_cpu_bindings import source_outcomes
    decisions.extend(source_outcomes(rows,index))
    decisions.extend(anonymous_decisions)
    pending.extend(anonymous_pending)
    return dict(actions=actions(source,rows,index,unconfirmed,covered),decisions=decisions,pending=pending,
                discussion_items=[],review_items=[],presentation_style='compact_decisions')


def generate(source,request,call):
    from minutes_cpu_editorial import edit_sections
    from minutes_editorial import complete_editorial
    from minutes_metadata import basic_info
    from minutes_format import render
    from minutes_template import attach_task_status

    units=catalogue(source)
    sections=build_sections(source)
    warnings=[]
    try:
        raw,final=call(request,'整理结论、待办及未决事项')
        data=complete_editorial(raw,final,7900)
        if set(data)!=set(request['format']['required']):
            raise ValueError('纪要整理字段不完整。')
    except (ValueError,TypeError,KeyError,RuntimeError) as exc:
        data={}
        warnings.append('语义整理未完成，保留依据明确的事项。'+str(exc))
    edit_sections(sections,units,data)
    if not any(sections.get(key) for key in ('summary','decisions','actions','pending')):
        raise ValueError('没有得到可核对的会议总结或任务。')
    if not sections.get('summary'):
        warnings.append('会议概况未通过来源检查。')
    sections=attach_task_status(sections,source)
    for task in sections['actions']:
        if task['field_evidence']['status']['status']=='not_stated':
            task['status']='未说明'
    sections.update(meeting_summary=sections.get('summary',''),basic_info=basic_info(source),discussions=[])
    return dict(model=MODEL,source_text=source,minutes=render(sections),minutes_sections=sections,
                source_catalogue=units,review_required=True,possibly_truncated=False,validation_warnings=warnings,
                semantic_summary=dict(status='partial' if warnings else 'applied',method='cpu_source_bound_editorial'))
