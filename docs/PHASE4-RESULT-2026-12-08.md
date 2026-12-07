# نتیجهٔ فاز ۴ — پایداری، تاریخچه، هشدار و تحویل

**تاریخ:** ۲۰۲۶-۱۲-۰۸، حدود ۰۰:۵۶ تا ۰۱:۰۵ (Asia/Tehran)  
**وضعیت:** ✅ انجام شد  
**تست‌ها:** ۴۴ تست، همه سبز  
**تحویل:** هر دو مخزن commit و push شدند.

---

## ۱. چه ساخته شد

| مورد | پیاده‌سازی |
|---|---|
| **۴٫۱ هشدارها** | toast برای VRAM > ۹۰٪، نرخ خطای مدل > ۲۰٪، latency > ۳۰s + بنر برای قطع/مدل صفر/خطای مدل |
| **۴٫۲ تاریخچه** | `logs/telemetry.sqlite` (WAL)، یک ردیف/ثانیه، retention ۷ روز، بازه‌های ۱/۶/۲۴ ساعت |
| **۴٫۳ هزینه** | `estimate_cost()` با قیمت‌های قابل تنظیم env؛ نمایش در notes |
| **۴٫۴ لاگ پنل** | `Handler.handle_one_request` قطع اتصال مرورگر را می‌گیرد؛ `panel-8771.err` خالی |
| **۴٫۵ e2e** | ۴ تست HTTP: صفحه + healthy/missing/down |
| **۴٫۶ مستندات** | `docs/LIVE-DASHBOARD.md` |
| **۴٫۷ commit/push** | AI Desktop + این مخزن |

---

## ۲. تاریخچه

```text
DB:        logs/telemetry.sqlite
Mode:      WAL
Row:       ts, ollama_up, model_count, ollama_cpu, ollama_eval,
           ds_out, system_cpu, system_ram, system_gpu, vram
Retention: 7 days (pruned every 500 rows)
Range:     1m/5m/15m from memory · 1h/6h/24h from SQLite
```

`/api/live?seconds=3600` و `86400` از تاریخچه می‌خوانند؛ UI گزینه‌های ۱/۶/۲۴ ساعت را دارد.

---

## ۳. هزینه

```python
estimate_cost(tokens) = (
    input * 0.27 + cache_read * 0.07 + output * 1.10
) / 1_000_000
```

قیمت‌ها با env قابل تغییرند:

```text
DEEPSEEK_PRICE_INPUT_PER_M
DEEPSEEK_PRICE_CACHE_PER_M
DEEPSEEK_PRICE_OUTPUT_PER_M
```

**تخمینی است، نه صورتحساب.** در UI با برچسب «هزینهٔ تخمینی» نمایش داده می‌شود.

---

## ۴. هشدارها

| شرط | سطح |
|---|---|
| VRAM > ۹۰٪ | قرمز |
| خطای مدل > ۲۰٪ (حداقل ۳ درخواست) | زرد |
| latency > ۳۰s | زرد |
| قطع سرویس / مدل صفر / خطای مدل | بنر بالای صفحه |

خطاهای ابری جدا شمارش می‌شوند و بنر را فعال نمی‌کنند.

---

## ۵. تست‌ها

```text
Ran 44 tests in 4.353s
OK
```

- ۳۱ تست Supervisor (preflight/guard/gate/runner)
- ۴ تست telemetry
- ۵ تست history/cost
- ۴ تست HTTP e2e (صفحه + healthy/missing/down)

AI Desktop:

```text
npm run typecheck  → OK
vitest (26 tests)  → OK
```

---

## ۶. تحویل

| مخزن | commit | push |
|---|---|---|
| `ai-desktop` | `589e400` — `feat(providers): allow keyless loopback providers` | ✅ `master` |
| `deepseek-harness-supervisor` | `bbd4937` — `feat: live telemetry dashboard, fail-fast preflight, history and alerts` | ✅ `main` |

> کامیت نهایی مستندات Phase 4 ممکن است هش جدیدی بعد از این فایل باشد.

---

## ۷. کارهای باقی‌مانده (اختیاری)

| مورد | توضیح |
|---|---|
| proxy `11435` | برای توکن همهٔ کلاینت‌های Ollama (نه فقط Judge) |
| SSE در UI | فعلاً polling ۱ ثانیه؛ SSE آماده است |
| کلید DeepSeek در AI Desktop (0.11) | provider سفارشی Ollama keyless کار می‌کند؛ برای DeepSeek داخل اپ کلید لازم است |
| ۸b به‌عنوان داور | روی ۶GB سرریز می‌کند؛ ۴b توصیه می‌شود |

---

## ۸. جمع‌بندی

- مدل‌ها برگشتند (`qwen3:4b`/`qwen3:8b`).
- preflight از skip بی‌صدا جلوگیری می‌کند.
- پنل زنده روی دادهٔ واقعی + تاریخچهٔ ۷ روز + هشدار + هزینه.
- تست‌ها سبز و هر دو مخزن push شده‌اند.

مرجع: [`LIVE-DASHBOARD.md`](LIVE-DASHBOARD.md)، [`CHECKLIST-fixes-and-live-dashboard.md`](CHECKLIST-fixes-and-live-dashboard.md)، [`REPORT-ollama-live-dashboard.md`](REPORT-ollama-live-dashboard.md).
