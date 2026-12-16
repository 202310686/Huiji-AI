"""Independent short-turn verification using explicitly enrolled reference audio.

Meeting predictions and human meeting corrections are never training inputs.
Long-turn matching, the original voiceprint database and selected roster remain
under the original pipeline. Missing/stale references keep short turns unnamed.
"""
from speaker_policy import DEFAULT_THRESHOLD
import copy,hashlib,json,math,os,threading
from pathlib import Path
from uuid import uuid4
import numpy as np
ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
MODEL_DIR=ROOT/'models/short-speaker-v11'
REGISTRY=ROOT/'voiceprints/short-references-v11.json'
MODEL_KIND='cam'
MODEL_SHA='3388cf5fd3493c9ac9c69851d8e7a8badcfb4f3dc631020c4961371646d5ada8'
WEIGHT='campplus_cn_common.bin'
MIN_SCORE=DEFAULT_THRESHOLD
MIN_MARGIN=.15
_LOCK=threading.RLock();_MODEL=None;_STAMP=None

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def unit(vector):
 v=np.asarray(vector,dtype=np.float32)
 if v.shape!=(192,) or not np.isfinite(v).all() or np.linalg.norm(v)<1e-8:raise ValueError('短句参考声纹无效。')
 return v/np.linalg.norm(v)
def primary_stamp(profile):return hashlib.sha256(profile['embedding'].encode()).hexdigest()

def model():
 global _MODEL,_STAMP
 with _LOCK:
  weight=MODEL_DIR/WEIGHT;st=weight.stat();stamp=(st.st_size,st.st_mtime_ns,st.st_ctime_ns)
  if _MODEL is not None and stamp==_STAMP:return _MODEL
  _MODEL=None;_STAMP=None
  manifest=json.loads((MODEL_DIR/'source-hashes.json').read_text(encoding='utf-8'))
  if sha(weight)!=MODEL_SHA:raise ValueError('短句声纹模型校验失败。')
  for name,expected in manifest.items():
   p=(MODEL_DIR/name).resolve()
   if not p.is_relative_to(MODEL_DIR.resolve()) or sha(p)!=expected:raise ValueError('短句模型源码校验失败。')
  import sys,torch
  sys.path.insert(0,str(MODEL_DIR))
  if MODEL_KIND=='eres':
   from speakerlab.models.eres2net.ERes2NetV2 import ERes2NetV2
   net=ERes2NetV2(feat_dim=80,embedding_size=192,baseWidth=26,scale=2,expansion=2)
  else:
   from speakerlab.models.campplus.DTDNN import CAMPPlus
   net=CAMPPlus(feat_dim=80,embedding_size=192)
  torch.set_num_threads(2);net.load_state_dict(torch.load(weight,map_location='cpu',weights_only=True));net.eval()
  if weight.stat().st_mtime_ns!=stamp[1]:raise ValueError('短句模型加载期间发生变化。')
  _MODEL=net;_STAMP=stamp;return net

def embedding(samples,*,minimum_seconds=1.4):
 import torch
 import torchaudio.compliance.kaldi as kaldi
 a=np.asarray(samples,dtype=np.float32)
 if a.ndim!=1 or not np.isfinite(a).all() or not minimum_seconds<=len(a)/16000<=30:raise ValueError('短句声纹输入时长或采样无效。')
 features=kaldi.fbank(torch.from_numpy(a.copy()).unsqueeze(0),num_mel_bins=80,sample_frequency=16000,dither=0)
 features-=features.mean(0,keepdim=True)
 with _LOCK,torch.inference_mode():v=model()(features.unsqueeze(0)).squeeze(0).numpy()
 return unit(v)

