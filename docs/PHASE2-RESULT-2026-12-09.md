# گزارش فاز دو — صحت داده، مصرف توکن و داشبورد

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ داشبورد اکنون فقط Sessionهای متصل به پروژه را نشان می‌دهد و آمار توکن از دادهٔ خام DSH بازسازی شد.

![داشبورد فاز دو](img/phase2-live.png)

---

## ۰. نتیجهٔ کوتاه

| موضوع | نتیجه |
|---|---|
| قرارداد usage | DSH v4 **incremental per step** است؛ جمع stepها = total session |
| باگ واقعی | `extract_usage` با `max` فقط آخرین step را می‌گرفت؛ `state.stats` کم‌شماری می‌کرد |
| `zstd_usage.js` | جمع درست بود؛ اکنون dedupe، حالت cumulative، partial و multi-session هم دارد |
| SQLite | migration به schema 3 با backup؛ ردیف‌های قدیمی `legacy-unverified` و در نمودار `NULL` |
| State stats | ۳ پروژه از Session بازسازی شد؛ مقادیر قبلی در `stats_legacy_tokens` حفظ شد |
| Dashboard | `/api/projects` + انتخاب پروژه + Session همان پروژه؛ بدون پروژه هیچ Sessionی نمایش داده نمی‌شود |
| تست | **۱۱۱ تست**، همه سبز |
| Health | ۹/۹ بررسی `OK` |

---

## ۱. قرارداد Usage و اصلاح تجمیع (۲٫۱)

### ۱٫۱. یافتهٔ اصلی

`assistant/message.data.usage` در session v4 برای **همان step** است، نه cumulative کل session. نمونهٔ واقعی `projects/healthcheck`:

```text
step 1: {input:606,  output:77,  cache:5888,  total:6571}
step 2: {input:204,  output:83,  cache:6400,  total:6687}
step 3: {input:245,  output:194, cache:6528,  total:6967}
step 4: {input:157,  output:252, cache:6912,  total:7321}
step 5: {input:520,  output:347, cache:7296,  total:8163}
step 6: {input:1701, output:237, cache:8064,  total:10002}
step 7: {input:202,  output:199, cache:9856,  total:10257}
step 8: {input:180,  output:237, cache:10112, total:10529}
step 9: {input:177,  output:84,  cache:10368, total:10629}
```

- جمع ۹ step = **۷۷٬۱۲۶** (input 3,992 / output 1,710 / cache 71,424)
- `max` قدیمی = **۱۰٬۶۲۹** (فقط step 9)
- `state.stats.total_tokens` قبلی = ۱۰٬۶۲۹ → **۷٫۲ برابر کم‌شماری**
- `zstd_usage.js` از قبل جمع می‌زد و ۷۷٬۱۲۶ را درست می‌داد.

**تصحیح مستندات فاز صفر:** در گزارش قبلی جهت باگ برعکس تشخیص داده شده بود. یک erratum در ابتدای `docs/PHASE0-AUDIT-2026-12-09.md` و در بخش ۵٫۴ اضافه شد.

### ۱٫۲. پیاده‌سازی

- `supervisor/usage.py` (جدید):
  - `normalise()` برای camelCase و snake_case (`inputTokens`, `cacheReadTokens`, …).
  - `event_key()`: `(turn, step)` → `seq` → `id` → hash؛ برای dedupe.
  - `aggregate_events(events, mode="auto")`:
    - **incremental** (پیش‌فرض DSH v4): جمع unique stepها.
    - **cumulative**: فقط آخرین record؛ هرگز دوباره جمع نمی‌شود.
    - mode از `usageMode`/`usage_mode`/`cumulative:true` یا `DSH_USAGE_MODE` قابل تعیین است.
    - `events`, `unique`, `method`, `uncertain` را برمی‌گرداند.
  - `events_from_status_lines()` برای NDJSON خروجی headless.
