"""Bounded original-source minutes; never treat part summaries as final facts."""
from pathlib import Path
from uuid import uuid4
import re
import time
from long_meeting import write_json
ROOT=Path(__file__).resolve().parent/'results'
PIPELINE_VERSION='minutes-context-windows-v1-20261109'

def split_source(source):
    if not isinstance(source,str) or not source.strip() or len(source)>50000:raise ValueError('会议原文需为1~50000字，不会自动截断。')
    parts=[];start=0
    while start<len(source):
        end=min(start+900,len(source))
        if end<len(source):
            cuts=list(re.finditer(r'[\n。！？!?]',source[start:end]))
            if not cuts:raise ValueError('存在超过900字且无句末标点的单句，请先补充分句或人工拆分；不会截断否定词或任务。')
            end=start+cuts[-1].end()
        parts.append(source[start:end]);start=end
    return parts

def context_requests(source,parts):
    requests=[];offset=0
    for part in parts:
        line_start=source.rfind('\n',0,offset)+1
        prefix=''
        if offset>line_start:
            match=re.match(r'^([^：:\n]{1,80})[：:]',source[line_start:])
            if match:prefix=match.group(1)+'：'
        requests.append(prefix+part);offset+=len(part)
    return requests

def generate_long_minutes(source,model,generate,root=ROOT,*,resume_failed=False):
    from minutes_models import pipeline_policy,SUPPORTED
    if model in SUPPORTED and pipeline_policy(model)['staged_tasks']:
        from minutes_windows import generate as staged_generate
        yield from staged_generate(source,model,generate,root,resume_failed=resume_failed)
        return
    parts=split_source(source);requests=context_requests(source,parts);done=[];metrics=[]
    started=time.monotonic();failure={}
    from minutes_checkpoint import LongCheckpoint
    checkpoint=LongCheckpoint(root,source,model)
    restored=checkpoint.restore(requests) if resume_failed else []
    try:
        checkpoint.write('running')
        for index,part in enumerate(parts):
            final=None
            if index<len(restored):
                final=restored[index]
                yield f'继续上次未完成的纪要，已恢复{index+1}/{len(parts)}部分。','',dict(part_count=len(parts),completed=index+1,resumed_parts=len(restored)),[]
            else:
                for status,text,detail,files in generate(requests[index],model):
                    final=(status,text,detail,files)
                    yield (status if detail.get('paused') or detail.get('pausing') or detail.get('resuming') else f'正在整理整场会议，已完成约{index*100//len(parts)}%；最终统一生成一份纪要。'),'',dict(part_count=len(parts),completed=len(done),resumed_parts=len(restored),processing_status=status),[]
            if final is None:
                failure=dict(part=index+1,message='未返回生成结果。',possibly_truncated=False)
                raise ValueError(f'第{index+1}部分未返回生成结果。')
            if not final[3]:
                from minutes_failures import reason
                failure=dict(final[2].get('failure') or {},part=index+1)
                failure.setdefault('message',reason(final[0]));failure.setdefault('possibly_truncated',False)
                raise ValueError(f'第{index+1}部分未完成：'+failure['message'])
            if final[2].get('possibly_truncated'):
                failure=dict(part=index+1,message='输出被截断，未发布不完整纪要。',possibly_truncated=True)
                raise ValueError(f'第{index+1}部分输出被截断，未发布不完整纪要。')
            if not isinstance(final[1],str) or not final[1].strip():
                failure=dict(part=index+1,message='未返回可用正文。',possibly_truncated=False)
                raise ValueError(f'第{index+1}部分未返回可用正文。')
            done.append(f'第{index+1}部分（原文字符{sum(map(len,parts[:index]))+1}–{sum(map(len,parts[:index+1]))}）\n'+final[1]);metrics.append(final[2])
            if index>=len(restored):checkpoint.add(index,requests[index],final)
            checkpoint.write('running')
        import copy
        sections=[copy.deepcopy(m.get('minutes_sections')) for m in metrics];merged=None
        if sections and all(isinstance(p,dict) for p in sections):
            from minutes_presentation import combine_sections,render_clean_minutes
            from minutes_changes import reconcile_sections
            from minutes_core import source_units
            # Per-part source IDs are local. Rebase them before resolving the
            # full meeting, so duplicate quotes never identify another turn.
            def rebase(value,offset):
                if isinstance(value,dict):
                    for key,child in value.items():
                        if key in ['source_ids','summary_source_ids','ids'] and isinstance(child,list) and all(type(i) is int for i in child):value[key]=[i+offset for i in child]
                        else:rebase(child,offset)
                elif isinstance(value,list):
                    for child in value:rebase(child,offset)
            offset=0
            for p,request in zip(sections,requests):
                rebase(p,offset)
                offset+=len(source_units(request))
            merged=reconcile_sections(combine_sections(sections),source)
            from minutes_pending import screen_pending
            merged=screen_pending(merged)
            # Repeated extraction must not inflate the whole-meeting counts.
            for key,fields in [('actions',['task','owner','deadline']),('decisions',['text']),('pending',['text'])]:
                unique={}
                for item in merged.get(key,[]):
                    identity=tuple(item.get(field,'').strip() for field in fields)
                    if identity not in unique:unique[identity]=item
                    else:
                        retained=unique[identity]
                        for field in ['source_ids','evidence']:
                            retained[field]=list(dict.fromkeys(retained.get(field,[])+item.get(field,[])))
                merged[key]=list(unique.values())
            if any(m.get('method','').startswith('source_id_facts') for m in metrics):
                from minutes_task_fields import bind_task_fields
                merged=bind_task_fields(merged,source)
            from minutes_digest import summarize_verified
            merged=summarize_verified(merged,source)
            # Prefer a single whole-meeting digest over stitched part abstracts.
            if merged.get('summary','').startswith(('分段','原文讨论摘录')):
                from minutes_discussion import discussion_digest
                summary,ids=discussion_digest(source)
                if summary:
                    merged['summary']=summary.replace('本段未提取到','本次未提取到')
                    merged['summary_source_ids']=ids
            minutes=render_clean_minutes(merged,source,
                notice='自动生成草稿，请核对结论、责任人及时间。')
        else:
            raise ValueError('缺少可统一整理的结构化结果，未把多个片段拼成完整纪要；请重试。')
        if len(minutes)>50000:raise ValueError('分段纪要超过5万字，未保存为完整纪要；各部分原始生成文件仍在results中。')
        root=Path(root);root.mkdir(parents=True,exist_ok=True);stem=root/('long-minutes-'+uuid4().hex)
        data=dict(source_text=source,minutes=minutes,parts=[dict(source=part,model_input=request,metrics=m) for part,request,m in zip(parts,requests,metrics)],part_count=len(parts),review_required=True,cross_part_review_required=True,possibly_truncated=False,model=model,minutes_wall_seconds=time.monotonic()-started,presentation='whole_meeting')
        if merged is not None:data['minutes_sections']=merged
        write_json(stem.with_suffix('.json'),data);stem.with_suffix('.txt').write_text(minutes,encoding='utf-8-sig')
        checkpoint.write('complete')
        details={k:v for k,v in data.items() if k not in ['source_text','minutes','parts']}
        details['evidence_details']=[dict(part=index+1,source=part,details=m) for index,(part,m) in enumerate(zip(parts,metrics))]
        yield '整场会议已统一整理为一份纪要。',minutes,details,[str(stem.with_suffix('.txt')),str(stem.with_suffix('.json'))]
    except Exception as exc:
        try:checkpoint.write('failed',failure or dict(message=str(exc),possibly_truncated=False))
        except OSError:pass
        yield f'纪要未完成：{exc}','',dict(part_count=len(parts),completed=len(done),review_required=True,failure=failure or dict(message=str(exc),possibly_truncated=False)),[]
