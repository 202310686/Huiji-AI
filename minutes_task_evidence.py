"""Literal task/field bindings shared by 4B and 8B; never infer calendar dates."""
import copy,re
UNKNOWN={'','未明确','待确认'}
WORK=r'准备|整理|核对|检查|汇总|统计|联系|编写|提交|发送|安排|组织|约|录制|测试|修复|开发|处理|跟进|提供|确认|记录|完成'
EXAMPLE=re.compile(r'比如|例如|举例|假设|假如')
BLOCK=re.compile(r'我建议|可以考虑|最好|不负责|不再|不需要|不安排|已经完成|已完成|完成了|做完了|不要把|不能把')
RELATIVE_TRIGGER=re.compile(r'((?:收到|拿到|取得|提交|完成|确认|通过|结束)[^，,。；]{1,28}?(?:之后|以后|后))')
RELATIVE_LIMIT=re.compile(r'(?:下一个|下个|第一个|一个|一|[二三四五六七八九十两\d]+个?)工作日(?:之内|以内|内|前)?')
PAIR=re.compile(r'(?:^|[，,。；])\s*(我[^，,。；]+)[，,]\s*(你(?:在|负责|来|先|要|需要)[^，,。；]+)')
STOP={'负责','完成','之前','之后','工作','任务','本周','周五','周四','中午','下班','下个','一个','我们','这个','进行','需要','第一','收到','以后','安排'}
def grams(text):
 text=re.sub(r'(?:在)?收到[^，,。；]{1,35}后(?:的)?(?:下一个|下个|第一个|一个|一)工作日(?:内)?','',text)
 text=re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]','',text)
 return {text[i:i+2] for i in range(len(text)-1)}-STOP
def related(a,b):
 x,y=grams(a),grams(b);shared=x&y
 groups=[('检查','核对'),('整理','编写','准备','提交','发送'),('汇总','统计'),('约','组织','复盘')]
 def category(t):
  t=re.sub(r'^.*?我(?:负责|也会|会|来|将|先)','',t)
  hits=[(t.find(word),index) for index,group in enumerate(groups) for word in group if word in t]
  return min(hits)[1] if hits else None
 ca,cb=category(a),category(b)
 if ca is not None and cb is not None and ca!=cb:return False
 return len(shared)>=2
def literal_time(text):
 text=EXAMPLE.split(text,1)[0]
 if re.search(r'不承诺|不保证|不确定|再定|未定|日期等',text):return '未明确'
 for trigger in RELATIVE_TRIGGER.finditer(text):
  between=text[trigger.end():]
  boundary=re.split(r'[。；;]|(?:如果|假如|否则)',between,maxsplit=1)[0]
  tail=RELATIVE_LIMIT.search(boundary)
  if tail and tail.start()<=14:
   connector='的' if boundary.startswith('的') else ''
   return trigger[0]+connector+tail[0]
 from minutes_deadlines import PHRASE
 hits=list(dict.fromkeys(m[0].strip() for m in PHRASE.finditer(text)))
 return hits[0] if len(hits)==1 else '未明确'