- `executor.extract_usage` اکنون جمع per-step است (نه max) و `method/unique/uncertain` دارد.
- `zstd_usage.js`:
  - decompression با شمارش frameهای decoded/failed/empty؛
  - dedupe با `(turn,step)` و آخرین record؛
  - پشتیبانی `usageMode: "cumulative"` / `DSH_USAGE_MODE=cumulative`؛
  - `partial`/`uncertain` برای frame ناقص یا خطای parse؛
  - خروجی `usage: {method, events, unique, partial, uncertain, frames, decoded, failed, parse_errors, empty_frames}`.
- `dsh_usage.py`:
  - `find_session(session_id, home)` و `read_usage_ex()`؛
  - `DSH_HOME`/`executor.dsh_home` را رعایت می‌کند؛
  - `aggregate_sessions(paths)` برای چند session بدون جمع دوباره؛
  - خروجی tokens نرمال‌شده (`input/output/cache_read/cache_write/total`)؛
  - **`latest_session()` حذف شد**؛ هیچ مسیری «جدیدترین فایل» را برای داشبورد انتخاب نمی‌کند.

### ۱٫۳. Fixtureها و تست‌ها

`tests/test_usage.py` (۹ تست):

- دوپیامی incremental: total = ۲۱۰ (نه ۱۵۰ آخرین).
- دوپیامی cumulative: total = ۱۶۰ (نه ۲۷۰ جمع دوباره).
- duplicate step: یک‌بار (۱۵۰).
- status lines: جمع ۲۱۰ نه max ۱۰۰.
- session ناقص/قطع‌شده: `partial=true`، total = ۱۰۰ (lower bound، نه صفر).
- چند session: sum جدا و session_count.
- `zstd_usage.js` با fixtureهای واقعی zstd (Node helper).

**مقایسه با منبع اصلی:** همان session واقعی healthcheck با Node و با جمع Python به ۷۷٬۱۲۶ رسید؛ state قدیمی ۱۰٬۶۲۹ بود. اکنون `executor.extract_usage(raw-h1-1)` نیز ۷۷٬۱۲۶ می‌دهد.

### ۱٫۴. روش محاسبه و عدم قطعیت

```text
session_total = Σ usage(step)  برای unique (turn, step)
```

- پیش‌فرض **incremental** است؛ اگر emitter صریحاً cumulative اعلام کند، آخرین مقدار استفاده می‌شود.
- session ناقص (frame آخر قابل decode نبود) → total **lower bound** و `uncertain=true`؛ هرگز صفر نمی‌شود.
- usageهای تکراری با کلید یکتا یک‌بار شمرده می‌شوند.
- cache read بخشی از total گزارش DSH است و در هزینه هم جدا محاسبه می‌شود؛ قیمت‌ها تخمینی‌اند (`DEEPSEEK_PRICE_*`).

---

## ۲. بازسازی آمار و هزینه (۲٫۲)

### ۲٫۱. Migration SQLite

`supervisor/history.py` به **schema 3** رسید:

```text
samples(
  ts, ollama_up, model_count, ollama_cpu, ollama_eval,
  ds_out NULL, ds_out_quality,
  project NULL,
  system_cpu, system_ram, system_gpu, vram
)
meta(key, value)
```

- قبل از migration یک backup SQLite با `sqlite3.backup()` گرفته می‌شود.
- جدول قدیمی به `samples_legacy_<ts>` تغییر نام می‌دهد و داده‌های خام حفظ می‌شوند.
- ردیف‌های قدیمی `ds_out_quality='legacy-unverified'` می‌گیرند.
- `ds_out` برای session نامعلوم **NULL** می‌شود؛ نه صفر.
- ستون `project` برای سری‌های per-project اضافه شد.
- meta شامل `schema_version`, `migrated_at`, `migration_backup`, `legacy_table`, `usage_rebuilt_at`, `usage_rebuild_version`, `usage_rebuild_backup` است.

وضعیت واقعی پس از migration:

```text
schema_version = 3
backup         = logs/telemetry.sqlite.bak-20261209-025852
legacy table   = samples_legacy_1796772260
rows           = 78,078
quality        = legacy-unverified 77,821 | measured 202 | unknown 55
```

