"""Discussion coverage is separate from already verified assignment tables.

These literal/concept checks identify omissions; they do not prove entailment.
"""
import re
from minutes_core import source_units
from minutes_coverage import HEADER_LABELS,context_limited

OBJECTIVE=re.compile(r'(?:这次|本次|今天).{0,8}重点(?:看|关注|验证|检查)|(?:会议目的|主要目标|本次目标|讨论目的)(?:是|在于|包括|：)')
CRITERIA=re.compile(r'(?:主要|重点)(?:看|检查|核查|核对)|(?:验收标准|检查标准|检查重点)(?:是|包括|：)')
PROGRESS=re.compile(r'目前|当前|现阶段|已经.{0,12}(?:一半|完成)|缺少|存在.{0,8}问题|遇到.{0,8}问题')
PROPOSAL=re.compile(r'(?:^|[，；])(?:我)?(?:建议|提议|推荐)')
UNKNOWN=re.compile(r'未确认|未知|分段|S\d+')

def verified_task_ids(sections):
    ids=set()
    for a in sections.get('actions',[]):
        proof=a.get('field_evidence',{})
        if not a.get('owner') or UNKNOWN.search(a['owner']):continue
        if all(proof.get(f,{}).get('status')=='supported' and proof[f].get('quotes') and proof[f].get('source_ids') for f in ['task','owner']):ids.update(a.get('source_ids',[]))
    return ids

def concept_check(clause):
    if re.search(r'分别.{0,5}(?:效果|表现)',clause):return dict(label='分别评估不同材料的效果',patterns=[r'分别|对比|比较',r'效果|表现|评估'])
    if re.search(r'建议.{0,12}(?:写成|标成|当成|误|已确)',clause):return dict(label='建议与决定的区分',patterns=[r'建议|提议',r'决定|决议|已确定|已确认',r'误|错|区分|写成|标成|当成|混淆|作为'])
    if re.search(r'(?:错|错误).{0,4}(?:负责人|责任人)',clause):return dict(label='负责人归属是否正确',patterns=[r'负责人|责任人',r'准确|正确|错误|写错|归属|错配|核对|核查|检查'])
    if re.search(r'遗漏|漏掉|漏记',clause):return dict(label='重要内容是否遗漏',patterns=[r'遗漏|漏掉|漏记|完整|齐全|缺失'])
    if re.search(r'匹配.{0,12}姓名|姓名.{0,12}匹配',clause):return dict(label='姓名匹配',patterns=[r'姓名|名字',r'匹配|识别|辨认|对应'])
    if re.search(r'准确概括',clause):return dict(label='概括是否准确',patterns=[r'概括|总结|摘要',r'准确|正确|忠实'])
    return dict(label=clause,fragment=clause)

def discussion_plan(source,sections):
    """Bound high-value discussion obligations to immutable source IDs."""
    if not verified_task_ids(sections):return []
    units=source_units(source);plan=[];claimed=set()
    for priority,kind,pattern in [(0,'目的',OBJECTIVE),(1,'检查标准',CRITERIA),(2,'现状或问题',PROGRESS),(3,'建议',PROPOSAL)]:
        for index,u in enumerate(units):
            if u['id'] in claimed or u['speaker'] in HEADER_LABELS or context_limited(units,u):continue
            match=pattern.search(u['text'])
            if not match:continue
            if kind=='检查标准' and OBJECTIVE.search(u['text']):continue
            if kind=='现状或问题' and PROPOSAL.search(u['text']):continue
            group=[u];tail=u['text'][match.end():] if kind in ['目的','检查标准'] else u['text']
            if index+1<len(units):
                nxt=units[index+1]
                same=bool(u['speaker'] and not UNKNOWN.search(u['speaker']) and nxt['speaker']==u['speaker'] and nxt['turn']-u['turn']<=1)
                if same and ((kind=='目的' and re.match(r'^另一个',nxt['text'])) or (kind=='检查标准' and re.search(r'(?:已确|已定|以及|和)[。]$',u['text'])) or (kind=='建议' and re.match(r'^一种|^另一种',nxt['text']))):
                    group.append(nxt);tail+='；'+nxt['text']
            if kind=='目的' and index and re.match(r'^(?:这次|本次|今天)',u['text']):
                prev=units[index-1]
                if prev['speaker']==u['speaker'] and not UNKNOWN.search(u['speaker']) and u['turn']-prev['turn']<=1 and re.search(r'讨论|议题|安排|目的',prev['text']):group.insert(0,prev)
            checks=[]
            for clause in re.split(r'[，；。]',tail):
                clause=re.sub(r'^(?:一个是|另一个是|有没有|能不能|是否|或者|另外|同样|以及|一种是|另一种是)','',clause.strip())
                if re.fullmatch(r'[两三四五六七八九十\d]+(?:个|项)(?:功能|重点|问题)',clause):continue
                if len(clause)<4 or re.search(r'我(?:负责|周|会|将)|下班前|一起提交',clause):continue
                # Do not demand completion of an unintelligible dangling term.
                if re.search(r'^(?:已经确定的决定|不再只是复制对话)$',clause):continue
                checks.append(concept_check(clause))
            if not checks:continue
            # Primary purpose and criteria get room before supplementary topics.
            ids=[g['id'] for g in group]
            plan.append(dict(kind=kind,source_ids=ids,original=[g['text'] for g in group],checks=checks))
            claimed.update(ids)
            if len(plan)>=4:return plan
    return plan

