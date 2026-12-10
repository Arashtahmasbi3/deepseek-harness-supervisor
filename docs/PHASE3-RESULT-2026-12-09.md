# گزارش فاز سه — Scheduler و Orchestration

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ صف پایدار، اولویت، وابستگی، سقف هم‌زمانی، pause/resume/cancel، retry/backoff و بازیابی پس از restart.

---

## ۰. تصمیم معماری

- **`watch` = auditor**؛ کار را انجام نمی‌دهد و فقط بعد از settle داوری می‌کند.
- **`scheduler` = executor/orchestrator**؛ از صف، `Supervisor.run` را زیر
  `ProjectLockManager` اجرا می‌کند.
- `boot` به‌صورت پیش‌فرض scheduler را بالا نمی‌آورد. فعال‌سازی صریح:
  `boot --scheduler` یا `scheduler --watch`. این تصمیم جلوی «شروع خودکار پروژه‌ها
  بدون سیاست» را می‌گیرد.

```text
queue (logs/scheduler.json)
  │ enqueue/priority/depends_on
  ▼
TaskScheduler.tick
  ├─ paused? → no start
  ├─ dependency completed?
  ├─ project lock held? → defer (PID/run_id)
  ├─ capacity available?
  ▼
Supervisor.run (lock=True)  →  state.json / git / judge / reports
  │
  ├─ done                 → completed
  ├─ transient error      → retry_wait + exponential backoff
  └─ blocked/human/error  → failed (or retry until max_attempts)
```

---

## ۱. TaskScheduler

**`supervisor/scheduler.py` (جدید)**

### دادهٔ پایدار (`logs/scheduler.json`)

```json
{
  "version": 1,
  "paused": false,
  "max_concurrency": 1,
  "tasks": {
    "t-…": {
      "project": "p1", "mode": "run", "priority": 5,
      "status": "pending", "depends_on": ["t-…"],
      "attempts": 0, "max_attempts": 2,
      "not_before": 0, "dedupe_key": "p1:run",
      "owner_pid": 0, "run_id": "", "heartbeat_at": 0
    }
  },
  "events": []
}
```

وضعیت‌ها: `pending`, `running`, `retry_wait`, `completed`, `failed`,
`cancelled`, `blocked` (وابستگی ناموفق/گمشده). هر تغییر اتمیک
(`temp + os.replace`) ذخیره می‌شود و رویدادها در
`logs/scheduler-events.jsonl` هم نوشته می‌شوند: enqueued, started, completed,
retry_wait, failed, blocked, cancelled, deferred_locked, paused, resumed,
recovered_*.

### قابلیت‌ها

| قابلیت | پیاده‌سازی |
|---|---|
| صف پروژه/وظیفه | `enqueue(project, priority, depends_on, max_attempts, mode)` |
| اولویت و ترتیب | `(-priority, created_epoch, id)`؛ بالاتر اول |
| سقف هم‌زمانی | `max_concurrency`؛ thread per task با محدودیت |
| اتصال به ProjectLock | قبل از start، `holder` را می‌پرسد و lock زنده را defer می‌کند؛ runner هم `Supervisor(lock=True)` |
| وابستگی | فقط `depends_on` با وضعیت `completed` آزاد می‌شود؛ failed/cancelled → `blocked` |
| Pause/Resume | پرچم پایدار `paused`؛ taskهای در حال اجرا ادامه می‌یابند |
| Cancel | pending/retry → cancelled؛ running → `cancel_requested` + `Supervisor.abort_flag` |
| Restart recovery | `recover_stuck()` در startup/tick |
| Task گیرکرده | owner مرده/ heartbeat کهنه/ بدون lock → retry یا failed بر اساس attempts |
| Retry/backoff | `max_attempts` + `backoff_base_s * 2^(attempts-1)` با سقف |
| Completed idempotence | dedupe key؛ enqueue دوباره → `already_completed` |
| Watch separation | scheduler یک executable/process مستقل است؛ boot opt-in |

### Heartbeat و stuck

- هر task در حال اجرا `heartbeat_at` دارد؛ heartbeat thread هر ۵ ثانیه آن را
  به‌روزرسانی می‌کند.
- در startup/tick، taskهای `running` بررسی می‌شوند:
  - thread زنده در همین process → رها؛
  - lock زندهٔ پروژه → رها (scheduler دیگر)؛
  - owner PID زنده + heartbeat تازه → رها؛
  - در غیر این صورت → `retry_wait` (اگر attempts < max) یا `failed`.
- PID reuse با `ProjectLockManager` (process start time) و lock پروژه بررسی می‌شود.

---

## ۲. CLI

```powershell
# افزودن پروژه به صف
python -m supervisor scheduler --enqueue p1 --priority 5

# وابستگی به یک task
python -m supervisor scheduler --enqueue p2 --depends-on t-abc123 --priority 1

# اجرای صف تا خالی‌شدن ظرفیت فعلی
python -m supervisor scheduler --once --max-concurrency 2

# daemon
python -m supervisor scheduler --watch --interval 5 --max-concurrency 2

# وضعیت / توقف / ادامه / لغو
python -m supervisor scheduler --status
python -m supervisor scheduler --pause
python -m supervisor scheduler --resume
python -m supervisor scheduler --cancel t-abc123

# boot با scheduler (opt-in)
python -m supervisor boot --scheduler --scheduler-max-concurrency 2
```

`--max-attempts`، `--backoff-base`، `--backoff-max`، `--stuck-after`، `--force`
هم قابل تنظیم‌اند.

---

## ۳. تست‌ها

`tests/test_scheduler.py` (۱۵ تست) + یک تست opt-in در `test_phase1`:

