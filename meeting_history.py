"""Versioned meeting drafts; original recognition files remain read-only."""
import hashlib,json,re,sqlite3
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parent/'results/meetings'
TZ=timezone(timedelta(hours=8))

def digest(text):return hashlib.sha256(text.encode('utf-8')).hexdigest()
def now():return datetime.now(TZ).isoformat(timespec='seconds')

class History:
    def __init__(self,root=ROOT):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True);self.errors=[]
    def folder(self,identifier):
        if not isinstance(identifier,str) or not re.fullmatch('[0-9a-f]{32}',identifier):raise ValueError('请选择并打开有效的会议记录。')
        folder=(self.root/identifier).resolve()
        if folder.parent!=self.root or not (folder/'named.json').is_file() or (folder/'named.json').resolve().parent!=folder:raise ValueError('会议原始记录不存在或路径不合法。')
        return folder
    @contextmanager
    def connection(self):
        c=sqlite3.connect(self.root/'history.sqlite3',timeout=10);c.row_factory=sqlite3.Row
        try:
            with c:
                c.execute('CREATE TABLE IF NOT EXISTS meetings (id TEXT PRIMARY KEY,title TEXT,transcript TEXT,minutes TEXT,minutes_hash TEXT,revision INTEGER,updated TEXT)')
                c.execute('CREATE TABLE IF NOT EXISTS revisions (id TEXT,revision INTEGER,payload TEXT,PRIMARY KEY(id,revision))')
                yield c
        finally:c.close()
    def decorate(self,row):
        record=dict(row);folder=self.folder(record['id'])
        original=json.loads((folder/'named.json').read_text(encoding='utf-8'))
        if (folder/'audio.wav').exists() and (folder/'audio.wav').resolve().parent!=folder:raise ValueError('录音路径不合法。')
        record.update(audio=str(folder/'audio.wav') if (folder/'audio.wav').is_file() else None,
            minutes_stale=bool(record['minutes']) and record['minutes_hash']!=digest(record['transcript']),
            warnings=original.get('warnings',[]),original_segments=original.get('segments',[]),
            possibly_truncated=bool(original.get('possibly_truncated')),review_required=True)
        return record
    def snapshot(self,c,identifier):
        record=dict(c.execute('SELECT * FROM meetings WHERE id=?',(identifier,)).fetchone())
        c.execute('INSERT INTO revisions VALUES (?,?,?)',(identifier,record['revision'],json.dumps(record,ensure_ascii=False)))
        return record
    def open(self,identifier):
        folder=self.folder(identifier);original=json.loads((folder/'named.json').read_text(encoding='utf-8'))
        created=datetime.fromtimestamp((folder/'named.json').stat().st_mtime,TZ).strftime('%Y-%m-%d %H:%M')
        with self.connection() as c:
            added=c.execute('INSERT OR IGNORE INTO meetings VALUES (?,?,?,?,?,?,?)',(identifier,'会议 '+created,original.get('minutes_source',original.get('transcript','')),'','',1,now())).rowcount
            if added:self.snapshot(c,identifier)
            record=c.execute('SELECT * FROM meetings WHERE id=?',(identifier,)).fetchone()
        return self.decorate(record)
    def list(self,query=''):
        rows=[];self.errors=[]
        for folder in self.root.iterdir():
            if not folder.is_dir() or not re.fullmatch('[0-9a-f]{32}',folder.name) or not (folder/'named.json').is_file():continue
            try:record=self.open(folder.name)
            except (OSError,ValueError) as exc:self.errors.append((folder.name,str(exc)));continue
            if str(query or '').strip().casefold() in (record['title']+' '+record['transcript']).casefold():rows.append(record)
        return sorted(rows,key=lambda r:(r['updated'],r['id']),reverse=True)
    def update(self,identifier,expected,changes):
        self.open(identifier)
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE')
            record=dict(c.execute('SELECT * FROM meetings WHERE id=?',(identifier,)).fetchone())
            if record['revision']!=expected:raise ValueError('记录已在其他页面更新，请重新打开后再保存；当前编辑未被覆盖。')
            if 'source' in changes and changes.pop('source')!=record['transcript']:raise ValueError('转写尚未保存或已变更，请先保存转写，再生成或保存纪要。')
            record.update(changes);record['revision']+=1;record['updated']=now()
            c.execute('UPDATE meetings SET title=?,transcript=?,minutes=?,minutes_hash=?,revision=?,updated=? WHERE id=?',tuple(record[k] for k in ['title','transcript','minutes','minutes_hash','revision','updated','id']))
            record=self.snapshot(c,identifier)
            decorated=self.decorate(record)
        return decorated
    def save_transcript(self,identifier,title,text,revision):
        title=str(title or '').strip();text=str(text or '').strip()
        if not 1<=len(title)<=120 or any(ord(ch)<32 for ch in title):raise ValueError('会议名称须为1~120字，不能含换行或控制字符。')
        if not 1<=len(text)<=50000:raise ValueError('请填写转写文字，上限5万字。')
        return self.update(identifier,revision,dict(title=title,transcript=text))
    def save_minutes(self,identifier,minutes,source,revision):
        if not isinstance(minutes,str) or len(minutes)>50000:raise ValueError('纪要文字上限5万字。')
        from recording_metadata import enrich
        record=self.open(identifier)
        minutes=enrich(minutes,record,job=self.folder(identifier))
        return self.update(identifier,revision,dict(minutes=minutes,minutes_hash=digest(source),source=source))
    def exports(self,record):
        folder=self.folder(record['id']);stem=folder/f'edited-r{record["revision"]}'
        if any(stem.with_suffix(suffix).resolve().parent!=folder for suffix in ['.json','.txt']):raise ValueError('导出路径不合法。')
        payload={k:record[k] for k in ['id','title','transcript','minutes','revision','updated','minutes_stale','warnings','possibly_truncated','review_required']}
        from recording_metadata import audio_info
        payload['recording_info']=audio_info(record,job=folder)
        stem.with_suffix('.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
        text=record['title']+'\n\n转写修订稿\n'+record['transcript']+'\n\n纪要草稿'+('（已过期，需重新生成）' if record['minutes_stale'] else '')+'\n'+record['minutes']+'\n\n说明：自动识别和生成内容需核对，原始结果已保留。'
        stem.with_suffix('.txt').write_text(text,encoding='utf-8-sig')
        return [str(stem.with_suffix('.txt')),str(stem.with_suffix('.json'))]

def speakers(text):
    return list(dict.fromkeys(m.group(1).strip() for m in re.finditer(r'^([^:：\n]{1,80})[:：]',text or '',re.M)))

def rename_speaker(text,old,new):
    new=str(new or '').strip()
    if not old or old not in speakers(text):raise ValueError('请选择草稿中已有的说话人。')
    if not 1<=len(new)<=40 or any(ch in new for ch in '\n\r:：'):raise ValueError('新姓名须为1~40字，不能包含换行或冒号。')
    count=0;lines=[]
    for line in text.splitlines():
        match=re.match(r'^([^:：\n]{1,80})([:：])(.*)$',line)
        if match and match.group(1).strip()==old:line=new+'：'+match.group(3);count+=1
        lines.append(line)
    return '\n'.join(lines),count