def matches_check(text,check):
    if check.get('patterns'):return all(re.search(p,text) for p in check['patterns'])
    from minutes_semantic import overlap_support
    return overlap_support(text,check.get('fragment',''),[])

def validate_coverage(sentences,plan,sections):
    errors=[]
    for group in plan:
        selected=[s for s in sentences if isinstance(s,dict) and isinstance(s.get('text'),str) and set(s.get('source_ids',[]))&set(group['source_ids'])]
        text=''.join(s['text'] for s in selected)
        for check in group['checks']:
            if not matches_check(text,check):errors.append('讨论内容遗漏'+group['kind']+'“'+check['label']+'”，请依据编号'+','.join(map(str,group['source_ids']))+'概括；不能只附编号。')
    # A verified table is not a reason to repeat an assignment twice in prose.
    for a in sections.get('actions',[]):
        ids=set(a.get('source_ids',[]));owner=a.get('owner','');matching=[]
        for i,s in enumerate(sentences):
            if owner and owner in s.get('text','') and ids and ids<=set(s.get('source_ids',[])) and re.search(r'负责|提交|交付',s['text']):matching.append(i+1)
        if len(matching)>1:errors.append('第'+','.join(map(str,matching))+'条重复同一人的任务；任务和期限已保留在待办表，讨论内容优先概括目的、理由、方案和检查标准。')
    return errors


def structured_schema(plan,item_schema,allowed_ids):
    """Give each required topic its own slot and its own source catalogue."""
    import copy
    topics={}
    for n,group in enumerate(plan,1):
        row=copy.deepcopy(item_schema);ids=group['source_ids']
        row['description']='概括'+group['kind']+'；保留全部实质信息，不重复任务表，不补充原文没有的事实。'
        row['properties']['source_ids']=dict(type='array',items=dict(type='integer',enum=ids),minItems=len(ids),maxItems=len(ids),uniqueItems=True)
        topics['topic_'+str(n)]=row
    extra=copy.deepcopy(item_schema);extra['properties']['source_ids']['items']['enum']=allowed_ids
    return dict(type='object',properties=dict(topics=dict(type='object',properties=topics,required=list(topics),additionalProperties=False),extra_discussion=dict(type='array',items=extra,maxItems=2)),required=['topics','extra_discussion'],additionalProperties=False)

def unpack_topics(parsed,plan):
    if not isinstance(parsed,dict):return None
    if 'topics' not in parsed:return parsed.get('sentences')
    topics=parsed['topics'];keys=['topic_'+str(n) for n in range(1,len(plan)+1)]
    extra=parsed.get('extra_discussion',[])
    if not isinstance(topics,dict) or set(topics)!=set(keys) or not isinstance(extra,list) or len(extra)>2:raise ValueError('必填讨论议题缺失或格式不合法。')
    return [topics[k] for k in keys]+extra
