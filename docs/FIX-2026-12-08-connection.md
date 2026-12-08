# گزارش اصلاح و تست سلامت — اتصال DeepSeek → ناظر → Ollama

**تاریخ:** ۲۰۲۶-۱۲-۰۸، ۰۷:۳۷ (Asia/Tehran)  
**وضعیت:** ✅ اصلاح شد و تست سرتاسری سبز است  
**تست واحد:** ۶۲ تست، همه سبز  
**تست واقعی:** `projects/healthcheck` با `dsh` و `qwen3:4b` → حکم `pass` + کامیت `85252ee`  
**آخرین health:** ۰۷:۳۶ — هر ۹ بررسی `OK`، پنل `0.73s`

---

## ۱. تشخیص قبلی و علت‌هایی که رفع شد

| مشکل | ریشه | اصلاح |
|---|---|---|
| Ollama بعد از بسته‌شدن برنمی‌گشت | `boot` عمداً guard را استارت نمی‌کرد و پروسهٔ قبلی مرده بود | `boot` حالا guard را با مدل `qwen3:4b` بالا می‌آورد؛ `guard --pause/--resume` هم اضافه شد |
| داور در پروژه‌ها کار نمی‌کرد | همهٔ پروژه‌ها `done` بودند، هیچ `loop/run`ی نبود و مدل پیش‌فرض `qwen3:8b` با ۶GB VRAM مرزی بود | مدل پیش‌فرض/پروژه‌ها به `qwen3:4b` تغییر کرد؛ `healthcheck` و `watch` اضافه شدند |
| هیچ ناظر خودکاری نبود | `loop` فقط دستی اجرا می‌شد | `watch` اضافه شد: فقط پروژهٔ دارای مرحلهٔ باز، بعد از settle، یک‌بار per fingerprint |
| پنل ۶ تا ۱۸ ثانیه قفل می‌شد | هر snapshot سه probe همگام به `11434` می‌زد؛ با خاموشی، هر refusal ~۲s | `OllamaProbe` پس‌زمینه؛ snapshot دیگر شبکه را در request thread صدا نمی‌زند |
| «خطای مدل ۱۰۰٪» گمراه‌کننده بود | `err/(chat+err)` با `chat=0` | `error_pct=None` وقتی chat صفر است؛ زیرنویس «هیچ درخواست chat ثبت نشده» |
| هیچ تست سرتاسری نبود | فقط تست واحد | `supervisor health` + پروژهٔ `healthcheck` |

---

## ۲. چه چیزهایی تغییر کرد

### کد

- `supervisor/health.py` — تست سرتاسری واقعی: ensure Ollama/مدل، preflight، کنترل منفی (داور مرده)، اجرای `dsh --profile headless`، چک ماشینی، حکم Ollama، activity ledger و `/api/live`.
- `supervisor/watch.py` — ناظر خودکار با fingerprint، settle، جلوگیری از tick تکراری، و عدم tick وقتی داور پایین است.
- `supervisor/telemetry.py` — `OllamaProbe` غیرمسدودکننده، `probe_age_s`، `error_pct/error_label`، وضعیت `judge` (idle/calls/last_ts).
- `supervisor/serverlog.py` — `/api/tags` و `/api/ps` دیگر «خطای مدل» شمرده نمی‌شوند (پروب سلامت‌اند، نه درخواست مدل).
- `supervisor/boot.py` — استارت guard و watch (+ `--no-guard`/`--no-watch`/`--guard-model`).
- `supervisor/guard.py` — توقف/فعال‌سازی با `logs/guard.pause` و `--pause/--resume`.
- `supervisor/__main__.py` — فرمان‌های `health`، `watch`، گزینه‌های boot و guard.
- `supervisor/live.html` — KPI خروجی DeepSeek (به‌جای total تجمعی)، نرخ خطای درست، بنر «داور فراخوانی نمی‌شود».
- `supervisor/settings.py` + `supervisor/ollama.py` + `projects/*/config.json` — مدل داور `qwen3:4b`.

### تست‌ها

- `tests/test_health.py` — گزارش، پنل، و کل زنجیره با mock.
- `tests/test_watch.py` — fingerprint، settle، tick یک‌بار، و عدم tick با داور خاموش.
- `tests/test_telemetry.py` — نرخ خطا با chat=0 و chat>0، probe غیرمسدودکننده.

### مستندات

- `README.md` — فرمان‌های جدید، مرز معماری (DSH هیچ provider اولاما ندارد)، تست سلامت.
- `docs/LIVE-DASHBOARD.md` — guard/watch/health و توضیح «دفتر فعالیت داور».

---

## ۳. شواهد تست

### ۳٫۱. تست واحد

```text
Ran 62 tests in 7.3s
OK
```

