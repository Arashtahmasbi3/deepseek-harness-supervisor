"""Model-Based Testing: formal FSM of the DSH web app + supervisor.

Two layered models:
  - GUI: the browser session lifecycle (auth → list → new session → compose →
    send → reply).
  - SUPERVISOR: the agent's work loop (goal → plan → step → done/blocked).

The model is pure data (no side effects), so test generators and invariant
checkers can run anywhere (including CI) without a browser or Ollama.
"""

from __future__ import annotations

from collections import deque

GUI_INITIAL = "AUTH_REQUIRED"

GUI_STATES = {
    "AUTH_REQUIRED": "بدون توکن/کوکی؛ درخواست خام 401 می‌گیرد",
    "AUTHENTICATED": "توکن مبادله شد؛ کوکی dsh-auth فعال است",
    "SESSIONS_LISTED": "UI لود شد و فهرست سشن‌ها دیده می‌شود",
    "NEW_SESSION_READY": "یک سشن تازه ساخته شد؛ composer خالی است",
    "COMPOSING": "متن در composer تایپ شده است",
    "MESSAGE_SENT": "پیام ارسال و در لاگ سشن روی دیسک ثبت شده است",
    "REPLY_RECEIVED": "پاسخ دستیار دریافت شد",
}

GUI_TRANSITIONS = [
    {"id": "auth_fail", "src": "AUTH_REQUIRED", "dst": "AUTH_REQUIRED",
     "action": "GET / (بدون توکن)", "assert": "HTTP 401"},
    {"id": "auth_ok", "src": "AUTH_REQUIRED", "dst": "AUTHENTICATED",
     "action": "GET /?token=…", "assert": "HTTP 303 + Set-Cookie dsh-auth-*"},
    {"id": "render", "src": "AUTHENTICATED", "dst": "SESSIONS_LISTED",
     "action": "لود UI", "assert": "فهرست سشن‌ها حاضر است"},
    {"id": "new_session", "src": "SESSIONS_LISTED", "dst": "NEW_SESSION_READY",
     "action": "کلیک New Session", "assert": "composer خالی نمایان است"},
    {"id": "type", "src": "NEW_SESSION_READY", "dst": "COMPOSING",
     "action": "تایپ متن", "assert": "composer متن دارد"},
    {"id": "send", "src": "COMPOSING", "dst": "MESSAGE_SENT",
     "action": "کلیک ارسال", "assert": "پیام در لاگ سشن ثبت شد"},
    {"id": "reply", "src": "MESSAGE_SENT", "dst": "REPLY_RECEIVED",
     "action": "انتظار برای پاسخ", "assert": "متن دستیار ظاهر شد"},
]

SUP_INITIAL = "NO_PLAN"

SUP_STATES = {
    "NO_PLAN": "هنوز پلنی ساخته نشده",
    "PLAN_READY": "plan.json با مراحل و چک تولید شد",
    "IN_PROGRESS": "حداقل یک مرحله در حال اجرا/باز",
    "DONE": "همهٔ مراحل قبول شدند",
    "BLOCKED": "مرحله‌ای متوقف شد و نیاز به انسان دارد",
}

SUP_TRANSITIONS = [
    {"id": "plan", "src": "NO_PLAN", "dst": "PLAN_READY",
     "action": "python -m supervisor plan", "assert": "plan.json + پوشش ۸ جنبه"},
    {"id": "start", "src": "PLAN_READY", "dst": "IN_PROGRESS",
     "action": "run/loop", "assert": "phase=running"},
    {"id": "step_pass", "src": "IN_PROGRESS", "dst": "IN_PROGRESS",
     "action": "tick", "assert": "چک سبز → commit → مرحلهٔ بعد"},
    {"id": "finish", "src": "IN_PROGRESS", "dst": "DONE",
     "action": "tick", "assert": "phase=done، همه passed"},
    {"id": "block", "src": "IN_PROGRESS", "dst": "BLOCKED",
     "action": "tick", "assert": "step blocked بعد از سقف تلاش"},
    {"id": "retry", "src": "BLOCKED", "dst": "IN_PROGRESS",
     "action": "python -m supervisor retry", "assert": "attempts=0، status=pending"},
]

GUI_INVARIANTS = [
    "هیچ پیامی بدون رسیدن به NEW_SESSION_READY ارسال نمی‌شود",
    "از AUTHENTICATED به بعد، کوکی dsh-auth حضور دارد",
    "هر MESSAGE_SENT باید در لاگ سشن روی دیسک موجود باشد (ماندگاری)",
]

SUP_INVARIANTS = [
    "مرحلهٔ بدون چک ماشینی هرگز pass نمی‌شود",
    "commit ناموفق یعنی مرحله قبول نیست",
    "داور در حالت advisor نمی‌تواند مرحلهٔ چک-سبز را رد کند",
]


def _neighbors(transitions):
    graph: dict[str, list[dict]] = {}
    for t in transitions:
        graph.setdefault(t["src"], []).append(t)
    return graph


def reachable(initial: str, transitions) -> set[str]:
    graph = _neighbors(transitions)
    seen = {initial}
    queue = deque([initial])
    while queue:
        node = queue.popleft()
        for t in graph.get(node, []):
            if t["dst"] not in seen:
                seen.add(t["dst"])
                queue.append(t["dst"])
    return seen


def shortest_path(graph, start: str, goal: str) -> list[dict]:
    prev: dict[str, tuple[str, dict] | None] = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        if node == goal:
            break
        for t in graph.get(node, []):
            if t["dst"] not in prev:
                prev[t["dst"]] = (node, t)
                queue.append(t["dst"])
    if goal not in prev:
        return []
    path: list[dict] = []
    cur = goal
    while cur != start:
        parent, t = prev[cur]
        path.append(t)
        cur = parent
    return list(reversed(path))


def transition_coverage_paths(initial: str, states, transitions) -> list[list[dict]]:
    """Greedy set of paths (each starts at `initial`) that together cover every
    transition at least once."""
    graph = _neighbors(transitions)
    uncovered = list(transitions)
    paths: list[list[dict]] = []
    current = initial
    while uncovered:
        target = uncovered[0]
        head = shortest_path(graph, current, target["src"])
        path = head + [target]
        paths.append(path)
        for t in path:
            if t in uncovered:
                uncovered.remove(t)
        current = target["dst"]
    return paths


def random_walk(initial: str, transitions, steps: int, seed: int = 0) -> list[dict]:
    import random as _random

    rng = _random.Random(seed)
    graph = _neighbors(transitions)
    path: list[dict] = []
    current = initial
    for _ in range(steps):
        options = graph.get(current, [])
        if not options:
            break
        t = rng.choice(options)
        path.append(t)
        current = t["dst"]
    return path
