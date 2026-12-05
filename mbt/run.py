"""اجرای MBT: مسیرهای تولیدشده از مدل را روی سیستم واقعی اجرا و گزارش می‌دهد.

Usage:
  python -m mbt.run --base-url http://127.0.0.1:PORT --token TOKEN
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mbt import model  # noqa: E402
from mbt.driver import CdpDriver, HttpDriver, SupervisorDriver, verify_message_persisted  # noqa: E402

GUI_TEXT = "MBT test message"


def run_gui(base_url: str, token: str) -> list[dict]:
    http = HttpDriver(base_url, token)
    url = f"{base_url.rstrip('/')}/?token={token}"
    cdp = CdpDriver(url, GUI_TEXT)

    rows = []
    for tid, fn in (("auth_fail", http.auth_fail), ("auth_ok", http.auth_ok), ("render", http.render)):
        ok, detail = fn()
        rows.append({"id": tid, "ok": ok, "detail": detail})

    # Coherent CDP sequence (one browser session).
    for tid, ok, detail in cdp.sequence():
        rows.append({"id": tid, "ok": ok, "detail": detail})

    ok, detail = verify_message_persisted(GUI_TEXT)
    rows.append({"id": "send.persist", "ok": ok, "detail": detail})
    return rows


def run_supervisor() -> list[dict]:
    sup = SupervisorDriver()
    rows = []
    for tid in ("plan", "start", "step_pass", "finish"):
        ok, detail = getattr(sup, tid)()
        rows.append({"id": tid, "ok": bool(ok), "detail": str(detail)})
    ok, detail = sup.block()
    rows.append({"id": "block", "ok": bool(ok), "detail": str(detail)})
    ok, detail = sup.retry()
    rows.append({"id": "retry", "ok": bool(ok), "detail": str(detail)})
    return rows


def report(title: str, rows: list[dict]) -> tuple[int, int]:
    passed = sum(1 for r in rows if r["ok"])
    total = len(rows)
    print(f"\n=== {title} — {passed}/{total} ===")
    for r in rows:
        mark = "✓" if r["ok"] else "✗"
        print(f"  {mark} {r['id']:<16} {r['detail'][:90]}")
    return passed, total


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:3091")
    parser.add_argument("--token", default="")
    args = parser.parse_args()

    if args.token:
        gui_rows = run_gui(args.base_url, args.token)
    else:
        print("[mbt] no token: skipping GUI (HTTP/CDP) transitions")
        gui_rows = []
    sup_rows = run_supervisor()

    g = report("GUI (وب‌اپ)", gui_rows) if gui_rows else (0, 0)
    s = report("SUPERVISOR (ناظر)", sup_rows)
    print(f"\nTOTAL {g[0] + s[0]}/{g[1] + s[1]} transitions passed")

    # coverage vs model
    covered = {r["id"] for r in gui_rows + sup_rows if r["ok"]}
    gui_total = {t["id"] for t in model.GUI_TRANSITIONS}
    sup_total = {t["id"] for t in model.SUP_TRANSITIONS}
    print(f"GUI coverage: {len(covered & gui_total)}/{len(gui_total)}  "
          f"({sorted(gui_total - covered) or 'none'} missing)")
    print(f"SUP coverage: {len(covered & sup_total)}/{len(sup_total)}  "
          f"({sorted(sup_total - covered) or 'none'} missing)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