- اولویت: p2 (۹) قبل از p1 (۱).
- سقف هم‌زمانی: دو task با `max_concurrency=2` هم‌زمان شروع می‌شوند.
- وابستگی: فرزند بعد از completed شدن پدر اجرا می‌شود.
- وابستگی ناموفق: فرزند `blocked`.
- pause/resume.
- cancel pending و cancel running.
- retry + backoff؛ attempts و completed.
- completed idempotence؛ enqueue دوباره task جدید نمی‌سازد.
- persistence: scheduler دوم همان صف را می‌بیند.
- interrupted/stuck recovery (owner مرده).
- project lock: task تا آزادشدن lock اجرا نمی‌شود.
- رویدادها.
- یکپارچه‌سازی واقعی: یک پروژهٔ script-mode از صف اجرا می‌شود، `phase=done`،
  کامیت/state/busy درست، lock آزاد.
- `boot --scheduler` سرویس scheduler را با max-concurrency درست spawn می‌کند.

### نتیجهٔ کل

```text
$ python -m unittest discover -s tests -q
Ran 127 tests in 17.9s
OK
```

تفکیک جدید: ۱۱۱ تست فازهای قبل + ۱۵ تست scheduler + ۱ تست boot opt-in = **۱۲۷**.

Health (فازهای قبل، بدون تغییر در scheduler):

```text
[OK] dsh_executor      5.31s
[OK] ollama_verdict    1.25s
[OK] panel_live        0.14s
نتیجه: سالم
```

---

## ۴. انطباق با چک‌لیست فاز سه

| بند | وضعیت |
|---|---|
| ایجاد TaskScheduler | ✅ `supervisor/scheduler.py` |
| صف پروژه‌ها و وظایف ready | ✅ JSON پایدار + tick |
| اولویت/ترتیب | ✅ priority + created_at + id |
| سقف اجرای هم‌زمان | ✅ `max_concurrency` |
| اتصال به ProjectLockManager | ✅ deferred lock + Supervisor lock |
| جلوگیری از وابسته پیش از پیش‌نیاز | ✅ `depends_on` |
| Pause/Resume | ✅ |
| Cancel Task | ✅ pending/retry + cooperative running |
| بازیابی صف پس از restart | ✅ load + recover_stuck |
| مدیریت Task گیرکرده | ✅ heartbeat + owner/lock check |
| Retry Policy | ✅ max_attempts |
| Backoff | ✅ exponential + cap |
| جلوگیری از اجرای دوبارهٔ completed | ✅ dedupe/`already_completed` |
| تفکیک Queue از Watch | ✅ executable جدا؛ boot opt-in |
| ثبت رویدادهای زمان‌بندی | ✅ JSON queue + scheduler-events.jsonl |

### معیار پذیرش

- چند پروژهٔ مستقل در صف: ✅ `test_concurrency_cap` / `test_priority_order`.
- اجرا بر اساس وابستگی/اولویت/ظرفیت: ✅.
- بازیابی وضعیت صف پس از restart: ✅ `test_queue_survives_restart`،
  `test_interrupted_task_recovers_after_restart`.

---

## ۵. محدودیت‌ها و سیاست‌ها

1. **یک scheduler daemon در هر زمان** توصیه می‌شود. فایل صف با
   `temp + os.replace` اتمیک است، اما دو daemon هم‌زمان می‌توانند صف را از دست
   بدهند؛ `ProjectLock` جلوی اجرای دوبارهٔ **یک پروژه** را می‌گیرد، نه نوشتن
   هم‌زمان صف. برای production یک daemon یا lock سطح scheduler لازم است.
2. **Cancel در حال اجرا cooperative است:** `abort_flag` بین تلاش‌ها بررسی می‌شود؛
   اگر executor داخل یک turn طولانی باشد، تا پایان آن turn صبر می‌کند.
3. **Pause فقط شروع taskهای جدید را متوقف می‌کند**؛ taskهای running ادامه می‌یابند.
4. **وابستگی‌ها task-id هستند**، نه نام پروژه؛ تغییر/حذف task پیش‌نیاز فرزند را
   `blocked` می‌کند.
5. **Retry خودکار فقط برای خطاهای transient** (error / lock busy / judge unavailable)
   تا `max_attempts`؛ شکست کاری/blocked انسانی به failed می‌رود.
6. **Scheduler پروژه‌های disabled را رد می‌کند.**
7. صف در `logs/scheduler.json` است (gitignored).
8. `--once` تا زمان خالی‌شدن ظرفیت فعلی اجرا می‌کند؛ taskهای `retry_wait` با
   `not_before` آینده در `--watch` دوباره بررسی می‌شوند.

---

## ۶. فایل‌ها

| فایل | تغییر |
|---|---|
| `supervisor/scheduler.py` | جدید: queue/scheduler/recovery/execution |
| `supervisor/__main__.py` | `scheduler` command + boot options |
| `supervisor/boot.py` | `--scheduler` opt-in |
| `tests/test_scheduler.py` | ۱۵ تست |
| `tests/test_phase1.py` | تست boot opt-in |
| `README.md` | فرمان/سیاست scheduler |
| `logs/scheduler.json` | صف پایدار (runtime، gitignored) |
| `logs/scheduler-events.jsonl` | رویدادهای زمان‌بندی |

---

## ۷. جمع‌بندی

فاز سه شکاف «اجرای دستی» و «اجرای مدیریت‌شده» را پر کرد: صف پایدار،
اولویت/وابستگی/ظرفیت، قفل پروژه، pause/resume/cancel، retry/backoff،
بازیابی restart و جداسازی کامل از watch. اکنون می‌توان چند پروژهٔ مستقل را
با سیاست روشن در صف گذاشت و اجرای آن‌ها را کنترل کرد.