> `legacy-unverified` هرگز در نمودار به‌عنوان عدد معتبر نمایش داده نمی‌شود؛ `History.series()` برای این ردیف‌ها `NULL` برمی‌گرداند. `project` قدیمی هم NULL است، بنابراین سری ۲۴ساعتهٔ هر پروژه از لحظهٔ فعال‌شدن ستون project شروع می‌شود.

### ۲٫۲. بازسازی State

`supervisor/rebuild.py` + `python -m supervisor rebuild-usage --apply`:

1. backup DB و state هر پروژه؛
2. محاسبهٔ usage از Session همان پروژه؛
3. `stats_legacy_tokens` = مقادیر قبلی؛
4. `input_tokens/output_tokens/cache_tokens/total_tokens` = session؛
5. `token_source = dsh-session-incremental`، `tokens_rebuilt_at`؛
6. پروژه بدون Session: `token_source = unknown` و **عدم تغییر/صفرسازی** اعداد قبلی؛
7. گزارش JSON + Markdown در `logs/usage-rebuild-*.md`.

نتیجهٔ واقعی:

| پروژه | قدیمی | جدید | اختلاف | Session |
|---|---:|---:|---:|---|
| followup-test | 71,641 | 230,582 | +158,941 | `session-15116b…` |
| healthcheck | 10,629 | 77,126 | +66,497 | `session-9ec30f9b…` |
| textstats | 65,142 | 296,580 | +231,438 | `session-427646d2…` |
| ۶ پروژهٔ دیگر | 0 | unknown | — | بدون session |

مقادیر قبلی در `stats.stats_legacy_tokens` هر پروژه باقی مانده‌اند و `state.json.bak-usage-*` نیز ساخته شده است. گزارش: `logs/usage-rebuild-20261209-030115.md`.

---

## ۳. اتصال Dashboard به State پروژه‌ها (۲٫۳)

### ۳٫۱. API

`supervisor/projects_api.py` (جدید):

- `GET /api/projects` — فهرست پروژه‌ها با:
  - `id`, `phase`, `message`, `enabled`, `updated_at`, `last_updated_age_s`
  - `busy`, `owner` (PID/run_id/mode از lock + state.busy)
  - `steps` (passed/failed/blocked/…), `current_step`
  - `producer` جدا: status، producer_attempts، review_attempts، review_pending، last_attempt
  - `judge` جدا: enabled/model/status/last/age
  - `session`: `id`, `available`, `tokens`, `cost_usd`, `method`, `partial`, `uncertain`, `error`
  - `state_tokens` + `state_token_source` (legacy/unknown/rebuilt)
  - `token_delta` (Session − State)
  - `errors` (state خوانده نشد، session گم شد، token mismatch، blocked بدون دلیل…)
- `/api/live?project=<id>` فقط همان پروژه را به Telemetry می‌دهد.
- `/api/live` بدون project: `deepseek.available=false`, `reason="no linked DSH session selected"`، هیچ Sessionی از جدیدترین فایل انتخاب نمی‌شود.
- `/api/live/stream?project=<id>` هر ثانیه پروژه را دوباره می‌خواند.

### ۳٫۲. انتخاب Session

`Telemetry._deepseek(proc, session_usage)` دیگر `latest_session()` ندارد. فقط `session` همان project view را می‌گیرد؛ اگر `available=false` باشد، `tokens=None` و `cost=None` (نه صفر).

`history.record` فیلد `project` را ذخیره می‌کند و `history.series(seconds, project=...)` فقط نمونه‌های همان پروژه را برمی‌گرداند. `TELEMETRY.history` و snapshot series هم بر اساس `project` فیلتر می‌شوند.

### ۳٫۳. UI

`supervisor/live.html`:

- selector پروژه (`#project`) از `/api/projects` پر می‌شود؛
- کارت «پروژهٔ متصل»: phase، پیشرفت، busy/owner، Producer، Judge، Session، توکن Session، توکن State، اختلاف، هزینه، آخرین به‌روزرسانی، خطاها؛
- انتخاب پروژه، `seed`/poll/SSE را با `project=` می‌فرستد؛
- DeepSeek KPI فقط با `tokens_known` پر می‌شود؛ در غیر این صورت `—` و دلیل؛
- نمودار/نرخ‌ها `NULL` را به‌جای صفر رد می‌کنند.

