"""Model-Based Testing برای وب‌اپ DeepSeek Harness + ناظر.

این اسپک، مدل رسمی حالت-گذر (FSM) سیستم تحت تست را تعریف می‌کند. از روی همین
مدل، مسیرهای تست تولید و روی سیستم واقعی اجرا می‌شوند.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mbt import model  # noqa: E402


def describe(title: str, states: dict, transitions: list, initial: str):
    print(f"\n=== {title} ===")
    print(f"initial: {initial}")
    print(f"states: {len(states)} | transitions: {len(transitions)}")
    print("states:")
    for sid, desc in states.items():
        mark = " ← initial" if sid == initial else ""
        print(f"  {sid:<20} {desc}{mark}")
    print("transitions:")
    for t in transitions:
        print(f"  {t['src']:<20} --{t['id']}--> {t['dst']:<20} | {t['assert']}")


def main() -> int:
    describe("GUI (وب‌اپ)", model.GUI_STATES, model.GUI_TRANSITIONS, model.GUI_INITIAL)
    describe("SUPERVISOR (ناظر)", model.SUP_STATES, model.SUP_TRANSITIONS, model.SUP_INITIAL)

    for name, states, trans, init in (
        ("GUI", model.GUI_STATES, model.GUI_TRANSITIONS, model.GUI_INITIAL),
        ("SUPERVISOR", model.SUP_STATES, model.SUP_TRANSITIONS, model.SUP_INITIAL),
    ):
        paths = model.transition_coverage_paths(init, states, trans)
        print(f"\n--- {name}: transition-coverage paths ({len(paths)} path(s)) ---")
        for i, path in enumerate(paths, 1):
            seq = " → ".join(t["id"] for t in path)
            print(f"  path {i}: {seq}")

    print("\n--- GUI random walk (seed 1, 12 steps) ---")
    walk = model.random_walk(model.GUI_INITIAL, model.GUI_TRANSITIONS, 12, seed=1)
    print("  " + " → ".join(t["id"] for t in walk))

    print("\n--- invariants ---")
    for inv in model.GUI_INVARIANTS + model.SUP_INVARIANTS:
        print(f"  • {inv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
