import json
from pathlib import Path
import psutil

root=Path(__file__).resolve().parent
marker=root/"work"/"server.json"
if not marker.exists():
    print("No local ASR server is recorded.")
    raise SystemExit(0)
record=json.loads(marker.read_text(encoding="utf-8"))
try:
    process=psutil.Process(record["pid"])
    same_time=abs(process.create_time()-record["created"]) < 0.1
    same_script=any(Path(arg).resolve()==root/"app.py" for arg in process.cmdline() if arg.endswith("app.py"))
    if not same_time or not same_script:
        raise RuntimeError("PID no longer belongs to this ASR server; no process was stopped.")
    process.terminate()
    process.wait(timeout=10)
    print("Local ASR server stopped. Active model workers will also exit.")
except psutil.NoSuchProcess:
    print("Local ASR server is already stopped.")