نمونهٔ واقعی HTTP:

```text
GET /api/projects
  9 projects, errors=[]

GET /api/live?project=healthcheck
  deepseek.available = true
  session = session-9ec30f9b-ba60-4c67-b734-8ed905f7e94b
  tokens  = {input:3992, output:1710, cache_read:71424, total:77126}

GET /api/live
  deepseek.available = false
  reason = "no linked DSH session selected"
```

Browser check (Playwright، no console errors):

```text
selected = followup-test
session  = session-15116b5b-…
tokens   = 230.6K
state    = 230.6K
delta    = 0
switch to healthcheck → tokens 77.1K, state 77.1K, delta 0
```

اسکرین‌شات: [`docs/img/phase2-live.png`](img/phase2-live.png).

### ۳٫۴. تست چند پروژه

`tests/test_projects_api.py` (۹ تست):

- p1 با session s1 (110) و p2 با s2 (220): هر پروژه Session خودش را می‌گیرد.
- p3 بدون session: `tokens=None`، `token_source=unknown`، delta=None.
- p2 با state قدیمی 999: `legacy-unverified` + خطای token mismatch.
- producer/judge جدا.
- `/api/projects` HTTP.
- `/api/live` بدون project → `project=None` (هیچ Sessionی).
- `/api/live?project=p1` → project p1 و session s1.

---

## ۴. تست‌ها

```text
$ python -m unittest discover -s tests -q
Ran 111 tests in 16.6s
OK
```

تفکیک جدید:

| فایل | تعداد | موضوع |
|---|---:|---|
| `tests/test_usage.py` | 9 | incremental/cumulative/dedupe/partial/multi-session |
| `tests/test_projects_api.py` | 9 | Session per project، `/api/projects`، live binding، busy/owner |
| `tests/test_rebuild.py` | 4 | migration، backup، null-unknown، rebuild state |
| تست‌های قبلی | 89 | همه سبز |

Health:

```text
[OK] ollama_ready      0.12s
[OK] judge_model       0.05s
[OK] preflight_gate    0.05s
[OK] dead_judge_rejected 2.02s
[OK] dsh_executor      5.31s
[OK] machine_checks    0.00s
[OK] ollama_verdict    1.25s
[OK] activity_ledger   0.02s
[OK] panel_live        0.14s
نتیجه: سالم
```

---

## ۵. انطباق با چک‌لیست فاز دو

### ۲٫۱

| بند | وضعیت |
|---|---|
| بررسی قرارداد `zstd_usage.js` | ✅ |
| تشخیص Cumulative از Incremental | ✅ `usage.aggregate_events` + `usageMode` |
| جلوگیری از جمع دوبارهٔ cumulative | ✅ fixture و تست |
| تفکیک Usage Session از پروژه | ✅ `session.tokens` + `state_tokens` + `token_delta` |
| تفکیک Input/Output/Cache/… | ✅ |
| کلید یکتا برای رویداد | ✅ `(turn,step)`/seq/id/hash |
| جلوگیری از ثبت دوباره | ✅ dedupe + `unique` |
| Fixture دوپیامی | ✅ incremental و cumulative |
| Fixture چند Session | ✅ `aggregate_sessions` |
| Session ناقص/قطع‌شده | ✅ `partial/uncertain` |
| مقایسه با منبع DSH | ✅ session واقعی healthcheck 77,126 |
| مستند روش/عدم قطعیت | ✅ بخش ۱٫۴ |

### ۲٫۲

| بند | وضعیت |
|---|---|
| Backup SQLite | ✅ `*.bak-*` |
| نگهداری داده خام/تاریخچه | ✅ `samples_legacy_*` + state backup |
| Migration/Reconciliation | ✅ `history` schema 3 + `rebuild.py` |
| محاسبه مجدد از داده خام | ✅ Sessionهای DSH |
| علامت‌گذاری رکورد ناکافی | ✅ `legacy-unverified` / `unknown` |
| عدم جایگزینی نامعلوم با صفر | ✅ NULL + tokens None |
| ثبت تاریخ بازسازی | ✅ meta + `stats.tokens_rebuilt_at` |
| مقایسه قدیم/جدید | ✅ گزارش JSON/Markdown |
| گزارش اختلاف | ✅۳ پروژه با delta |

