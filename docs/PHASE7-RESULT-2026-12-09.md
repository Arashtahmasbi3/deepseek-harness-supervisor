# گزارش فاز هفت — موتور جامع تست و تضمین کیفیت

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ TestOrchestrator با پروفایل پروژه، انتخاب تست بر اساس فایل/Task، Unit/Integration/API/E2E، Browser + Visual، Static/Dependency/Security، Performance گیت‌شده، Regression و گزارش بازتولیدپذیر.

---

## ۰. جریان

```text
Task + changed files
        │
        ▼
Test Profile (python/web/api/pytest/node/generic)
        │
        ▼
Selection:
  CSS → ui/visual/browser
  API → api/contract/integration
  Auth → security/authz
  DB → migration/data
  Payment → payment/idempotency/security
  any code → unit + static + dependency
  revision → unit + integration (regression)
        │
        ▼
Run suites ──► evidence (logs, screenshots, video, console/network)
        │
        ▼
summary.ok ──► Reviewer/Correction
        │
        ▼
state/test-runs/<run>/report.json + report.md
```

---

## ۱. TestOrchestrator

**`supervisor/test_orchestrator.py`**

- `TestOrchestrator(project, step)`.
- `select(files=..., regression=True)`:
  - پروفایل را از `tests.profile` یا auto-detect انتخاب می‌کند.
  - `affected_suites` بر اساس فایل‌های تغییرکرده و `step.required_tests`.
- `run(files=..., regression=True, suites=...)`:
  - اجرای commandها با timeout، `cwd=workspace`، `{PY}`، `PYTHONDONTWRITEBYTECODE=1`.
  - خروجی هر suite + log جدا.
  - مرور نتایج: `pass/fail/error/skip/baseline-created`.
  - `required_failed` → `ok=false`.
  - `report.json` + `report.md` در `state/test-runs/<run>/`.

### Environment برای بازتولید

```json
{
  "python": "3.10.6",
  "platform": "Windows-...",
  "cwd": "...",
  "git_head": "...",
  "git_status": "...",
  "commands": [...]
}
```

همهٔ commandها و مسیرها در گزارش هستند؛ secret/env حساس ثبت نمی‌شود.

---

## ۲. Test Profiles

**`supervisor/test_profiles.py`**

| Profile | Unit پیش‌فرض | سایر suites |
|---|---|---|
| python | `{PY} -m unittest discover -q` | static/dependency/... |
| pytest | `{PY} -m pytest -q` | integration/api |
| web | `npm test -- --run` | browser/visual/e2e |
| api | `pytest -q` | integration/api |
| node | `npm test -- --run` | unit |
| generic | قابل تنظیم | — |

پروفایل از `tests.profile` یا خودکار از `package.json`/`pyproject.toml`/فایل‌های پروژه تشخیص داده می‌شود.

### انتخاب Task-aware

| تغییر | Suiteهای انتخاب‌شده |
|---|---|
| CSS/SCSS/UI | `ui`, `visual`, `browser` |
| API/routes/controllers | `api`, `contract`, `integration` |
| Auth/security | `authz`, `security` |
| Database/migrations | `migration`, `data` |
| Payment/billing | `payment`, `idempotency`, `security` |
| کد عمومی | `unit`, `static`, `dependency` |
| Revision/Regression | `unit`, `integration` |

`step.required_tests` هم به selection اضافه می‌شود.

---

## ۳. اجرای Suiteها

| Suite | روش |
|---|---|
| Unit | command پروفایل/config |
| Integration | command پروفایل/config |
| E2E | command config |
| API/Contract | command config |
| Browser | Playwright probe |
| UI/Visual | screenshot + baseline hash |
| Static | `tests.commands.static` |
| Dependency | `tests.commands.dependency` |
| Security | `tests.commands.security` |
| Performance/Load | فقط با `tests.allow_load=true` |
| Regression | پس از Revision، unit+integration |

Suiteهای بدون command `skip` می‌شوند؛ اگر suite الزامی باشد، `ok=false`.

---

## ۴. Browser / Visual

**`supervisor/browser_probe.js`**

- `playwright-core` از `_e2e/pw/node_modules` یا `node_modules`.
- Edge (`channel=msedge`) headless.
- ثبت:
  - screenshot (`state/test-runs/<run>/screenshots/...`)
  - video (`state/test-runs/<run>/videos/...`) در صورت نصب ffmpeg
  - console errors
  - page errors
  - request failures
  - HTTP >= 400
- Visual Regression:
  - baseline در `state/test-runs/baselines/<name>.png`
  - اولین اجرا `baseline-created`
  - اجرای بعدی hash مقایسه → `pass/fail`
- در محیط فعلی **ffmpeg نصب نیست**؛ video با پیام `video_skipped_reason` غیرفعال و screenshot/console/network ثبت می‌شود. با نصب ffmpeg ویدئو هم ثبت می‌شود.

---

## ۵. Regression و Correction

`Verifier` در `ClosedLoopCorrector` اگر `tests.enabled=true` باشد:

