"""Small CPU trial helpers. No model imports at module import time."""
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = {"qwen": ROOT / "models" / "qwen-0.6b",
          "moss": ROOT / "models" / "moss-0.9b",
          "aligner": ROOT / "models" / "aligner-0.6b"}

def alignment_segments(items):
    return [{"text":item.text,"start":float(item.start_time),
             "end":float(item.end_time),"speaker":""} for item in items]

def select_audio(audio, recording, source):
    if source == "recording":
        return recording
    if source == "file":
        return audio
    raise ValueError("请选择麦克风录音或文件作为音频来源。")

def validate_request(model, audio, seconds):
    if model not in MODELS:
        raise ValueError("请选择 Qwen、MOSS 或 ForcedAligner。")
    if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or not 1 <= seconds <= 30:
        raise ValueError("本机试用时长须为 1～30 秒。")
    if not audio or not Path(audio).is_file():
        raise ValueError("请先选择有效的音频文件。")

def decode_audio(path, seconds):
    """Decode at most seconds to mono float32/16 kHz, using bundled PyAV."""
    import av
    import numpy as np
    limit = int(seconds * 16000)
    chunks, count = [], 0
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError("文件中没有音轨。")
        for frame in container.decode(audio=0):
            for output in resampler.resample(frame):
                part = output.to_ndarray().reshape(-1)[:limit-count]
                chunks.append(part)
                count += len(part)
                if count >= limit:
                    break
            if count >= limit:
                break
        if count < limit:
            for output in resampler.resample(None):
                part = output.to_ndarray().reshape(-1)[:limit-count]
                chunks.append(part)
                count += len(part)
    if not count:
        raise ValueError("音频为空或无法解码。")
    return np.concatenate(chunks).astype(np.float32) / 32768.0

def rtf(elapsed, audio_seconds):
    if audio_seconds <= 0:
        raise ValueError("音频时长必须大于零。")
    return elapsed / audio_seconds

def generation_limited(generated_tokens, limit):
    """Conservative: a cap hit may have cut off the transcript."""
    return generated_tokens >= limit

def stop_process_tree(process):
    """Stop the venv launcher and actual Python worker, including on timeout."""
    import psutil
    try:
        parent = psutil.Process(process.pid)
    except psutil.NoSuchProcess:
        return
    targets = list(reversed(parent.children(recursive=True))) + [parent]
    for target in targets:
        try:
            target.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(targets, timeout=5)
    for target in alive:
        try:
            target.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(alive, timeout=5)

def watch_parent(parent_pid):
    """Exit this worker if its UI process exits, even if the UI crashes."""
    import ctypes
    import os
    import threading
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE,wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000,False,parent_pid)
    if not handle:
        raise RuntimeError("操作窗口已退出，取消识别。")
    def monitor():
        result = kernel.WaitForSingleObject(handle,0xFFFFFFFF)
        kernel.CloseHandle(handle)
        if result == 0:
            os._exit(3)
    threading.Thread(target=monitor,daemon=True).start()
