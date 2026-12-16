"""Task specialist: compact source references plus conservative literal checks."""
import re,hashlib,copy
from minutes_source_catalog import clauses
from minutes_core import explicit_owner
WORK=r'整理|联系|确认|核对|检查|测试|修复|开发|实现|处理|完成|跟进|安排|提交|提供|编写|准备|收集|记录|补充|设计|部署|对接|通知|评估|验证|制定'
BAD=re.compile(r'我建议|我们建议|^建议|可以考虑|最好|我希望|希望能|争取|尽量|据说|听说|转述|他说|她说|声称|(?:表示|提到).{0,6}我(?:负责|来|会)|例如|比如|举例|[“"「].*我(?:负责|来|会)|不要把|不接|不负责|不再负责|不要|不得|禁止|暂不|先不|不再|不需要|不用|无需|不必|尚未决定|还没有决定|未确定|尚未确定|^(?:要不要|是否)|[？?]')
COMPLETED=re.compile(r'已经完成|已完成|完成了|做完了|已经做完|已提交|已经提交|已(?:经)?收集完成')
TIME=re.compile(r'(?:本周|这周|下周)(?:[一二三四五六日天])?(?:上午|下午|晚上|中午)?(?:之前|以前|前|内)?|(?:周|星期)[一二三四五六日天](?:上午|下午|晚上|中午)?(?:[零〇一二三四五六七八九十\d]{1,3}点(?:半)?)?(?:之前|以前|前)?|(?:明天|后天|今天)(?:上午|下午|晚上|中午)?(?:之前|以前|前)?|(?:\d{4}年)?\d{1,2}月\d{1,2}[日号](?:之前|以前|前)?')
UNKNOWN=re.compile(r'未确认|未知|未明确|分段|S\d+|待确认')

def safe_name(name):return bool(name and not UNKNOWN.search(name))
def time_value(text):
    from minutes_source_facts import source_deadline
    original=source_deadline(text)
    if original!='未明确':return original
    if re.search(r'不保证|不能保证|不能承诺|不承诺|不一定|预计|争取|尽量|可能|未定|再定|不确定|不能确定',text):return '未明确'
    found=list(dict.fromkeys(TIME.findall(text)))
    return found[0] if len(found)==1 else '未明确'

def time_only(text):
    date=time_value(text)
    return date!='未明确' and bool(re.fullmatch(r'\s*(?:完成|提交|交付|检查|截止)?\s*',text.replace(date,'')))

def is_blocked(c,all_clauses):
    text=c['text'];sentence=c['sentence']
    if BAD.search(text) or COMPLETED.search(text) or re.search(r'(?:不是|并非|不|没|未).{0,3}(?:负责|承担|完成)',text):return True
    if re.search(r'取消|停止|改由|改到|改为|延期到|推迟到|提前到',text):return True
    if re.search(r'如果|假如|要是',sentence) and not re.search(r'(?:我(?:会|负责|来|将)|请|务必)',sentence):return True
    if BAD.search(sentence):return True
    previous=[p for p in all_clauses if p['id']<c['id'] and p['speaker']==c['speaker'] and p['source_id']==c['source_id']]
    return bool(previous and re.search(r'如果|假如|要是',previous[-1]['text']) and re.search(r'可以|有空|尽量|争取',text))

