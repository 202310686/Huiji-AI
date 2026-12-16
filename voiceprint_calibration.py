"""Explicit human-confirmed supplementation; never learn from guessed matches."""
import hashlib,json,re,sqlite3,time
from uuid import uuid4
from voiceprint_core import connect,unit,DB,MODEL_SHA

def recover_supplement(identifier,confirmed_name,source_sha,db=DB):
    """Recover audit evidence after a commit followed by a lost report write."""
    with connect(db) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='profile_calibrations'").fetchone():return None
        row=c.execute('SELECT * FROM profile_calibrations WHERE profile_id=? AND source_sha=?',(identifier,source_sha)).fetchone()
        if row is None:return None
        current=c.execute('SELECT * FROM profiles WHERE id=?',(identifier,)).fetchone()
        if row['restored'] or current is None or current['name']!=confirmed_name or current['model']!=MODEL_SHA or current['embedding']!=row['updated_embedding']:
            raise ValueError('已有补充版本已撤回或声纹另有变更，请人工核对。')
        return row['id']

def supplement(identifier,confirmed_name,vector,source_sha,expected_sha,db=DB):
    if not isinstance(source_sha,str) or not re.fullmatch('[a-f0-9]{64}',source_sha):raise ValueError('补充录音来源校验值无效。')
    vector=unit(vector)
    with connect(db) as c:
        c.execute('CREATE TABLE IF NOT EXISTS profile_calibrations (id TEXT PRIMARY KEY,profile_id TEXT,previous_embedding TEXT,updated_embedding TEXT,source_sha TEXT,created TEXT,restored INTEGER DEFAULT 0,UNIQUE(profile_id,source_sha))')
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM profiles WHERE id=?',(identifier,)).fetchone()
        if row is None or row['name']!=confirmed_name or row['model']!=MODEL_SHA:raise ValueError('本人确认的姓名与当前档案不匹配。')
        old=row['embedding']
        if hashlib.sha256(old.encode()).hexdigest()!=expected_sha:raise ValueError('声纹已经变更，取消旧版本补充。')
        new=json.dumps(unit(unit(json.loads(old))+vector).tolist())
        revision=uuid4().hex
        try:c.execute('INSERT INTO profile_calibrations VALUES (?,?,?,?,?,?,0)',(revision,identifier,old,new,source_sha,time.strftime('%Y-%m-%d %H:%M:%S')))
        except sqlite3.IntegrityError:raise ValueError('此录音已补充过，不能反复加入。') from None
        c.execute('UPDATE profiles SET embedding=? WHERE id=?',(new,identifier))
        return revision

def restore(revision,db=DB):
    with connect(db) as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM profile_calibrations WHERE id=?',(revision,)).fetchone()
        if row is None or row['restored']:raise ValueError('此声纹版本不可恢复。')
        current=c.execute('SELECT embedding FROM profiles WHERE id=?',(row['profile_id'],)).fetchone()
        if current is None or current['embedding']!=row['updated_embedding']:raise ValueError('声纹已有其他修改，请勿覆盖。')
        c.execute('UPDATE profiles SET embedding=? WHERE id=?',(row['previous_embedding'],row['profile_id']))
        c.execute('UPDATE profile_calibrations SET restored=1 WHERE id=?',(revision,))
