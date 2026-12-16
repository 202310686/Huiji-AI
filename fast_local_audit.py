"""Verify ambiguous reserve-versus-mandatory wording with the local original ASR."""
import copy
import json
import math
import os
import re
import subprocess
import time
from pathlib import Path
from uuid import uuid4

ROOT=Path(os.environ.get('ASR_APP_ROOT',Path(__file__).resolve().parent))
SCOPE=re.compile(
    r'(?P<subject>(?:备用|备选|候选)(?:材料|录音|方案|名单|选项|内容))[\s，,、]*'
    r'(?:也|仍然|仍|同样)?(?P<negative>不)?(?P<verb>算|属于|计入|纳入)'
    r'(?P<scope>(?:本轮|本次|本阶段|本期|这一轮|这轮|这次|当期)'
    r'(?:的)?(?:(?:必须完成|必须交付|必交|正式)的?)?(?:交付(?:内容|项|物)?|任务|范围|统计|验收))'
)
BOUNDARY=re.compile(r'[。！？；!?;\n]')
CONTEXT=re.compile(r'比如|例如|举例|假设|假如|如果|是否|能否|会不会')


def candidates(text):
    for match in SCOPE.finditer(text):
        prior=list(BOUNDARY.finditer(text,0,match.start()))
        start=prior[-1].end() if prior else 0
        following=BOUNDARY.search(text,match.end())
        end=following.end() if following else len(text)
        if not match.group('negative') and not CONTEXT.search(text[start:end]) and not text[start:end].endswith(('？','?')):
            yield match,start,end


def key(match):
    return tuple(match.group(k) for k in ('subject','verb','scope'))

def _letters(value):
    return ''.join(char.casefold() for char in value if char.isalnum())


def _review_window(row, begin, finish):
    alignment = row.get('asr_alignment') or {}
    if not isinstance(alignment.get('text'), str):
        return None
    text = row['text']
    normalized = _letters(text)
    if _letters(alignment['text']) != normalized:
        raw = row.get('raw_recognized_text')
        if not isinstance(raw, str) or _letters(alignment['text']) != _letters(raw):
            return None
        original = raw
        normalized_clause = _letters(text[begin:finish])
        spans = [(left, right) for _, left, right in candidates(original)
                 if _letters(original[left:right]) == normalized_clause]
        if len(spans) != 1:
            return None
        text = original
        normalized = _letters(text)
        begin, finish = spans[0]
    tokens, timestamps = alignment.get('tokens', []), alignment.get('timestamps', [])
    start, end = row['start'], row['end']
    if not tokens or len(tokens) != len(timestamps):
        return None
    if any(not isinstance(t, (int, float)) or not math.isfinite(t)
           or not 0 <= t <= end - start + .12 for t in timestamps):
        return None
    if any(left > right for left, right in zip(timestamps, timestamps[1:])):
        return None
    spoken = []
    times = []
    for token, timestamp in zip(tokens, timestamps):
        if not isinstance(token, str):
            return None
        if token.startswith('<|') and token.endswith('|>'):
            continue
        letters = _letters(token)
        spoken.append(letters)
        times.extend([timestamp] * len(letters))
    if ''.join(spoken) != normalized:
        return None

    first, last = len(_letters(text[:begin])), len(_letters(text[:finish]))
    if not 0 <= first < last <= len(times):
        return None
    lower = max(start, start + times[first] - .45)
    next_token = times[last] if last < len(times) else times[last - 1] + .30
    upper = min(end, start + next_token + .35)
    if 3 <= upper - lower <= 12:
        return round(lower * 16000), round(upper * 16000)
    return None