def quality(samples):
 a=np.asarray(samples,dtype=np.float32)
 if a.ndim!=1 or not np.isfinite(a).all() or not 1.4<=len(a)/16000<=3.2:raise ValueError('短句时长不足或无效，保留未确认。')
 frames=a[:len(a)//320*320].reshape(-1,320);rms=np.sqrt(np.mean(frames**2,axis=1))
 if np.sqrt(np.mean(a**2))<.003 or np.count_nonzero(rms>max(.003,float(np.percentile(rms,95))*.08))*.02<1.:raise ValueError('短句有效声音不足，保留未确认。')
 if np.mean(np.abs(a)>=.999)>.03:raise ValueError('短句录音失真，保留未确认。')
 return a

def load_references(selected,db=None):
 from voiceprint_core import connect,DB,MODEL_SHA as PRIMARY_MODEL
 database=DB if db is None else db
 d=json.loads(REGISTRY.read_text(encoding='utf-8'))
 if d.get('version')!=1 or d.get('model_sha256')!=MODEL_SHA:raise ValueError('短句参考模型不匹配。')
 with connect(database) as c:profiles={r['id']:dict(r) for r in c.execute('SELECT * FROM profiles')}
 result=[]
 for pid in selected:
  p=profiles.get(pid);ref=d.get('profiles',{}).get(pid)
  if not p or not ref or p['model']!=PRIMARY_MODEL or ref.get('primary_sha256')!=primary_stamp(p) or ref.get('name')!=p['name']:raise ValueError('部分候选人员缺少有效短句参考，请补充本人录音。')
  result.append(dict(id=pid,name=p['name'],embedding=unit(ref['embedding'])))
 if len(result)<2:raise ValueError('短句需要至少两名有效候选人员进行区分。')
 return result

def decide(vector,profiles,threshold=DEFAULT_THRESHOLD,margin=.10):
 if not profiles:raise ValueError('短句参考人员为空。')
 if not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in [threshold,margin]):raise ValueError('短句参数无效。')
 # Experimental user-selected score floor; a cosine score is not a probability.
 # Higher UI settings still tighten the matching threshold.
 cutoff=max(MIN_SCORE,float(threshold));gap=max(MIN_MARGIN,float(margin))
 v=unit(vector);scores=sorted([dict(id=p['id'],name=p['name'],similarity=float(np.clip(np.dot(v,unit(p['embedding'])),-1,1))) for p in profiles],key=lambda p:p['similarity'],reverse=True)
 accepted=len(scores)>=2 and scores[0]['similarity']>=cutoff and scores[0]['similarity']-scores[1]['similarity']>=gap
 return dict(accepted=accepted,name=scores[0]['name'] if accepted else '',scores=scores,threshold=cutoff,margin=gap,model='3D-Speaker '+MODEL_KIND,model_sha256=MODEL_SHA,method='independent_short_turn_v11',calibrated=False,reason='短句独立声纹核验通过，仍需核对' if accepted else '短句独立声纹证据不足，保留未确认')

def match_tiny_turns(rows,decisions,samples,selected,threshold,margin,db=None,extractor=None,references=None):
 """Try sub-1.5s turns; preserve candidates even when identity is uncertain."""
 rows=copy.deepcopy(rows);decisions=copy.deepcopy(decisions)
 targets=[i for i,r in enumerate(rows) if r['reason']=='片段太短，不填写姓名' and 0<r['end']-r['start']<1.5-1e-6 and r['speaker'] not in ['', '未标注'] and not decisions.get(i,{}).get('accepted')]
 if not targets:return rows,decisions
 try:
  refs=references if references is not None else load_references(selected,db)
 except (OSError,ValueError,KeyError,TypeError) as exc:
  for i in targets:
   rows[i].update(eligible=True,reason='短句声纹参考暂不可用，需确认')
   decisions[i]=dict(accepted=False,name='',scores=[],attempted=False,reason=rows[i]['reason'],detail=str(exc))
  return rows,decisions
 extract=extractor or (lambda a:embedding(a,minimum_seconds=.12))
 for i in targets:
  r=rows[i];seconds=r['end']-r['start']
  try:
   a=np.asarray(samples[max(0,round(r['start']*16000)):min(len(samples),round(r['end']*16000))],dtype=np.float32)
   if len(a)<round(.12*16000):raise ValueError('声音过短，无法提取可用声纹。')
   if not np.isfinite(a).all() or np.sqrt(np.mean(a*a))<.003:raise ValueError('有效声音不足，无法提取声纹。')
   if np.mean(np.abs(a)>=.999)>.03:raise ValueError('声音削波失真，无法可靠比对。')
   views=[]
   for trim in [.0,.02]:
    n=round(trim*16000);clip=a[n:len(a)-n] if n else a
    views.append(decide(extract(clip),refs,threshold,max(.25,margin)))
   same=all(v['accepted'] for v in views) and len({v['scores'][0]['id'] for v in views})==1
   d=copy.deepcopy(min(views,key=lambda v:v['scores'][0]['similarity']))
   d.update(accepted=bool(same and seconds>=.8),views_checked=2,attempted=True,method='independent_tiny_turn_v1',calibrated=False,view_results=views)
   d['candidate_name']=d['scores'][0]['name']
   if d['accepted']:d['reason']='极短片段两次独立声纹核验通过，仍需核对'
   elif d['scores'][0]['similarity']<.5:d.update(name='',reason='短句已比对，候选分数均不足，无法可靠确认姓名')
   else:d.update(name='',reason='极短片段声纹候选：'+d['candidate_name']+'；证据不足，待确认')
  except (OSError,ValueError,RuntimeError,KeyError,TypeError) as exc:
   d=dict(accepted=False,name='',scores=[],attempted=True,reason='短句已尝试声纹比对：'+str(exc))
  r.update(eligible=True,reason=d['reason']);decisions[i]=d
 return rows,decisions