def commitments(rows):
 roster={r['speaker'] for r in rows if r['speaker'] and not re.search(r'未确认|匿名|分段|未知',r['speaker'])};out=[];pairs=[]
 for r in rows:
  text=r['text'];body=EXAMPLE.split(text,1)[0];owner=None;refs=[r['id']]
  for sentence in re.split(r'[。；;]',body)[1:]:
   sentence=sentence.strip()
   for name in roster:
    if re.match(re.escape(name)+r'负责[^，,。]{2,}',sentence) and not BLOCK.search(sentence):
     deadline=literal_time(sentence)
     out.append(dict(task=sentence,owner=name,deadline=deadline,focus_ref=r['id'],refs=[r['id']],time_refs=[r['id']] if deadline not in UNKNOWN else [],task_quote=sentence,status='未说明',status_evidence='',extraction='literal_named_work_sentence'))
     break
  blocked=BLOCK.search(body)
  if blocked:
   pledge=re.search(r'我(?:也会|会|负责|将|来|先|准备|在收到)',body)
   if blocked[0] in ['不能把','不要把'] and pledge and pledge.start()<blocked.start():body=body[:blocked.start()].rstrip('，,。 ')
   else:continue
  pair=PAIR.search(body)
  if pair and re.search(WORK,pair[1]) and re.search(WORK,pair[2]):
   pairs.append((r,pair[1],pair[2]))
   body=pair[1]
  for name in sorted(roster,key=len,reverse=True):
   if re.match(re.escape(name)+r'[，, ]*(?:你|请|先|这周|本周|下周|负责|整理|准备)',body) and re.search(WORK,body):owner=name;break
  if not owner and r['speaker'] in roster:
   if re.search(r'我(?:也会|会|负责|将|来|先|准备|在收到|(?:这|本|下)?周[一二三四五六日天])',body) and re.search(WORK,body):owner=r['speaker']
   elif r['id']>1 and rows[r['id']-2]['speaker']==r['speaker'] and re.search(r'我[。\s]*$',rows[r['id']-2]['text']) and re.match(r'(?:约|组织|安排)',body):owner=r['speaker'];refs=[r['id']-1,r['id']]
  if not owner:continue
  if re.search(r'记录为(?:暂缓|不纳入|待确认)',body):continue
  if not re.search(r'(?:'+WORK+r').{2,}',body):continue
  time_body=re.split(r'[，,](?:如果|假如|若|除非)',body,maxsplit=1)[0]
  deadline=literal_time(time_body);time_refs=[r['id']] if deadline not in UNKNOWN else []
  # Only an adjacent same-person deadline continuation, not a new work item.
  if r['id']<len(rows):
   following=rows[r['id']]
   if following['speaker']==r['speaker'] and re.match(r'^(?:这|本|下)?周[一二三四五六日天]|^星期|^明天|^收到',following['text']):
    date=literal_time(following['text'])
    if date not in UNKNOWN and (deadline in UNKNOWN or deadline in date) and (re.match(r'^[^，。]{1,20}完成[，。]',following['text']) or related(body,following['text'])):deadline=date;time_refs=[following['id']];refs+=time_refs
  out.append(dict(task=body.strip('。'),owner=owner,deadline=deadline,focus_ref=r['id'],refs=refs,time_refs=time_refs,task_quote=r['text'],status='未说明',status_evidence='',extraction='literal_work_evidence'))
 for row,first,second in pairs:
  focus=row['id']
  if len(roster)!=2 or {r['speaker'] for r in rows}!=roster or focus>=len(rows):continue
  reply=rows[focus]
  if reply['speaker']==row['speaker'] or not re.match(r'^(?:好|可以|同意|没问题|确认)[，,。！\s]',reply['text']):continue
  work=re.sub(r'^.*?(?:工作日(?:之内|以内|内|前)?|下班(?:之前|前))','',second,count=1)
  verbs={v for v in WORK.split('|') if v in work}-{'负责','完成','确认'}
  if not verbs or literal_time(second) in UNKNOWN:continue
  prior=[p for p in out if p['owner']==reply['speaker'] and p['focus_ref']<focus and any(v in p['task'] for v in verbs)]
  if len(prior)!=1:continue
  proof=prior[0]
  if proof['deadline'] not in UNKNOWN:continue
  proof.update(deadline=literal_time(second),time_refs=[focus],refs=sorted(set(proof['refs']+[focus,reply['id']])))
  proof['paired_assignment']=dict(first=first,second=second,ref=focus)
 return out
def owner_supported(item,rows):
 owner=item.get('owner');refs=item.get('refs',[])
 for c in commitments(rows):
  if c['owner']==owner and related(item.get('task',''),c['task']) and c['focus_ref'] in refs:return True
 return False

def normalized_deadline(text):
 text=re.sub(r'^(?:这|本)(?=周)','',text)
 text=re.sub(r'(?<=后)的(?=[下一第两\d])','',text)
 return text.replace('之前','前').replace('之后','后')

def example_deadline(item,rows):
 deadline=item.get('deadline')
 refs=item.get('time_refs',[])
 if deadline in UNKNOWN or not isinstance(deadline,str) or not refs:return False
 cited=[rows[i-1]['text'] for i in refs if type(i) is int and 1<=i<=len(rows)]
 return bool(cited and any(EXAMPLE.search(line) and deadline in line for line in cited)
             and all(deadline not in EXAMPLE.split(line,1)[0] for line in cited))
def withdrawn(item,rows):
 from minutes_changes import change_context_allowed
 focus=item.get('focus_ref',0)
 return any(r['id']>focus and change_context_allowed(r['text']) and re.search(r'取消|停止|不再(?:做|执行)|改由|已(?:经)?完成',r['text']) and related(item['task'],r['text']) for r in rows)
def explicit_supported(item,rows):
 return owner_supported(item,rows) and not withdrawn(item,rows)