- `TestOrchestrator.run(files, regression=True)` را صدا می‌زند.
- نتیجه در `evidence.tests`.
- `IndependentReviewer` هر `tests.ok=false` را **fail** می‌کند.
- بنابراین Revision پس از هر اصلاح، Unit/Integration/Regression را دوباره می‌بیند.

---

## ۶. CLI

```powershell
python -m supervisor test --project <p> --step <s>
python -m supervisor test --project <p> --files "styles/main.css,api/routes.py"
python -m supervisor test --project <p> --no-regression
python -m supervisor test --project <p> --json
```

خروجی ۰ = همهٔ suiteهای الزامی pass؛ ۲ = failure/skip الزامی.

پیکربندی نمونه:

```json
"tests": {
  "enabled": true,
  "profile": "web",
  "required": ["unit"],
  "allow_load": false,
  "commands": {
    "unit": ["npm test -- --run"],
    "integration": ["npm run test:integration"],
    "api": ["npm run test:api"],
    "static": ["npm run lint"],
    "security": ["npm audit --audit-level=high"]
  },
  "browser": {
    "url": "http://127.0.0.1:3000",
    "name": "home",
    "video": true,
    "wait_ms": 200
  }
}
```

---

## ۷. آزمون‌ها

`tests/test_orchestrator.py` (۶ تست):

- تشخیص profile پایتون
- selection برای API/Auth/CSS/Payment/DB/Regression
- suite پاس + گزارش JSON/MD + environment
- failure واقعی + log evidence
- skip suite الزامی → ok=false
- Browser اختیاری: screenshot، baseline visual، اجرای دوم pass

```text
Ran 166 tests in 35.8s
OK
```

۱۱ تست فاز ۴ + ۱۵ فاز ۵ + ۷ فاز ۶ + ۶ فاز ۷ + ۱۲۷ قبلی = **۱۶۶**.

Health: ۹/۹ `OK` — DSH/داوری/پنل سالم.

---

## ۸. انطباق با چک‌لیست

| بند | وضعیت |
|---|---|
| TestOrchestrator | ✅ |
| Test Profile برای نوع پروژه | ✅ |
| انتخاب خودکار متناسب با Task | ✅ |
| Unit | ✅ |
| Integration | ✅ |
| E2E | ✅ (command) |
| API | ✅ (command) |
| Browser Playwright | ✅ probe |
| UI/Visual Regression | ✅ screenshot/baseline |
| Screenshot/Video | ✅ screenshot؛ video با ffmpeg |
| Console/Network Error | ✅ |
| Static Analysis | ✅ command |
| Dependency Test | ✅ command |
| Security Test مجاز | ✅ command |
| Performance/Load در محیط مناسب | ✅ `allow_load` gate + command |
| Regression پس از Revision | ✅ Verifier |
| Test Evidence | ✅ logs/report/baseline |
| گزارش نهایی قابل بازتولید | ✅ report.json/md + env/commands |

---

## ۹. محدودیت‌ها

1. E2E/API/Integration/Browser باید command/URL واقعی داشته باشند؛ در غیر این صورت `skip` با دلیل ثبت می‌شود.
2. Playwright از `_e2e/pw` محلی استفاده می‌کند؛ در CI بدون آن skip می‌شود و dependency اضافه‌ای به requirements تحمیل نشده.
3. video بدون ffmpeg ثبت نمی‌شود؛ جایگزین آن screenshot + console/network است.
4. Visual Regression مقایسهٔ hash بایت است، نه perceptual diff؛ برای UI نهایی می‌توان pixel diff اضافه کرد.
5. Performance/Load فقط با `allow_load=true` و command معتبر اجرا می‌شود (جلوگیری از فشار ناخواسته).
6. پروفایل‌های auto-detect ساده‌اند (package.json/pyproject/پسوند)؛ پروفایل دقیق را می‌توان با `tests.profile`/commands داد.
7. فایل‌های temp/test-runs در git نیستند.

---

## ۱۰. فایل‌ها

| فایل | نقش |
|---|---|
| `supervisor/test_profiles.py` | profile detection، change rules، selection |
| `supervisor/test_orchestrator.py` | اجرای suiteها، evidence، browser/visual |
| `supervisor/browser_probe.js` | Playwright screenshot/video/console/network |
| `supervisor/__main__.py` | `test` command |
| `supervisor/correction.py` | اتصال TestOrchestrator به Verifier/Reviewer |
| `tests/test_orchestrator.py` | ۶ تست |

---

## ۱۱. جمع‌بندی

کیفیت از یک check ساده به یک موتور مستقل تبدیل شد: پروفایل پروژه + انتخاب
Task-aware + suiteهای متنوع + Browser/Visual evidence + Regression پس از هر
Revision + گزارش قابل بازتولید. اکنون Planner/Corrector می‌توانند بر اساس
نوع تغییر، مجموعهٔ تست درست را مطالبه کنند — نه یک تست یکسان برای همه.
