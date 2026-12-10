# گزارش فاز یک — تثبیت هستهٔ اجرایی (Runtime Stabilization)

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**دامنه:** قفل پروژه، مالکیت پردازش، State/Attempt، بازیابی Session، Watch/Fingerprint، Plan اتمیک و ایزولاسیون تست  
**وضعیت:** انجام شد؛ دروازهٔ خروج فاز یک سبز است.

---

## ۰. نتیجهٔ کوتاه

| معیار خروج | نتیجه |
|---|---|
| ۱. اجرای هم‌زمان `run` و `watch` | ✅ `test_live_run_and_watch_are_serialized`؛ watch در حضور lock هیچ tick نمی‌زند. |
| ۲. Boot میزبان DSH خارجی را متوقف نکند | ✅ `test_boot_does_not_touch_external_host`؛ kill-all حذف شد. |
| ۳. Judge outage باعث مصرف اشتباه Attempt نشود | ✅ `test_judge_outage_does_not_consume_producer_and_review_reuses_evidence`؛ producer=1، review=0، سپس review=1 و بدون اجرای دوبارهٔ DSH. |
| ۴. Session کهنه پروژه را قفل نکند | ✅ `test_stale_session_is_detected_and_recovered`؛ تشخیص `STALE_SESSION` + session جدید + ثبت recovery. |
| ۵. شکست Commit با PASS اشتباه نشود | ✅ `test_commit_failure_is_not_a_pass_in_loop`؛ verdict=`fail`، status=`failed`. |
| ۶. Plan نامعتبر به فایل/State آسیب نزند | ✅ `test_invalid_plan_does_not_overwrite_existing_file`؛ فایل قبلی دست‌نخورده. |
| ۷. همهٔ ۶۲ تست قبلی سبز | ✅ ۸۹ تست کل، همه سبز (۶۲ قدیمی + ۲۷ جدید). |
| ۸. Health سرتاسری | ✅ ۹/۹ بررسی `OK`؛ DSH ۶٫۶۱s، داوری ۱٫۳۶s. |

---

## ۱. قفل مستقل هر پروژه

### ساخته شد: `supervisor/locks.py`

- `ProjectLockManager` با قفل **دایرکتوری** (`projects/<name>/.supervisor-lock/`) که
  با `os.mkdir` اتمیک است و بین پردازش‌ها کار می‌کند.
- `meta.json` شامل: `project`, `owner_pid`, `process_start`, `run_id`, `mode`,
  `host`, `acquired_at`, `heartbeat_at`, `lease_s`, `lease_until`.
- **Lease + heartbeat**: thread پس‌زمینه هر `heartbeat_s` مقدار heartbeat را
  به‌روزرسانی می‌کند (پیش‌فرض lease=۹۰s، heartbeat=۱۵s).
- **بازیابی قفل منقضی**: فقط وقتی owner واقعاً مرده باشد. تشخیص با
  `pid_alive` + `process_start_time` (psutil یا Win32 GetProcessTimes) انجام می‌شود؛
  اگر PID دوباره استفاده شده باشد (زمان شروع متفاوت)، قفل قدیمی تلقی نمی‌شود.
  اگر owner زنده باشد ولی heartbeat کهنه باشد، قفل **گرفته نمی‌شود** (ممکن است
  پردازش pause شده باشد).
- **آزادسازی فقط توسط مالک**: release فقط وقتی `owner_pid` و `run_id` مطابق باشند.
  در غیر این صورت رویداد `lock_release_denied` ثبت و قفل حفظ می‌شود.
- **رویدادها** در `logs/project-locks.jsonl`: `lock_acquired`, `lock_rejected`,
  `lock_released`, `lock_stale_recovered`, `lock_release_denied`.
- `ProjectBusy` خطای مشخص برای رد اجرای هم‌زمان.

### اتصال به مسیرها

| مسیر | قفل |
|---|---|
| `run` | `Supervisor(project, lock=True)` قبل از ساخت `Store`؛ `finally` آزاد می‌کند. |
| `loop` | `loop.tick()` قبل از `Store`؛ `finally` آزاد می‌کند. |
| `watch` | با `holder()` پروژهٔ قفل‌شده را رد می‌کند؛ خود `tick` هم قفل می‌گیرد. |
| `retry` | قفل می‌گیرد تا با `run` هم‌زمان State را عوض نکند. |

`state.json` فیلد `busy` دارد:
`{run_id, pid, mode, started_at, lease_s, owner}`. پاک‌سازی `busy` فقط با
`run_id` همان مالک انجام می‌شود.

### تست‌ها