### ۳٫۲. `doctor`

```text
[ok]  ollama judge: qwen3:4b ready (2 local models)
[ok]  dsh binary: ...\dsh.CMD
[ok]  DEEPSEEK_API_KEY: found
[ok]  git: ...
[ok]  plan: 1 step(s)
نتیجه: همه‌چیز آماده است.
```

### ۳٫۳. اجرای واقعی پروژه (DSH + Ollama)

```text
[supervisor] project=healthcheck executor=dsh judge=qwen3:4b steps=1

phase=تمام شد  همه مراحل تأیید شدند
  h1     قبول         verdict=pass commit=85252ee
```

### ۳٫۴. تست سرتاسری `health`

```text
[OK  ] ollama_ready             0.06s  guard.ensure(model=qwen3:4b) -> ready
[OK  ] judge_model              0.03s  qwen3:4b ready (2 local models)
[OK  ] preflight_gate           0.05s  qwen3:4b ready (2 local models)
[OK  ] dead_judge_rejected      2.03s  ping on a dead port returned False
[OK  ] dsh_executor             5.50s  exit=0 file=True content=True error=-
[OK  ] machine_checks           0.00s  health.txt=PASS; CONNECTION-OK=PASS
[OK  ] ollama_verdict           1.31s  verdict=pass confidence=0.99
[OK  ] activity_ledger          0.00s  1 fresh judge event(s)
[OK  ] panel_live               0.73s  panel served /api/live in 0.73s with 1 fresh event(s)

نتیجه: سالم — کل زنجیره کار می‌کند.
```

### ۳٫۵. مسیر شکست و بازیابی

با خاموش‌کردن Ollama:

```text
panel: 0.03s  up=False  probe_age=0.9  error_label="1 خطا از 6 chat"
health: [FAIL] ollama_ready — Ollama unreachable at 127.0.0.1:11434
loop:   "داور در دسترس نیست ... مرحله بدون بازبینی ماند و تلاش مصرف نشد."
status: w1  بدون بازبینی  attempts=0
```

بعد از `guard --once --model qwen3:4b`:

```text
loop:   داور: pass (0.99)  →  قبول
status: w1  قبول  attempts=1
```

### ۳٫۶. نگهبان

- توقف دستی Ollama → guard در کمتر از ۳۰ ثانیه آن را برگرداند (`ollama is back and ready`).
- `guard --pause` → Ollama خاموش ماند.
- `guard --resume` → دوباره بالا آمد.

### ۳٫۷. ناظر خودکار

```text
[watch] watch-smoke: ticking w1 (pending) fp=2109c60892faf7a3ad02
[watch] one pass done (watch-smoke:w1)
```

نتیجه: `w1` با حکم `pass` قبول شد و فقط یک‌بار tick خورد.

تست ناظر **در حال اجرا** (بدون دستور دستی): یک پروژهٔ جدید ساخته شد و
`watch` پس‌زمینه خودش آن را دید و داوری کرد:

```text
[watch] watch-live: ticking l1 (pending) fp=0d2cd1be22a2ebb6cb97
status: l1  قبول  attempts=1 verdict=pass
```

---

## ۴. آنچه عمداً تغییر نکرد / باقی است

- **DSH ↔ Ollama اتصال مستقیم نیست.** DSH هنوز Ollama را به‌عنوان provider نمی‌شناسد؛
  پل، سوپروایزر است. این یک محدودیت معماری است، نه باگ این اصلاح.
- **۴۰۳های `/auth-api/v0/users/current` و notifications** مربوط به لایهٔ حساب/اعلان DSH
  هستند، نه مسیر مدل و نه Ollama. model listing و مصرف توکن سالم است.
- **داور ۸b** نصب است ولی برای ۶GB VRAM پیش‌فرض نیست؛ `qwen3:4b` انتخاب روزمره است.
- **پروژه‌های قدیمی** همه `done` هستند؛ برای دیدن فعالیت، یک پروژهٔ جدید یا مرحلهٔ باز
  بساز و `watch`/`loop` را اجرا کن.
- **`boot` با `kill_hosts` در این تست اجرا نشد** تا میزبان فعال DSH (همین نشست) کشته
  نشود. اجزای boot (guard، watch، panel) جداگانه اجرا و تست شدند؛ برای اجرای امن
  کنار DSH فعلی از `boot --no-kill` استفاده کن.

---

## ۵. اجرای روزمره

```powershell
python -m supervisor health --model qwen3:4b     # تست سلامت (۰ = سالم)
python -m supervisor watch --interval 15         # ناظر خودکار
python -m supervisor guard --pause               # اگر می‌خواهی اولاما خاموش بماند
python -m supervisor boot --no-kill              # راه‌اندازی کامل بدون بستن DSH فعلی
```
