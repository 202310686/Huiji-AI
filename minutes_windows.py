"""Bounded overlapping original-source windows, with explicit global ID maps."""
import copy,json,time
from pathlib import Path
from uuid import uuid4
from minutes_source_catalog import catalogue,clauses

def source_windows(source,limit=900):
    rows=catalogue(source)
    if not rows:raise ValueError('会议原文为空。')
    if len(source)>50000:raise ValueError('会议原文不能超过50000字，不会截断。')
    def render(group):return '\n'.join((r['speaker']+'：' if r['speaker'] else '')+r['text'] for r in group)
    windows=[];first=0
    while first<len(rows):
        last=first
        # Leave space for at least two neighbouring context rows on each side.
        while last<len(rows) and len(render(rows[first:last+1]))<=max(80,limit-200):last+=1
        if last==first:
            if len(render(rows[first:first+1]))>limit:raise ValueError('单句超出安全窗口，请补充分句；原文未截断。')
            last=first+1
        a=max(0,first-2);b=min(len(rows),last+2)
        while len(render(rows[a:b]))>limit and (a<first or b>last):
            if b>last:b-=1
            elif a<first:a+=1
        group=rows[a:b];text=render(group)
        windows.append(dict(text=text,id_map={i+1:r['id'] for i,r in enumerate(group)},primary_ids=[r['id'] for r in rows[first:last]]))
        first=last
    return windows

def rebase(value,mapping):
    if isinstance(value,dict):
        for key,child in value.items():
            if key in ['source_ids','summary_source_ids','refs','time_refs'] and isinstance(child,list) and all(type(i) is int for i in child):value[key]=[mapping[i] for i in child if i in mapping]
            else:rebase(child,mapping)
    elif isinstance(value,list):
        for child in value:rebase(child,mapping)