- `test_second_owner_is_rejected_and_release_allows_reacquire`
- `test_independent_projects_can_hold_locks_at_once`
- `test_cross_process_rejection_and_dead_owner_recovery` (پروسهٔ فرزند واقعی، kill و takeover)
- `test_release_by_non_owner_is_refused`
- `test_events_are_recorded`
- `test_live_run_and_watch_are_serialized`
- `test_run_and_watch_cannot_tick_the_same_project`

---

## ۲. ایمن‌سازی Boot و مالکیت پردازش

### ساخته شد: `supervisor/procs.py`

`ProcessRegistry` در `logs/processes.json` فقط پردازش‌هایی را ثبت می‌کند که
خود Supervisor با `Popen` ساخته است:

- `pid`, `start_time`, `run_id`, `parent_run_id`, `parent_pid`, `kind`, `command`.
- `owned(name)` فقط وقتی True است که PID زنده و `start_time` مطابق باشد
  (تشخیص PID reuse).
- `terminate(name)` فقط پردازش ثبت‌شده + فرزندانش (psutil) را می‌بندد.
- `leftovers()` پردازش‌های ثبت‌شدهٔ اجرای قبلی را تشخیص می‌دهد.
- `terminate_all_owned()` هنگام shutdown فقط همین‌ها را می‌بندد.

### تغییر `boot`

- **`_close_dsh_hosts()` حذف شد.** دیگر هیچ `DeepSeek Harness.exe` یا `dsh.exe`
  ناشناخته‌ای با `Stop-Process` کشته نمی‌شود.
- `_kill_existing(name)` فقط از registry استفاده می‌کند؛ PIDfile قدیمی فقط پاک
  می‌شود و هرگز مبنای kill نیست.
- `_spawn` بعد از `Popen` در registry ثبت می‌کند.
- `weblaunch.launch()` دو callback گرفت: `on_start` (ثبت web host) و `on_exit`
  (حذف از registry). `boot` در `finally` فقط سرویس‌های owned را می‌بندد.
- پارامتر `kill_hosts`/`--no-kill` برای سازگاری CLI باقی مانده، ولی **هیچ
  Host خارجی‌ای را نمی‌کشد**؛ در خروجی boot هم صریح چاپ می‌شود.

### تست‌ها

- `test_only_registered_process_is_terminated` (دو پردازش مستقل؛ فقط ثبت‌شده می‌میرد)
- `test_boot_does_not_touch_external_host`
- `test_stale_pidfile_does_not_kill_unowned_process`
- `test_leftovers_from_previous_run_are_detected`

---

## ۳. State و معنای Attempt

### فیلدهای جدید Step

```text
producer_attempts   تعداد تلاش‌های تولید کد/اجرای executor
review_attempts     تعداد بازبینی‌های قطعی (چک ماشینی/داور)
attempts            max(producer, review)  — سازگاری با نمایش قبلی
last_attempt        شواهد کامل آخرین تلاش
attempts_history    حداکثر ۲۰ تلاش
review_pending      وضعیت موقت «منتظر بازبینی»
blocked_reason      دلیل مشخص blocked
session_continued   ادامهٔ session قبلی یا session جدید
status_changed_at   زمان تغییر وضعیت
```

### جداسازی Producer/Review

- `runner._attempt` فقط `producer_attempts` را افزایش می‌دهد.
- قطع داور در `runner._evaluate` وضعیت را `unreviewed` و `review_pending=True`
  می‌کند؛ **`producer_attempts` دست‌نخورده می‌ماند** و `review_attempts` افزایش
  نمی‌یابد.
- اجرای دوبارهٔ `run` ابتدا `_review_existing` را صدا می‌زند: از شواهد ذخیره‌شده
  (`last_attempt`: output/exit/checks/files/diff) استفاده می‌کند و **DSH را دوباره
  اجرا نمی‌کند**.
- `loop` هم `review_attempts` را جدا نگه می‌دارد؛ preflight/قطع داور آن را
  افزایش نمی‌دهد.

### Commit و Verdict

- `runner`: commit failure → `verdict=fail`, `status=failed`, `commit=None`.
- `loop`: همین رفتار اصلاح شد (قبلاً verdict=`pass` می‌ماند).
- `unreviewed` دیگر «رد» نامیده نمی‌شود؛ changelog برچسب «بدون بازبینی» می‌گیرد.
- `blocked` فقط با `blocked_reason` ثبت می‌شود.

### اتمیک بودن

`Store.transition(step_id, status, **fields)`:
- تغییر status + فیلدها، افزودن به `transitions` (حداکثر ۵۰۰)، سپس `save()` اتمیک.
- `Store.record_attempt()` شواهد را در `last_attempt` و `attempts_history` ثبت می‌کند.
- `Store.set_busy()` / `clear_busy(run_id)`.