def deduplicate(actions):
 out=[]
 for a in actions:
  proof=set(a.get('field_binding',{}).get('source_refs',[]));old=None
  if proof and a.get('owner') not in UNKNOWN:
   for candidate in out:
    other=set(candidate.get('field_binding',{}).get('source_refs',[]))
    common=proof&other
    same_time=set(a.get('time_refs',[]))&set(candidate.get('time_refs',[]))
    same_proof=proof==other or (len(common)>=2 and (len(common)/len(proof|other)>=.7 or (common in (proof,other) and same_time)))
    if candidate.get('owner')==a.get('owner') and candidate.get('deadline')==a.get('deadline') and same_proof and related(a['task'],candidate['task']):old=candidate;break
  if old is None:out.append(a);continue
  old.setdefault('merged_task_candidates',[]).append(copy.deepcopy(a))
  if len(a['task'])>len(old['task']):old['task']=a['task']
  old['refs']=sorted(set(old.get('refs',[])+a.get('refs',[])))[:8]
 return out

def mixed_assignment(item,proofs):
 for p in proofs:
  pair=p.get('paired_assignment')
  if not pair or pair['ref']!=item.get('focus_ref') or item.get('owner')==p['owner']:continue
  task=item.get('task','')
  if related(task,pair['first']) and (p['owner'] in task or related(task,pair['second'])):return True
 return False

def bind_actions(actions,rows):
 proofs=commitments(rows);out=copy.deepcopy([a for a in actions if not mixed_assignment(a,proofs)])
 for a in out:
  if example_deadline(a,rows):
   a['time_check']=dict(candidate_deadline=a['deadline'],candidate_refs=a['time_refs'],reason='该时间只出现在举例中。')
   a.update(deadline='未明确',time_refs=[])
  matches=[p for p in proofs if related(a['task'],p['task']) and (a.get('owner') in UNKNOWN or a['owner']==p['owner']) and not withdrawn(p,rows)]
  anchored=[p for p in matches if p['focus_ref'] in a.get('refs',[])]
  if anchored:
   anchored_owners={p['owner'] for p in anchored}
   matches=[p for p in matches if p['owner'] in anchored_owners]
  owners={p['owner'] for p in matches}
  if len(owners)!=1:continue
  a['owner']=next(iter(owners));dates=[p for p in matches if p['deadline'] not in UNKNOWN]
  for p in matches:
   enumerated=re.search(r'分别(?:记录|统计|核对|检查)([^。；]+)',p['task'])
   if enumerated and re.sub(r'\W','',enumerated[1]) not in re.sub(r'\W','',a['task']):
    a.setdefault('task_scope_binding',dict(original_task=a['task'],source_ref=p['focus_ref'],policy='verbatim_explicit_enumeration'));a['task']=p['task'];break
  values={normalized_deadline(p['deadline']) for p in dates}
  for p in matches:a['refs']=sorted(set(a.get('refs',[])+p['refs']))[:8]
  if len(values)==1:
   a['deadline']=max((p['deadline'] for p in dates),key=len);a['time_refs']=sorted({i for p in dates for i in p['time_refs']});a['refs']=sorted(set(a['refs']+a['time_refs']))[:8]
  a['field_binding']=dict(policy='literal_task_and_named_commitment',source_refs=sorted({p['focus_ref'] for p in matches}),deadline_refs=a.get('time_refs',[]))
 return out
def recall(actions,rows):
 out=copy.deepcopy(actions)
 for p in commitments(rows):
  if any(a.get('owner') in {p['owner'],'未明确','待确认',''} and related(a['task'],p['task']) for a in out):continue
  # A late explicit cancellation cannot be undone by literal recall.
  if any(r['id']>p['focus_ref'] and re.search(r'取消|不再(?:做|执行)|改由',r['text']) and related(p['task'],r['text']) for r in rows):continue
  out.append(p)
 return bind_actions(out,rows)
def clean_titles(sections,rows):
 for kind in ['discussion_items','decisions','pending']:
  for item in sections.get(kind,[]):
   title=item.get('title','');evidence=''.join(rows[i-1]['text'] for i in item.get('refs',[]) if type(i) is int and 1<=i<=len(rows))
   if '或' in title:
    parts=title.split('或')
    if any(not any(g in evidence for g in grams(part)) for part in parts):item['title_original']=title;item['title']='讨论事项' if kind=='discussion_items' else '会议安排'
