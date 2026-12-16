"""Explicit user-confirmed spelling dictionary, separate from immutable ASR output."""
import copy,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def normalize_rows(rows,roster,rules):
 if not isinstance(rules,list) or len(rules)>100:raise ValueError('词汇校正规则数量无效。')
 out=copy.deepcopy(rows)
 for rule in rules:
  if not isinstance(rule,dict) or set(rule)!={'before','after','kind'} or rule['kind'] not in ['name','phrase'] or any(not isinstance(rule.get(k),str) or not 1<=len(rule[k])<=40 or any(ord(c)<32 for c in rule[k]) for k in ['before','after']):raise ValueError('词汇校正规则格式无效。')
  if rule['kind']=='name' and rule['after'] not in roster:continue
  for row in out:
   if rule['before'] not in row['text']:continue
   row.setdefault('raw_recognized_text',row['text']);row['text']=row['text'].replace(rule['before'],rule['after']);row.setdefault('text_corrections',[]).append(dict(rule,method='user_confirmed_spelling_rule'))
 return out
def apply(rows,selected):
 path=ROOT/'asr-corrections.json'
 if not path.exists():return rows,[]
 try:
  data=json.loads(path.read_text(encoding='utf-8'));assert data.get('version')==1
  from voiceprint_core import list_profiles
  roster=[p['name'] for p in list_profiles() if p['id'] in selected]
  return normalize_rows(rows,roster,data['rules']),[]
 except (OSError,ValueError,TypeError,KeyError,AssertionError):return rows,['词汇校正配置无效，保留原始识别文字。']