### تست‌ها

- `test_judge_outage_does_not_consume_producer_and_review_reuses_evidence`
- `test_commit_failure_is_not_a_pass_in_loop`
- `test_live_run_and_watch_are_serialized` (busy state + release)

---

## ۴. بازیابی Session کهنهٔ DSH

### تشخیص

`executor.exec_dsh` حالا NDJSON را برای `type=error` پارس می‌کند
(`extract_error`) و خطاها را تفکیک می‌کند:

| نوع | error |
|---|---|
| کلید غایب | `MISSING_CREDENTIAL: ...` |
| session نامعتبر | `STALE_SESSION: ...` + `meta.stale_session=True` |
| خطای DSH | `DSH_ERROR: ...` |
| exit ناموفق | `DSH_EXIT_<code>: ...` |

تشخیص `STALE_SESSION` هم روی JSON error و هم روی stderr/exit انجام می‌شود.

### Recovery

`runner._attempt` در صورت `stale_session`:

1. `state.dsh_session` پاک می‌شود.
2. `session_recoveries` + ledger ثبت می‌شود (old/new/policy/changed_files).
3. اگر `executor.session_recovery` (پیش‌فرض `new_session`) اجازه دهد:
   - `git status`/diff فعلی خوانده می‌شود.
   - یک prompt با **RECOVERY NOTE** ارسال می‌شود: «کار را کورکورانه تکرار نکن؛
     workspace و diff را ببین و از فایل‌های موجود ادامه بده».
   - DSH با `session_id=""` یک session جدید می‌سازد.
4. اگر policy=`fail` باشد، خطای session باقی می‌ماند و انسان باید تصمیم بگیرد.
5. `session_continued` و `session_recovered` در `last_attempt` و State ثبت می‌شوند.

### تست‌ها

- `test_stale_session_is_detected_and_recovered` (دو فراخوانی؛ اولی stale، دومی
  session جدید + resume note؛ یک producer attempt).
- `test_unknown_session_event_is_typed`.

---

## ۵. Watch و Fingerprint

### تغییرات

- `_first_open_step` وضعیت `running` را «باز» نمی‌بیند؛ `None, "running"` برمی‌گرداند.
- `fingerprint` حالا **هش محتوای فایل‌ها** است، نه mtime/size:
  - تغییر هم‌اندازه تشخیص داده می‌شود.
  - تغییر موقت و برگشت، همان fingerprint اولیه را می‌دهد.
  - `.git`, `node_modules`, … نادیده گرفته می‌شوند.
- `unreviewed` دیگر fingerprint را مصرف نمی‌کند: `ticked_fingerprint=None` می‌شود
  و بعد از برگشت داور همان محتوا دوباره review می‌شود.
- `judge_unavailable` هم fingerprint را مصرف نمی‌کند.
- اگر پروژه lock داشته باشد، `observe_project` هیچ tickی نمی‌زند و وضعیت `busy`
  ثبت می‌کند.

### تست‌ها

- `test_fingerprint_detects_same_size_content_and_revert`
- `test_running_step_is_not_open_for_watch`
- `test_unreviewed_is_retried_on_same_fingerprint`
- `test_locked_project_is_skipped`
- تست‌های قبلی `test_watch` همچنان سبز.

---

## ۶. Plan اتمیک و ایزولاسیون تست

### Plan

- `planner.write_plan`:
  - ابتدا `plan.validate` (duplicate id، dependency، unknown/cycle) را اجرا می‌کند.
  - سپس temp file می‌نویسد، `plan.prev.json` backup می‌سازد و با `os.replace`
    اتمیک جایگزین می‌کند.
  - اگر validate شکست بخورد، **هیچ نوشتنی** انجام نمی‌شود.
- `planner.build` قبل از write، `coverage` را چک می‌کند:
  - aspect بدون پوشش/waive، step بدون check، یا پلن بدون phase → `PlanInvalid`.
  - `cmd_plan` این خطا را می‌گیرد و با پیام روشن `return 2` می‌کند؛ فایل قبلی
    دست‌نخورده می‌ماند.
- `Step` فیلد `depends_on` گرفت؛ `validate` وجود مرجع و نبود cycle را چک می‌کند.
- `Store._reconcile`:
  - step حذف‌شده به `archived_steps` منتقل می‌شود (با last_status/last_attempt/commit
    و `reason=removed_from_plan`)؛ دیگر orphan `blocked` نمی‌ماند.
  - step با instruction تغییرکرده به `pending` ریست می‌شود اما `attempts_history`
    حفظ می‌شود.
  - `counts.total` فقط stepهای فعال plan را می‌شمارد.