def generate(source,model,callback,root,*,resume_failed=False):
    from minutes_checkpoint import LongCheckpoint
    from minutes_staged import repair_scope,consume_repair,assemble
    from minutes_tasks import extract_verified
    from minutes_presentation import combine_sections
    from minutes_changes import reconcile_sections
    from long_meeting import write_json
    from minutes_models import pipeline_policy
    windows=source_windows(source,pipeline_policy(model)['window_characters']);requests=[w['text'] for w in windows]
    checkpoint=LongCheckpoint(root,source,model);restored=checkpoint.restore(requests) if resume_failed else []
    metrics=[];source_maps=[];started=time.monotonic();all_hints=[];global_clauses=clauses(source)
    lookup={(c['source_id'],c['text']):c['id'] for c in global_clauses}
    try:
        checkpoint.write('running')
        budget=dict(remaining=1)
        for index,window in enumerate(windows):
            final=restored[index] if index<len(restored) else None
            if final is None:
                iterator=iter(callback(window['text'],model))
                try:
                    while True:
                        with repair_scope(budget):
                            try:status,text,detail,files=next(iterator)
                            except StopIteration:break
                        final=(status,text,detail,files)
                        yield f'正在按原文整理会议，已完成{index}/{len(windows)}个窗口。\n'+status,'',dict(part_count=len(windows),completed=index,processing_status=status),[]
                finally:
                    # Each Gradio iterator advancement may use a new Context.
                    with repair_scope(budget):
                        close=getattr(iterator,'close',None)
                        if close:close()
            if final is None or not final[3] or final[2].get('possibly_truncated'):raise ValueError('第'+str(index+1)+'个窗口未完整生成；已完成窗口保留。')
            detail=copy.deepcopy(final[2])
            with repair_scope(budget):consume_repair(detail)
            if not isinstance(detail.get('minutes_sections'),dict):raise ValueError('缺少结构化纪要，未发布拼接结果。')
            hints=[]
            try:hints=detail.get('task_extraction',{}).get('accepted_hints',json.loads(detail.get('task_extraction',{}).get('raw','{}')).get('tasks',[]))
            except (ValueError,TypeError):pass
            local=clauses(window['text'])
            localmap={c['id']:lookup.get((window['id_map'].get(c['source_id']),c['text'])) for c in local}
            for hint in hints:
                if not isinstance(hint,dict) or set(hint)!={'id','owner_ref','time_ref'} or any(type(hint[k]) is not int for k in hint):continue
                mapped={k:localmap.get(v) if v else 0 for k,v in hint.items()}
                if mapped.get('id') and mapped.get('owner_ref') is not None and mapped.get('time_ref') is not None:all_hints.append(mapped)
            rebase(detail['minutes_sections'],window['id_map'])
            if detail.get('source_map') is not None:
                source_map=copy.deepcopy(detail['source_map']);rebase(source_map,window['id_map']);source_map['primary_ids']=window['primary_ids'];source_maps.append(source_map)
            metrics.append(detail)
            if index>=len(restored):checkpoint.add(index,window['text'],final)
            checkpoint.write('running')
        sections=combine_sections([m['minutes_sections'] for m in metrics])
        # Re-derive task relations against full original turns: window overlap
        # never becomes proof that a remote speaker accepted an assignment.
        actions,checks=extract_verified(source,all_hints)
        from minutes_tasks import apply_changes
        sections['actions']=apply_changes(source,actions)
        sections=reconcile_sections(sections,source)
        from minutes_names import verify_names
        sections=verify_names(sections,source)
        result=assemble(dict(model=model,source_text=source,minutes_sections=sections,review_required=True,possibly_truncated=False))
        result.update(parts=[dict(source=w['text'],primary_ids=w['primary_ids'],metrics=m) for w,m in zip(windows,metrics)],part_count=len(windows),minutes_wall_seconds=time.monotonic()-started,presentation='whole_meeting',task_extraction=dict(repair_calls=sum(m.get('task_extraction',{}).get('repair_calls',0) for m in metrics),checks=checks),cross_part_review_required=True)
        # Compose once for the entire meeting, with the same selected device.
        # ASR and completed extraction windows are not repeated here.
        if source_maps:
            if len(source_maps)!=len(windows):raise ValueError('部分窗口缺少新版分段摘要，不能混用旧流程。')
            result['source_maps']=source_maps
        compose_input=Path(root)/('compose-input-'+uuid4().hex+'.json');write_json(compose_input,result)
        from minutes_ui import generate_minutes
        final_compose=None
        for event in generate_minutes(source,model,force_refresh=True,compose_file=compose_input):
            final_compose=event
            yield '正在合并整场议题并撰写精简纪要。\n'+event[0],'',dict(part_count=len(windows),completed=len(windows),composing=True),[]
        if final_compose is None or not final_compose[3]:raise ValueError('整场精简总结未完成，原纪要与已完成窗口保留。')
        outputs=[Path(p) for p in final_compose[3] if str(p).endswith('.json')]
        if len(outputs)!=1:raise ValueError('精简纪要输出来源无效。')
        result=json.loads(outputs[0].read_text(encoding='utf-8'));result['minutes_wall_seconds']=time.monotonic()-started
        stem=Path(root)/('long-minutes-'+uuid4().hex);write_json(stem.with_suffix('.json'),result);stem.with_suffix('.txt').write_text(result['minutes'],encoding='utf-8-sig')
        checkpoint.write('complete')
        detail={k:v for k,v in result.items() if k not in ['source_text','minutes','parts']}
        detail['evidence_details']=result['parts']
        yield '整场会议已按原文依据整理为一份纪要。',result['minutes'],detail,[str(stem.with_suffix('.txt')),str(stem.with_suffix('.json'))]
    except Exception as exc:
        checkpoint.write('failed',dict(message=str(exc)))
        yield '纪要未完成：'+str(exc),'',dict(part_count=len(windows),completed=len(metrics),failure=dict(message=str(exc))),[]