def match_short_turns(rows,decisions,samples,selected,threshold,margin,db=None,extractor=None,references=None):
 rows,decisions=match_tiny_turns(rows,decisions,samples,selected,threshold,margin,db=db,extractor=extractor,references=references)
 extractor=extractor or embedding
 targets=[]
 for i,r in enumerate(rows):
  seconds=r['end']-r['start'];primary=decisions.get(i,{})
  short=not r['eligible'] and r['reason']=='片段太短，不填写姓名' and 1.5-1e-6<=seconds<3.2-1e-6
  quality_only=r['eligible'] and 3.2-1e-6<=seconds<=4.0 and not primary.get('scores') and primary.get('reason') in ['有效声音不足或音量太低，请重新录制清晰讲话。','有效片段太短，请连续讲话。']
  if (short or quality_only) and r['speaker'] not in ['', '未标注'] and not primary.get('accepted'):targets.append(i)
 if not targets or not selected:return rows,decisions
 try:refs=references if references is not None else load_references(selected,db)
 except (OSError,ValueError,KeyError,TypeError):return rows,decisions
 for i in targets:
  r=rows[i]
  try:
   views=[]
   extra=max(0.,(r['end']-r['start']-3.2)/2)
   for trim in [extra+.02,extra+.05]:
    a=samples[max(0,round((r['start']+trim)*16000)):min(len(samples),round((r['end']-trim)*16000))];quality(a);views.append(decide(extractor(a),refs,threshold,margin))
   same=all(v['accepted'] for v in views) and len({v['scores'][0]['id'] for v in views})==1
   d=copy.deepcopy(min(views,key=lambda v:v['scores'][0]['similarity']))
   d.update(accepted=bool(same),views_checked=2,attempted=True,view_results=copy.deepcopy(views))
   if same:r.update(eligible=True,reason='')
   else:
    d.update(name='',reason='短句两次声纹核验未一致通过，保留未确认')
    r.update(eligible=True,reason=d['reason'])
   decisions[i]=d
  except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
   r.update(eligible=True,reason='短句声纹证据不足或模型暂不可用，保留未确认')
   decisions[i]=dict(accepted=False,name='',scores=[],attempted=True,reason=r['reason'],detail=str(exc))
 return rows,decisions

def update_reference(identifier,samples,db=None):
 """Called only after explicit successful enrollment/supplementation."""
 from voiceprint_core import connect,DB
 with connect(DB if db is None else db) as c:
  row=c.execute('SELECT * FROM profiles WHERE id=?',(identifier,)).fetchone()
  if row is None:raise ValueError('短句参考人员已不存在。')
  profile=dict(row)
 v=embedding(samples)
 with _LOCK:
  try:d=json.loads(REGISTRY.read_text(encoding='utf-8'))
  except FileNotFoundError:d=dict(version=1,model_sha256=MODEL_SHA,profiles={})
  if d.get('version')!=1 or d.get('model_sha256')!=MODEL_SHA:raise ValueError('短句参考版本不一致。')
  d['profiles'][identifier]=dict(name=profile['name'],primary_sha256=primary_stamp(profile),embedding=v.tolist(),source_sha256=hashlib.sha256(np.asarray(samples,dtype='<f4').tobytes()).hexdigest(),source='explicit_enrollment')
  REGISTRY.parent.mkdir(parents=True,exist_ok=True);audit=REGISTRY.parent/'short-reference-versions';audit.mkdir(exist_ok=True)
  if REGISTRY.exists():(audit/(uuid4().hex+'.json')).write_bytes(REGISTRY.read_bytes())
  tmp=REGISTRY.with_name(REGISTRY.name+'.'+uuid4().hex+'.tmp');tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,REGISTRY)
 return ''
