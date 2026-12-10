"""Launch the DSH web UI and open the tokenized URL for the user.

Copying the token out of the console by hand is error-prone (and a bare
http://127.0.0.1:3080 answers "authentication required"). This wrapper starts
`dsh --profile web`, reads the printed URL, copies it to the clipboard, and
opens the default browser on it. The child's output keeps streaming here.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

URL_RE = re.compile(r"(http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9_\-]+)")


def resolve_dsh() -> str:
    env_exe = os.environ.get("DSH_EXE") or ""
    if env_exe and Path(env_exe).is_file():
        return env_exe
    found = shutil.which("dsh")
    if found:
        return found
    raise SystemExit("dsh not found: set DSH_EXE or add dsh to PATH")


def copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run("clip", input=text, text=True, shell=True, timeout=10)
        return True
    except Exception:  # noqa: BLE001
        return False


def launch(port: int = 3080, open_browser: bool = True, timeout: float = 120.0,
           on_start=None, on_exit=None) -> int:
    dsh = resolve_dsh()
    home = os.environ.get("DSH_HOME") or str(Path.home() / ".dsh")
    print(f"[web] home: {home}")
    print("[web] starting dsh --profile web ...")
    env = dict(os.environ)
    env["DSH_HOME"] = home
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        [dsh, "--profile", "web", "--port", str(port), "--no-open"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        bufsize=1,
    )
    if on_start is not None:
        try:
            on_start(proc)
        except Exception:  # noqa: BLE001 - registry failure must not stop the UI
            pass
    url = ""
    deadline = time.time() + timeout
    assert proc.stdout is not None
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            continue
        sys.stdout.write(line)
        sys.stdout.flush()
        match = URL_RE.search(line)
        if match and not url:
            url = match.group(1)
            Path(Path(__file__).resolve().parents[1] / "web-url.txt").write_text(url, encoding="utf-8")
            print("")
            print("[web] URL with token (also copied to clipboard):")
            print("[web] " + url)
            print("[web] keep this window open; closing it stops the UI")
            print("")
            copy_to_clipboard(url)
            if open_browser:
                time.sleep(0.4)
                webbrowser.open(url)
            break
    if not url:
        print("[web] no URL printed; see output above")
    # keep streaming until the user closes it
    remaining = proc.stdout
    try:
        for line in remaining:
            sys.stdout.write(line)
            sys.stdout.flush()
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()
        if on_exit is not None:
            try:
                on_exit()
            except Exception:  # noqa: BLE001
                pass
    return 0