def one_scope_window(rows, frames):
    """Use a short crop only for one uniquely anchored assertion."""
    targets = [(row, match, begin, finish)
               for row in rows for match, begin, finish in candidates(row['text'])]
    if len(targets) != 1:
        return None
    row, match, begin, finish = targets[0]
    expected = key(match)
    if sum(key(other) == expected for item in rows for other in SCOPE.finditer(item['text'])) != 1:
        return None
    if not 0 <= row['start'] < row['end'] <= frames / 16000:
        return None
    window = _review_window(row, begin, finish)
    if window is None:
        return None
    return *window, list(expected)


def valid_proof_segments(segments, seconds):
    return isinstance(segments, list) and bool(segments) and all(
        isinstance(row, dict) and isinstance(row.get('text'), str)
        and all(isinstance(row.get(field), (int, float)) and math.isfinite(row[field])
                for field in ('start', 'end'))
        and 0 <= row['start'] < row['end'] <= seconds + .002
        for row in segments
    )


def short_reversal(proof, expected):
    segments = proof.get('segments')
    seconds = proof.get('processed_seconds', 0)
    if proof.get('possibly_truncated') or not valid_proof_segments(segments, seconds):
        return False
    signals = {bool(match.group('negative')) for row in segments
               for match in SCOPE.finditer(row['text']) if list(key(match)) == expected}
    return signals == {True}


def audit_rows(rows,reference):
    """Change only the supported polarity, or mask the doubtful clause for minutes."""
    checked=copy.deepcopy(rows)
    occurrences = {}
    for row in checked:
        for match in SCOPE.finditer(row['text']):
            scope = key(match)
            occurrences[scope] = occurrences.get(scope, 0) + 1
    for row in checked:
        original=row['text'];findings=[];edits=[];hidden=[]
        for match,start,end in candidates(original):
            proof=[]
            for other in reference:
                if not all(isinstance(row.get(field), (float, int)) and math.isfinite(row[field]) for field in ('start', 'end')):
                    continue
                if occurrences[key(match)] != 1 or min(row['end'],other['end'])<=max(row['start'],other['start']):continue
                for alternate in SCOPE.finditer(other['text']):
                    if key(alternate)==key(match):
                        proof.append(dict(start=other['start'],end=other['end'],text=other['text'],
                                          negative=bool(alternate.group('negative'))))
            signals={item['negative'] for item in proof}
            status='confirmed' if signals=={False} else 'corrected' if signals=={True} else 'needs_review'
            findings.append(dict(status=status,phrase=match[0],evidence=proof))
            if status=='corrected':edits.append((match.start('verb'),match.start('verb'),'不'))
            if status=='needs_review':hidden.append((start,end,'[交付范围待回听：关键用词未确认]。'))
        if not findings:continue
        def replace(changes):
            text=original
            for start,end,value in sorted(changes,reverse=True):text=text[:start]+value+text[end:]
            return text
        row['critical_word_review']=findings
        if edits:
            row.setdefault('raw_recognized_text',original)
            row['text']=replace(edits)
            row.setdefault('text_corrections',[]).append(dict(method='independent_local_moss_scope',
                before=original,after=row['text'],checks=findings))
        if hidden:
            visible_edits=[edit for edit in edits if not any(a<=edit[0]<b for a,b,_ in hidden)]
            row['minutes_safe_text']=replace(list(set(hidden))+visible_edits)
    return checked