def owner_for(c,all_clauses):
    text=c['text'];owner=explicit_owner(text,c['speaker'])
    if safe_name(owner):return owner,[c],'explicit'
    if re.search(r'我们|你们|他们|她们|由.{1,12}负责|[\u4e00-\u9fff]{2,4}负责',text):return '待确认',[],'unknown'
    if re.match(r'^你',text):
        address=next((p for p in all_clauses if p['id']==c['id']-1 and p['source_id']==c['source_id']),None)
        names={p['speaker'] for p in all_clauses if safe_name(p['speaker'])}
        if address and address['text'] in names:return address['text'],[address,c],'explicit_address'
    # A new subject (especially 你/我们/具名指派) closes self-pledge scope.
    if re.match(r'^(?:你|我们|你们|他|她|由|另外|还有|至于|不过|但是|如果|假如|要是)',text):return '待确认',[],'unknown'
    if not re.match(r'^(?:(?:完成|提交|确认|测试).{0,16}后|然后|随后|后续|并且|同时|再|并)?(?:'+WORK+r')',text):return '待确认',[],'unknown'
    previous=[p for p in all_clauses if p['id']<c['id']]
    for p in reversed(previous[-3:]):
        if p['speaker']!=c['speaker'] or c['turn']-p['turn']>1:break
        if is_blocked(p,all_clauses) or re.match(r'^(?:你|我们|你们|他|她|由|另外|还有|至于|不过|但是)',p['text']):break
        owner=explicit_owner(p['text'],p['speaker'])
        if safe_name(owner) and owner==c['speaker'] and re.match(r'^我(?:负责|来|会|将)',p['text']):return owner,[p,c],'self_pledge_continuation'
    return '待确认',[],'unknown'

def cue(c,all_clauses):
    if is_blocked(c,all_clauses) or time_only(c['text']):return False
    text=c['text']
    if not re.search(WORK,text):return False
    owner,_,relation=owner_for(c,all_clauses)
    if relation!='unknown':return True
    return bool(re.match(r'^(?:请|务必|需要|安排|你(?:负责|来|先|这周|本周|下周)|后续跟进|(?:完成|提交|确认|测试).{0,16}后安排|(?:本周|这周|下周|周[一二三四五六日天])(?:之前|前|内)?(?:先|优先)?(?:'+WORK+r'))',text))

def extract_verified(source,hints=(),focus_ids=None):
    all_clauses=clauses(source);by_id={c['id']:c for c in all_clauses};audit=dict(rejected=[],recovered=[],unresolved=[])
    selected=set()
    for item in hints:
        if not isinstance(item,dict) or set(item)!={'id','owner_ref','time_ref'} or any(type(item[k]) is not int for k in item):
            audit['rejected'].append(dict(candidate=item,reason='任务引用结构错误'));continue
        if item['id'] not in by_id or any(item[k]!=0 and item[k] not in by_id for k in ['owner_ref','time_ref']):
            audit['rejected'].append(dict(candidate=item,reason='原文编号不存在'));continue
        selected.add(item['id'])
    expected={c['id'] for c in all_clauses if cue(c,all_clauses)}
    if focus_ids is not None:expected&=set(focus_ids);selected&=set(focus_ids)
    audit['recovered']=sorted(expected-selected)
    actions=[]
    for identifier in sorted(selected|expected):
        c=by_id[identifier]
        model_directive=identifier in selected and not is_blocked(c,all_clauses) and bool(re.match(r'^(?:后续|接下来|下一步|先|再)?(?:'+WORK+r').{2,}',c['text'])) and not time_only(c['text'])
        if not cue(c,all_clauses) and not model_directive:
            audit['rejected'].append(dict(clause_id=identifier,reason='没有可核实的任务承诺、指派或安排'));continue
        owner,owner_rows,relation=owner_for(c,all_clauses)
        date=time_value(c['text']);time_rows=[c] if date!='未明确' else []
        if date=='未明确':
            nxt=by_id.get(identifier+1)
            if nxt and nxt['source_id']==c['source_id'] and time_only(nxt['text']):
                date=time_value(nxt['text']);time_rows=[nxt]
        # No date inheritance from another task or speaker, even with a model hint.
        pre=re.match(r'^((?:完成|提交|确认|测试).{0,16}后)',c['text'])
        precondition=pre[1] if pre else ''
        if not precondition:
            condition=next((p for p in all_clauses if p['id']==identifier-1 and p['source_id']==c['source_id'] and re.match(r'^(?:如果|只有|待|等)',p['text'])),None)
            if condition:precondition=condition['text']
        condition_rows=[p for p in all_clauses if p['source_id']==c['source_id'] and precondition and precondition in p['text']]
        def proof(rows):return dict(source_ids=sorted({p['source_id'] for p in rows}),quotes=list(dict.fromkeys(p['text'] for p in rows)),status='supported' if rows else 'not_stated')
        related=[c]+owner_rows+time_rows+condition_rows
        task=re.sub(r'^我(?:负责|来|会|将)','',c['text']).strip()
        if owner!='待确认':task=re.sub(r'^(?:由)?'+re.escape(owner)+r'(?:来)?负责','',task).strip()
        fields=dict(task=proof([c]),owner=proof(owner_rows),deadline=proof(time_rows),precondition=proof(condition_rows),status=proof([]))
        scheduled=bool(date!='未明确' and re.search(r'检查进度|开会|开.{0,4}会|复查|进度检查',c['text']) and not re.search(r'之前|以前|前|截止',date))
        if precondition and precondition not in task:task=precondition+'，'+task
        action=dict(task=task,owner=owner,deadline=date,time_kind='scheduled' if scheduled else 'deadline' if date!='未明确' else 'not_stated',precondition=precondition,status='未说明',evidence=list(dict.fromkeys(p['text'] for p in related)),source_ids=sorted({p['source_id'] for p in related}),field_evidence=fields,owner_binding=relation,clause_id=identifier)
        if scheduled:action['time_constraint']='安排时间'
        action['fact_id']=hashlib.sha256((source+'\0'+str(identifier)+'|'+owner).encode()).hexdigest()[:20]
        actions.append(action)
    unique={}
    for action in actions:
        key=tuple(re.sub(r'[\s，,。；;]','',action[k]) for k in ['task','owner','deadline','precondition'])
        if key not in unique:unique[key]=action
        else:
            kept=unique[key]
            kept['source_ids']=sorted(set(kept['source_ids']+action['source_ids']))
            kept['evidence']=list(dict.fromkeys(kept['evidence']+action['evidence']))
    return list(unique.values()),audit

