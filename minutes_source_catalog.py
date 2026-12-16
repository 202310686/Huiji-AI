"""Immutable source spans. Original text is never rewritten or overwritten."""
import re,hashlib,math
STAMP=re.compile(r'^\s*\[?(?P<time>\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)\]?\s*')

def catalogue(source,turns=None):
    if not isinstance(source,str):raise ValueError('原文必须是文字。')
    rows=[];offset=0;source_hash=hashlib.sha256(source.encode('utf-8')).hexdigest()
    for turn,line in enumerate(source.splitlines(keepends=True)):
        body=line.rstrip('\r\n');prefix=STAMP.match(body);start=None
        local=prefix.end() if prefix else 0
        if prefix:
            values=[float(v) for v in prefix['time'].split(':')]
            start=sum(v*60**i for i,v in enumerate(reversed(values)))
        match=re.match(r'\s*([^：:\n]{1,24})[：:]\s*',body[local:])
        speaker=match[1].strip() if match else ''
        if match:local+=match.end()
        for sentence in re.finditer(r'[^。！？!?]+[。！？!?]?',body[local:]):
            raw=sentence[0];left=len(raw)-len(raw.lstrip());text=raw.strip()
            if not text:continue
            a=offset+local+sentence.start()+left
            row=dict(id=len(rows)+1,turn=turn,speaker=speaker,text=text,char_start=a,char_end=a+len(text),start=start,end=None,audio_segment_id=None,source_sha256=source_hash)
            # Timings are accepted only for an exact uniquely matching segment.
            matches=[(i,r) for i,r in enumerate(turns or []) if isinstance(r,dict) and text in r.get('text','') and (not speaker or speaker in {r.get('speaker'),r.get('name')})]
            if len(matches)==1:
                index,original=matches[0]
                for key in ['start','end']:
                    value=original.get(key)
                    if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0:row[key]=value
                row['audio_segment_id']=original.get('id',index)
            rows.append(row)
        offset+=len(line)
    return rows

def clauses(source):
    out=[]
    for row in catalogue(source):
        for part in re.finditer(r'[^，,；;。！？!?]+',row['text']):
            raw=part[0];text=raw.strip()
            if not text:continue
            start=row['char_start']+part.start()+len(raw)-len(raw.lstrip())
            out.append(dict(row,id=len(out)+1,source_id=row['id'],text=text,char_start=start,char_end=start+len(text),sentence=row['text']))
    return out
