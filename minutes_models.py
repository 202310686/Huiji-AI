"""User-selected default model and available local alternatives."""
QUALITY_MODEL='qwen3:8b-q4_K_M'
LEGACY_MODEL='qwen3:4b-instruct-2507-q4_K_M'
SUPPORTED={QUALITY_MODEL,'qwen3:14b',LEGACY_MODEL,'qwen3:1.7b'}
def default_model():
    return QUALITY_MODEL
def choices():return [('8B · 语义纪要（默认，本地 Linux GPU）',QUALITY_MODEL),('14B · 语义纪要（可选，本地 Linux GPU）','qwen3:14b'),('4B · 原有依据纪要',LEGACY_MODEL),('1.7B · 原文摘录','qwen3:1.7b')]


def pipeline_policy(model):
    if model not in SUPPORTED:raise ValueError('模型不在现有配置中。')
    return dict(staged_tasks=model==LEGACY_MODEL,context=8192 if model==LEGACY_MODEL else 16384,window_characters=900,max_repair_calls=1)


def use_long_gpu(mode,model,source):
    return mode=='gpu' and model==QUALITY_MODEL and isinstance(source,str) and len(source.strip())>5000

def generation_budget(mode,model,source):
    return min(2400,max(600,240+len(source)/2600*90)) if use_long_gpu(mode,model,source) else 540