def apply_changes(source,actions):
    """Reuse exact topic matching, supplement only explicit literal date changes."""
    from minutes_changes import change_events,matches_topic,change_context_allowed
    events=change_events(source);all_clauses=clauses(source)
    names={c['speaker'] for c in all_clauses if c['speaker']}
    for c in all_clauses:
        if not change_context_allowed(c['sentence']):continue
        assigned=re.fullmatch(r'(.{2,40}?)改由('+('|'.join(re.escape(n) for n in sorted(names,key=len,reverse=True)))+r')负责',c['text']) if names else None
        if assigned and not any(e['id']==c['source_id'] and e['kind']=='reassign' and e['topic']==assigned[1] for e in events):events.append(dict(kind='reassign',id=c['source_id'],topic=assigned[1],owner=assigned[2],quote=c['text'],clause=c['text']))
        match=re.fullmatch(r'(.{2,40}?)(?:改到|改为|延期到|推迟到|提前到)(.+)',c['text'])
        if not match:continue
        date=time_value(match[2])
        if date!='未明确' and not any(e['id']==c['source_id'] and e['kind']=='reschedule' and e['topic']==match[1] for e in events):events.append(dict(kind='reschedule',id=c['source_id'],topic=match[1],deadline=date,quote=c['text'],clause=c['text']))
    result=copy.deepcopy(actions)
    for event in sorted(events,key=lambda e:e['id']):
        kept=[]
        for a in result:
            anchor=min(a.get('field_evidence',{}).get('task',{}).get('source_ids') or a.get('source_ids') or [10**9])
            if event['id']<anchor or not matches_topic(a['task'],event['topic'],names):kept.append(a);continue
            if event['kind']=='cancel':continue
            proof=dict(source_ids=[event['id']],quotes=[event['clause']],status='supported')
            if event['kind']=='reassign':a['owner']=event['owner'];a['owner_binding']='explicit_reassignment';a.setdefault('field_evidence',{})['owner']=proof
            elif event['kind']=='reschedule':a['deadline']=event['deadline'];a['time_kind']='deadline';a.setdefault('field_evidence',{})['deadline']=proof
            a['source_ids']=sorted(set(a.get('source_ids',[])+[event['id']]))
            a['evidence']=list(dict.fromkeys(a.get('evidence',[])+[event['clause']]))
            a.setdefault('task_changes',[]).append(copy.deepcopy(event));kept.append(a)
        result=kept
    return result