### ۲٫۳

| بند | وضعیت |
|---|---|
| `/api/projects` | ✅ |
| شناسه/وضعیت واقعی | ✅ `state.json` |
| Session مرتبط با پروژه | ✅ `state.dsh_session` + `dsh_home` |
| حذف انتخاب از جدیدترین فایل | ✅ `latest_session` حذف شد |
| اتصال به `state.json` | ✅ |
| busy/owner | ✅ lock + state |
| Judge و Producer جدا | ✅ |
| آخرین به‌روزرسانی | ✅ |
| خطاها/نامعلوم | ✅ `errors`, `tokens_known`, `unknown` |
| تست چند پروژه | ✅ |

---

## ۶. محدودیت‌ها و عدم قطعیت باقی‌مانده

1. **ردیف‌های قدیمی SQLite** (۷۷٬۸۲۱ ردیف) از نظر `ds_out` قابل بازسازی per-second نیستند؛ `NULL` و `legacy-unverified` شده‌اند. سری ۲۴ساعتهٔ هر پروژه از لحظهٔ migration به بعد رشد می‌کند.
2. **Session ناقص** فقط lower bound می‌دهد؛ `partial=true` و `uncertain` در API/UI قابل مشاهده است.
3. **هزینه** با قیمت‌های قابل تنظیم env تخمین زده می‌شود، نه صورت‌حساب.
4. **Judge status** در `/api/projects` از `last_judge` همان state می‌آید، نه probe زندهٔ Ollama؛ وضعیت probe در `/api/live` (`judge`) جداست.
5. **Projectهای بدون Session** (loop/manual) عدد صفر جعلی ندارند؛ `unknown` هستند.
6. **Scheduler/run خودکار** هنوز در فاز ۳ است.

---

## ۷. فایل‌ها

| فایل | تغییر |
|---|---|
| `supervisor/usage.py` | جدید: قرارداد aggregation |
| `supervisor/dsh_usage.py` | Session-based، DSH_HOME، aggregate_sessions، حذف latest |
| `supervisor/zstd_usage.js` | dedupe، cumulative، partial، per-step |
| `supervisor/executor.py` | `extract_usage` جمع per-step |
| `supervisor/history.py` | schema 3، backup، legacy/unknown، project column |
| `supervisor/rebuild.py` | migration/rebuild/report |
| `supervisor/projects_api.py` | جدید: `/api/projects` و project view |
| `supervisor/telemetry.py` | بدون latest session؛ project-aware series |
| `supervisor/ollama_panel.py` | `/api/projects`، `project=` در live/SSE |
| `supervisor/live.html` | selector پروژه + کارت وضعیت + نمایش نامعلوم |
| `supervisor/__main__.py` | `rebuild-usage` |
| `tests/test_usage.py` | ۹ تست |
| `tests/test_projects_api.py` | ۸ تست |
| `tests/test_rebuild.py` | ۴ تست |
| `docs/img/phase2-live.png` | اسکرین‌شات |

---

## ۸. جمع‌بندی

فاز دو نشان داد باگ اصلی در سمت **Supervisor** بود، نه در `zstd_usage.js`: usage در DSH v4 incremental per step است و `extract_usage` با `max` فقط آخرین step را ثبت می‌کرد. اکنون:

- هر Session با کلید یکتا و حالت incremental/cumulative تجمیع می‌شود؛
- SQLite با backup و legacy table به schema 3 مهاجرت کرد؛
- ۳ پروژه از Session واقعی بازسازی شد و مقادیر قبلی حفظ شدند؛
- داشبورد فقط Session متصل به پروژه را نمایش می‌دهد و بدون پروژه هیچ عددی نشان نمی‌دهد؛
- ۱۱۱ تست و health سرتاسری سبز است.
