import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for key, value in {
    "HF_HOME": ROOT/"cache"/"huggingface",
    "TORCH_HOME": ROOT/"cache"/"torch",
    "NUMBA_CACHE_DIR": ROOT/"cache"/"numba",
    "TEMP": ROOT/"temp", "TMP": ROOT/"temp",
    "HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4",
}.items():
    os.environ[key] = str(value)
from trial_core import MODELS, validate_request, decode_audio, rtf, watch_parent, generation_limited, alignment_segments

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=list(MODELS), required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--parent-pid", type=int)
    parser.add_argument("--text-file", type=Path)
    args = parser.parse_args()
    if args.parent_pid:
        watch_parent(args.parent_pid)
    validate_request(args.model, args.audio, args.seconds)
    args.reference_text = ""
    if args.model == "aligner":
        if args.text_file is None:
            raise ValueError("ForcedAligner 需要与音频对应的文字文件。")
        args.reference_text=args.text_file.read_text(encoding="utf-8-sig").strip()
        if not args.reference_text:
            raise ValueError("请填写音频对应文字。")
    import msvcrt
    with open(ROOT/"work"/"inference.lock", "a+b") as lock:
        lock.seek(0, 2)
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("已有一个模型正在运行，请等待完成。")
        try:
            execute(args)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

def execute(args):
    from minutes_runtime import release_for_speech
    release_for_speech(force=True)
    started = time.perf_counter()
    print("正在解码音频（仅处理指定的前几秒）...", flush=True)
    samples = decode_audio(args.audio, args.seconds)
    duration = len(samples)/16000
    import torch
    import psutil
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    available = psutil.virtual_memory().available/2**30
    if available < 3:
        raise RuntimeError(f"当前可用内存仅 {available:.2f} GiB，请先关闭不用的软件后重试。")
    model_path = str(MODELS[args.model])
    if not (Path(model_path)/"config.json").is_file():
        raise RuntimeError("模型尚未下载完整。")
    print(f"正在加载 {args.model} 到 CPU（FP32），可用内存 {available:.2f} GiB...", flush=True)
    load_started = time.perf_counter()
    segments = []
    generated_tokens = 0
    token_limit = 256 if args.model == "qwen" else 512
    if args.model == "aligner":
        from qwen_asr import Qwen3ForcedAligner
        model = Qwen3ForcedAligner.from_pretrained(
            model_path, dtype=torch.float32, device_map="cpu",
            attn_implementation="sdpa", low_cpu_mem_usage=True)
        load_seconds = time.perf_counter()-load_started
        print("开始字词时间对齐...",flush=True)
        inference_started=time.perf_counter()
        result=model.align(audio=(samples,16000),text=args.reference_text,language="Chinese")
        inference_seconds=time.perf_counter()-inference_started
        text=args.reference_text
        segments=alignment_segments(result[0])
        token_limit=0
    elif args.model == "qwen":
        from qwen_asr import Qwen3ASRModel
        model = Qwen3ASRModel.from_pretrained(
            model_path, dtype=torch.float32, device_map="cpu",
            attn_implementation="sdpa", low_cpu_mem_usage=True,
            max_inference_batch_size=1, max_new_tokens=256)
        model.model.generation_config.do_sample = False
        original_generate = model.model.generate
        generation_counts = []
        def tracked_generate(*generate_args, **generate_kwargs):
            output = original_generate(*generate_args, **generate_kwargs)
            sequences = output.sequences if hasattr(output, "sequences") else output
            generation_counts.append(int(sequences.shape[-1]-generate_kwargs["input_ids"].shape[-1]))
            return output
        model.model.generate = tracked_generate
        load_seconds = time.perf_counter()-load_started
        print("开始识别...", flush=True)
        inference_started = time.perf_counter()
        with torch.inference_mode():
            result = model.transcribe(audio=(samples,16000), language="Chinese")
        inference_seconds = time.perf_counter()-inference_started
        text = result[0].text
        generated_tokens = max(generation_counts, default=0)
    else:
        import soundfile as sf
        from transformers import AutoModelForCausalLM, AutoProcessor
        from moss_transcribe_diarize import parse_transcript
        from moss_transcribe_diarize.inference_utils import build_transcription_messages, generate_transcription
        model = AutoModelForCausalLM.from_pretrained(
            model_path, trust_remote_code=True, dtype=torch.float32,
            attn_implementation="sdpa", low_cpu_mem_usage=True).to("cpu").eval()
        processor = AutoProcessor.from_pretrained(model_path, trust_remote_code=True)
        load_seconds = time.perf_counter()-load_started
        clip = ROOT/"temp"/(args.output.stem+".wav")
        try:
            sf.write(str(clip), samples, 16000, subtype="PCM_16")
            messages = build_transcription_messages(str(clip))
            print("开始识别（含说话人和时间戳）...", flush=True)
            inference_started = time.perf_counter()
            result = generate_transcription(model, processor, messages,
                max_new_tokens=512, do_sample=False,
                device=torch.device("cpu"), dtype=torch.float32)
            inference_seconds = time.perf_counter()-inference_started
            text = result["text"]
            generated_tokens = result["generated_tokens"]
            segments = [{"start":s.start,"end":s.end,"speaker":s.speaker,"text":s.text}
                        for s in parse_transcript(text)]
        finally:
            clip.unlink(missing_ok=True)
    memory = psutil.Process().memory_info()
    data = {
        "model":args.model, "input":str(Path(args.audio).resolve()),
        "processed_seconds":duration, "requested_seconds":args.seconds,
        "load_seconds":load_seconds, "inference_seconds":inference_seconds,
        "inference_rtf":rtf(inference_seconds,duration),
        "total_seconds":time.perf_counter()-started,
        "peak_process_memory_gib":getattr(memory,"peak_wset",memory.rss)/2**30,
        "device":"cpu", "dtype":"float32", "threads":4,
        "text":text, "segments":segments,
        "max_new_tokens":token_limit, "generated_tokens":generated_tokens,
        "possibly_truncated":generation_limited(generated_tokens,token_limit) if args.model!="aligner" else False,
        "timing_scope":"alignment call" if args.model=="aligner" else "transcription call including feature extraction, generation and parsing",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(data,ensure_ascii=False,indent=2),flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
