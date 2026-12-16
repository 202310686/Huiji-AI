"""Restore the three WebView2 libraries from the pinned Microsoft SDK."""
import hashlib
import io
import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

here = Path(__file__).resolve().parent
source = json.loads((here / "sdk-source.json").read_text(encoding="utf-8"))
if not source["url"].startswith("https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/"):
    raise SystemExit("Unexpected SDK source")
with urlopen(source["url"], timeout=45) as response:
    data = response.read()
if hashlib.sha256(data).hexdigest() != source["sha256"]:
    raise SystemExit("WebView2 SDK SHA-256 mismatch")
with ZipFile(io.BytesIO(data)) as sdk:
    for member in ("lib/net462/Microsoft.Web.WebView2.Core.dll",
                   "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
                   "runtimes/win-x64/native/WebView2Loader.dll"):
        target = here.parent / Path(member).name
        if target.exists():
            if target.read_bytes() != sdk.read(member):
                raise SystemExit("Existing file differs: " + target.name)
        else:
            target.write_bytes(sdk.read(member))
        print(target.name)