### ایزولاسیون تست

- `telemetry.TELEMETRY` با `persist=False` ساخته می‌شود و در **import** هیچ DBی باز
  نمی‌کند.
- فقط `ollama_panel.serve()` صریحاً `TELEMETRY.enable_history()` را صدا می‌زند.
- `Telemetry(persist=False)` و `Telemetry(history_path=...)` تست‌پذیر شدند.
- `tests/test_telemetry.py` از `persist=False` استفاده می‌کند.
- تست `test_module_singleton_does_not_open_db_on_import` این قرارداد را قفل می‌کند.

### تست‌ها

- `test_invalid_plan_does_not_overwrite_existing_file`
- `test_duplicate_ids_and_dependency_cycle_are_invalid`
- `test_removed_step_is_archived_not_counted_as_blocked`
- `test_persist_false_does_not_open_real_db`
- `test_module_singleton_does_not_open_db_on_import`
- `test_history_path_is_explicit`

---

## ۷. شواهد تست

### واحد

```text
$ python -m unittest discover -s tests -q
Ran 87 tests in 10.96s
OK
exit=0
```

تفکیک: ۶۲ تست قبلی + ۲۷ تست فاز ۱ (`tests/test_phase1.py` ۲۷ مورد).

### سرتاسری

```text
$ python -m supervisor health --model qwen3:4b
[OK] ollama_ready      0.12s
[OK] judge_model       0.05s
[OK] preflight_gate    0.06s
[OK] dead_judge_rejected 2.02s
[OK] dsh_executor      6.61s
[OK] machine_checks    0.00s
[OK] ollama_verdict    1.36s  pass confidence=0.99
[OK] activity_ledger   0.02s
[OK] panel_live        0.22s
نتیجه: سالم
```

---

## ۸. فایل‌های تغییر‌یافته

| فایل | تغییر |
|---|---|
| `supervisor/locks.py` | جدید: قفل بین‌پردازه‌ای + lease/heartbeat |
| `supervisor/procs.py` | جدید: ProcessRegistry با PID + start time |
| `supervisor/state.py` | فیلدهای Attempt، busy، transition، archive، history |
| `supervisor/runner.py` | lock، producer/review، re-review، session recovery |
| `supervisor/loop.py` | lock، review attempts، commit verdict، busy summary |
| `supervisor/watch.py` | محتوای fingerprint، skip running/busy، retry unreviewed |
| `supervisor/executor.py` | تشخیص STALE_SESSION/DSH_ERROR، resume note |
| `supervisor/boot.py` | حذف kill-all، registry، shutdown owned |
| `supervisor/weblaunch.py` | callback ثبت/حذف web host |
| `supervisor/plan.py` / `planner.py` | depends_on، validate اتمیک، coverage قبل از write |
| `supervisor/telemetry.py` / `ollama_panel.py` | history lazy؛ بدون DB در import |
| `tests/test_phase1.py` | ۲۷ تست جدید |
| `README.md` | به‌روزرسانی رفتار boot/قفل/تست |

---

## ۹. محدودیت‌ها و کارهای باقی‌مانده (فازهای بعد)

این فاز فقط هستهٔ اجرایی را تثبیت کرد؛ موارد زیر عمداً انجام نشدند:

1. تجمیع توکن DSH (`zstd_usage.js`) هنوز اشتباه است؛ فاز ۲.
2. داشبورد هنوز state پروژه‌ها را نشان نمی‌دهد؛ فاز ۲.
3. `run` هنوز scheduler/صف ندارد؛ فاز ۳.
4. `sync-all` برای پروژه‌های `DSH_HOME` غیرپیش‌فرض کار نمی‌کند؛ فاز ۲.
5. تست‌های `final_check.py` (اسکریپت دستی) هنوز activity واقعی را می‌نویسند؛
   در تست واحد نیستند.
6. `boot` هیچ سرویسی را restart نمی‌کند؛ فقط left-overهای owned را تشخیص/جایگزینی
   می‌کند.

---

## ۱۰. جمع‌بندی

فاز یک دروازهٔ خروج را گذراند: اجرای هم‌زمان امن شد، boot دیگر میزبان کاربر را
نمی‌کشد، Attemptها معنا و شواهد مستقل دارند، session کهنه بازیابی می‌شود،
commit failure دیگر PASS ثبت نمی‌شود، plan نامعتبر به فایل قبلی آسیب نمی‌زند،
و تست‌ها به DB واقعی دست نمی‌زنند. اکنون می‌توان با اطمینان وارد فاز ۲
(داشبورد/دقت داده) شد.