def run(job,chunk,result):
    from long_meeting import file_hash, write_json
    from trial_core import stop_process_tree
    if not any(next(candidates(r['text']),None) for r in result['segments']):
        return result
    audio=(job/chunk['audio']).resolve();directory=audio.parent
    output=directory/f'critical-words-{uuid4().hex[:8]}.json'
    logfile=output.with_suffix('.log')
    before=file_hash(audio);started=time.monotonic()
    if before!=chunk['sha256']:raise ValueError('关键用词复核时发现录音分段已改变。')
    frames = chunk['end'] - chunk['start']
    window = one_scope_window(result['segments'], frames)
    worker=Path(__file__).with_name('run_scope_review.py') if window else ROOT/'run_meeting_moss.py'
    command=[str(ROOT/'env-moss/Scripts/python.exe'),'-u',str(worker),'--audio',str(audio),
             '--output',str(output),'--parent-pid',str(os.getpid())]
    if window:
        lower,upper,expected=window
        command.extend(['--sha256',before,'--start-frame',str(lower),'--end-frame',str(upper),
                        '--scope-key',json.dumps(expected,ensure_ascii=False)])
    env=dict(os.environ,HUIJI_COMPUTE_MODE='cpu',PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    process=None;rows=[];failure=None;review={}
    try:
        with logfile.open('w',encoding='utf-8') as log:
            process=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            while process.poll() is None:
                if (job/'stop.request').exists():raise InterruptedError('已暂停关键用词复核。')
                elapsed=time.monotonic()-started
                if elapsed>=360:raise RuntimeError('本机独立转写超过复核时间预算。')
                yield f'正在用本机第二个转写模型复核交付范围，已等待{int(elapsed)}秒。'
                time.sleep(2)
        if process.returncode:raise RuntimeError('本机第二个转写模型未完成；详见分段日志。')
        proof=json.loads(output.read_text(encoding='utf-8'))
        seconds = frames / 16000
        expected_audio=audio;offset=0.
        if window:
            review=proof['scope_review']
            crop=output.with_suffix('.clip.wav').resolve()
            if (review.get('source_sha256')!=before or review.get('clip')!=str(crop)
                    or review.get('start_frame')!=lower or review.get('end_frame')!=upper
                    or review.get('clip_sha256')!=file_hash(crop)):
                raise ValueError('局部复听证据与裁剪快照不符。')
            if review.get('method')=='cropped':
                expected_audio=crop;offset=lower/16000
                seconds=(upper-lower)/16000
                if not short_reversal(proof,expected):raise ValueError('局部复听未确认唯一的否定词证据。')
            elif review.get('method')!='whole_fallback':raise ValueError('复听方式未知。')
            expected_hash = review['clip_sha256'] if offset else before
            if proof.get('audio_sha256') != expected_hash:
                raise ValueError('关键用词复核输出的音频哈希不符。')
        if (proof.get('device')!='cpu' or proof.get('model')!='moss' or proof.get('possibly_truncated')
                or Path(proof.get('input','')).resolve()!=expected_audio or abs(proof.get('processed_seconds',0)-seconds)>.002):
            raise ValueError('关键用词复核来源与本次分段不符。')
        rows=proof['segments']
        if not valid_proof_segments(rows, seconds):
            raise ValueError('关键用词复核输出的时间戳或内容无效。')
        if offset:rows=[dict(row,start=row['start']+offset,end=row['end']+offset) for row in rows]
    except InterruptedError:
        raise
    except (OSError,RuntimeError,ValueError,TypeError,KeyError) as exc:
        rows=[];failure=str(exc)
    finally:
        if process is not None and process.poll() is None:stop_process_tree(process)
    if file_hash(audio)!=before:raise ValueError('关键用词复核期间录音分段已改变。')
    checked=audit_rows(result['segments'],rows)
    findings=[f for row in checked for f in row.get('critical_word_review',[])]
    elapsed=time.monotonic()-started
    audit=dict(audio_sha256=before,seconds=elapsed,findings=findings,resource=str(output) if rows else None,
               resource_sha256=file_hash(output) if rows else None,failure=failure,log=str(logfile))
    if review:
        audit['scope_review']={k:v for k,v in review.items() if k!='short_response'}
    write_json(directory/'critical-review.json',audit)
    warnings=list(result.get('warnings',[]))
    if any(f['status']=='corrected' for f in findings):warnings.append('交付范围的否定词经本机第二个转写模型复核并修正，保留原识别和复核证据。')
    if any(f['status']=='needs_review' for f in findings):warnings.append('交付范围的关键用词待回听，纪要不会把这句话当成确定安排。')
    return dict(result,segments=checked,warnings=warnings,quality_audit_seconds=elapsed)
