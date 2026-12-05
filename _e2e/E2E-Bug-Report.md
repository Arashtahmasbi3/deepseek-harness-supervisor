# گزارش آزمون End-to-End (E2E) — DeepSeek Harness Web GUI

**تاریخ آزمون:** ۱۴۰۵/۰۹/۱۳ (2026-12-04)
**نسخهٔ نرم‌افزار:** DeepSeek Harness `0.2.2-rc.5`
**پروفایل/محیط آزمون:** نمونهٔ `dsh web` روی `http://127.0.0.1:6321` (اشتراک‌گذاری `DSH_HOME` با پروفایل desktop)
**مرورگر:** Google Chrome `158.0.0.0` (headless) از طریق Playwright 1.65.2
**سیستم‌عامل:** Windows NT 10.0 — ویوپورت ۱۴۴۰×۹۰۰

---

## ۱) خلاصهٔ اجرایی

آزمون E2E روی جریان‌های اصلی رابط کاربری وب دیپ‌سیک هارنس انجام شد: بارگذاری اولیه، مدیریت نشست‌ها (ایجاد/جستجو/تغییر نام/فورک/بایگانی/کپی شناسه)، جریان چت (ارسال پیام، دریافت پاسخ، حالت busy)، تنظیمات (حساب/عمومی/مدل‌ها/پلاگین‌ها)، تم، انتخاب مدل، انتخاب workspace، پنل پلاگین‌ها، پنل Automation tasks، سایدبار راست، پیوست فایل و مسیرهای خطا.

نتیجهٔ کلی: **برنامه پایدار و کارآمد است** — هیچ خطای صفحه (page error) و هیچ درخواست شکست‌خورده‌ای در جریان عادی مشاهده نشد؛ جریان چت به‌صورت end-to-end (از ارسال پیام تا دریافت پاسخ استریمی) با موفقیت کار کرد. **۵ نقص** شناسایی شد که همگی در سطح Low تا Medium هستند و عمدتاً به حوزهٔ بین‌المللی‌سازی (فارسی/RTL)، مشاهده‌پذیری (لاگ خطای غیرضروری)، مسیریابی و دسترس‌پذیری مربوط می‌شوند.

---

## ۲) جدول خلاصهٔ باگ‌ها

| Bug ID | Title | Category | Severity | Priority |
|---|---|---|---|---|
| DSH-E2E-001 | عدم وجود زبان فارسی و نمایش چپ‌به‌راست (LTR) متن فارسی | Localization / i18n / RTL | Medium | Medium |
| DSH-E2E-002 | ثبت خطای کنسول «account read failed» برای حالتی که UI آن را مدیریت می‌کند | Logging / Account / Observability | Low | Low |
| DSH-E2E-003 | مسیر ناشناخته صفحهٔ ۴۰۴ خام مرورگر را نشان می‌دهد | Routing / UX | Low | Low |
| DSH-E2E-004 | ناوبری تنظیمات فاقد معناشناسی ARIA تب است | Accessibility | Low | Low |
| DSH-E2E-005 | API موجودی حساب، موجودی را به‌صورت نماد علمی «0E-16» برمی‌گرداند | API / Data quality | Trivial | Low |

---

## ۳) جزئیات کامل باگ‌ها

### 🐞 DSH-E2E-001 — عدم وجود زبان فارسی و نمایش LTR متن فارسی

| فیلد | توضیح |
|---|---|
| **Bug ID** | DSH-E2E-001 |
| **Title** | زبان فارسی (فارسی) در فهرست زبان‌ها وجود ندارد و متن فارسی به‌صورت چپ‌به‌راست (LTR) و چپ‌چین نمایش داده می‌شود |
| **Category** | Localization / i18n / RTL |
| **Severity** | Medium |
| **Priority** | Medium |
| **Environment** | DeepSeek Harness Web 0.2.2-rc.5 (web profile)، Chrome 158 headless، Windows 10، ویوپورت ۱۴۴۰×۹۰۰ |
| **Preconditions** | ورود موفق به برنامه؛ باز بودن یک نشست چت |
| **Steps to Reproduce** | ۱) تنظیمات را باز کنید (Account menu → Settings). ۲) به تب General بروید. ۳) روی فیلد «Language» کلیک کنید و فهرست زبان‌ها را ببینید. ۴) در کادر چت یک متن فارسی (مثلاً «سلام دنیا») تایپ و ارسال کنید. ۵) جهت و تراز متن را در حباب پیام بررسی کنید. |
| **Expected Result** | وجود گزینهٔ «فارسی» در فهرست زبان‌ها؛ نمایش راست‌به‌چپ (RTL) و راست‌چین برای متن فارسی. |
| **Actual Result** | فهرست زبان‌ها فقط شامل ۸ زبان است: `中文، English، 日本語، Español، Français، Deutsch، Русский، Português` — فارسی وجود ندارد. متن فارسی «سلام دنیا» با `direction: ltr` و `text-align: start` (چپ‌چین) رندر می‌شود. |
| **Evidence** | اسکرین‌شات‌ها: `_e2e/shots/language.png`، `_e2e/shots/10-persian.png`. بازرسی DOM: عنصر حاوی «سلام دنیا» مقادیر `{dir: "ltr", textAlign: "start"}` را برگرداند. |
| **Root Cause** | کاتالوگ locale برنامه فاقد کد `fa` است و هیچ منطق `dir="rtl"` برای محتوای راست‌به‌چپ اعمال نشده است. |
| **Suggested Fix** | افزودن locale فارسی (fa) به `dsh-client-locale` و اعمال خودکار `direction: rtl`/کلاس RTL برای متن‌های فارسی/عربی. |
| **Retest Status** | Not Retested (در انتظار اصلاح) |

---

### 🐞 DSH-E2E-002 — خطای کنسول «account read failed» برای حالت مدیریت‌شده

| فیلد | توضیح |
|---|---|
| **Bug ID** | DSH-E2E-002 |
| **Title** | در هر بارگذاری صفحه، خطای `[deepseek-account] account read failed {field: profile}` در کنسول ثبت می‌شود، در حالی که UI وضعیت را به‌درستی مدیریت می‌کند |
| **Category** | Logging / Account / Observability |
| **Severity** | Low |
| **Priority** | Low |
| **Environment** | DeepSeek Harness Web 0.2.2-rc.5 (web profile)، Chrome 158 headless، Windows 10 |
| **Preconditions** | حساب DeepSeek وارد شده است ولی دادهٔ profile هنوز تدارک (provision) نشده است؛ `api/account/getProfile` پاسخ `{"status":"failed"}` می‌دهد. |
| **Steps to Reproduce** | ۱) برنامه را باز کنید. ۲) DevTools → Console را باز کنید. ۳) صفحه را دوباره بارگذاری (Reload) کنید. |
| **Expected Result** | برای حالتی که UI آن را عادی تلقی می‌کند («Account details are not available yet.»)، نباید لاگ با سطح error صادر شود. |
| **Actual Result** | خطای `[deepseek-account] account read failed {field: profile}` با سطح error در کنسول ثبت می‌شود؛ در همان حال UI پیام‌های «Signed in to DeepSeek» و «Account details are not available yet.» را نشان می‌دهد و موجودی را `$0.00` نمایش می‌دهد. |
| **Evidence** | لاگ کنسول (capture شده در probe1/e2e): `[error] [deepseek-account] account read failed {field: profile}`. پاسخ API: `{"type":"server-response",...,"result":{"ok":true,"value":{"status":"failed"}}}`. اسکرین‌شات `_e2e/shots/settings-dialog.png`. |
| **Root Cause** | کلاینت، وضعیت `status: "failed"` (ناشی از عدم تدارک profile، نه خطای واقعی) را با `console.error` گزارش می‌کند. |
| **Suggested Fix** | تمایز بین «عدم دسترسی/تدارک‌نشده» و «خطای واقعی»؛ ثبت با سطح info/warn برای حالت عادی و error فقط برای شکست واقعی. |
| **Retest Status** | Not Retested (در انتظار اصلاح) |

---

### 🐞 DSH-E2E-003 — مسیر ناشناخته → صفحهٔ ۴۰۴ خام مرورگر

| فیلد | توضیح |
|---|---|
| **Bug ID** | DSH-E2E-003 |
| **Title** | ورود به یک مسیر (route) ناشناخته به‌جای صفحهٔ ۴۰۴ داخل اپ، صفحهٔ خطای خام مرورگر را نشان می‌دهد |
| **Category** | Routing / UX |
| **Severity** | Low |
| **Priority** | Low |
| **Environment** | DeepSeek Harness Web 0.2.2-rc.5 (web profile)، Chrome 158 headless، Windows 10 |
| **Preconditions** | نشست فعال و توکن معتبر |
| **Steps to Reproduce** | ۱) در همان تب، به `http://127.0.0.1:6321/nonexistent-route-xyz` بروید. |
| **Expected Result** | نمایش صفحهٔ ۴۰۴ اپلیکیشن یا بازگشت به صفحهٔ اصلی (SPA catch-all route). |
| **Actual Result** | صفحهٔ استاندارد مرورگر نمایش داده می‌شود: «This 127.0.0.1 page can’t be found … HTTP ERROR 404» (خروج از پوستهٔ اپ). |
| **Evidence** | متن صفحه: `"This 127.0.0.1 page can’t be found ... HTTP ERROR 404 Reload"`. درخواست شکست‌خورده: `GET /nonexistent-route-xyz -> net::ERR_HTTP_RESPONSE_CODE_FAILURE`. |
| **Root Cause** | سرور برای مسیرهای ناشناخته فایل `index.html` را برنمی‌گرداند و fallback کلاینت برای مسیرهای ناشناخته تعریف نشده است. |
| **Suggested Fix** | افزودن fallback به `index.html` برای مسیرهای SPA یا افزودن route ۴۰۴ در روتر کلاینت. |
| **Retest Status** | Not Retested (در انتظار اصلاح) |

---

### 🐞 DSH-E2E-004 — ناوبری تنظیمات فاقد معناشناسی ARIA تب

| فیلد | توضیح |
|---|---|
| **Bug ID** | DSH-E2E-004 |
| **Title** | ناوبری تنظیمات (Account / General / Models / Built-in plugins / Agent presets) نقش ARIA تب (tablist/tab) و `aria-selected` ندارد |
| **Category** | Accessibility |
| **Severity** | Low |
| **Priority** | Low |
| **Environment** | DeepSeek Harness Web 0.2.2-rc.5 (web profile)، Chrome 158 headless، Windows 10 |
| **Preconditions** | ورود موفق؛ باز بودن دیالوگ Settings |
| **Steps to Reproduce** | ۱) Settings را باز کنید. ۲) عناصر ناوبری سمت چپ دیالوگ را در DevTools inspect کنید. |
| **Expected Result** | استفاده از `role="tablist"` برای ظرف و `role="tab"` + `aria-selected` برای تب فعال (طبق الگوی WAI-ARIA Tabs). |
| **Actual Result** | سلول‌های ناوبری `<button>` با `role=null` هستند؛ وضعیت فعال فقط با کلاس CSS (`AnXs9G_active`) مشخص می‌شود و هیچ `aria-selected` یا `aria-controls` وجود ندارد. |
| **Evidence** | بازرسی DOM (candidates در investigate4): `{"tag":"BUTTON","role":null,"text":"Account","cls":"AnXs9G_navCell AnXs9G_active"}` و مشابه برای سایر تب‌ها. |
| **Root Cause** | کامپوننت ناوبری تنظیمات از الگوی ARIA Tabs استفاده نمی‌کند. |
| **Suggested Fix** | پیاده‌سازی `role=tablist/tab/tabpanel`، افزودن `aria-selected` و پشتیبانی از ناوبری کیبورد (Arrow keys). |
| **Retest Status** | Not Retested (در انتظار اصلاح) |

---

### 🐞 DSH-E2E-005 — موجودی حساب به‌صورت «0E-16» بازگردانده می‌شود

| فیلد | توضیح |
|---|---|
| **Bug ID** | DSH-E2E-005 |
| **Title** | API موجودی حساب، مقدار موجودی را به‌صورت رشتهٔ نماد علمی `"0E-16"` برمی‌گرداند |
| **Category** | API / Data quality |
| **Severity** | Trivial |
| **Priority** | Low |
| **Environment** | DeepSeek Harness Web 0.2.2-rc.5 (web profile)، Chrome 158 headless، Windows 10 |
| **Preconditions** | ورود موفق به حساب |
| **Steps to Reproduce** | ۱) درخواست `POST /api/account/getBalance` را ارسال کنید (یا تب Account تنظیمات را باز کنید). |
| **Expected Result** | عدد یا رشتهٔ عددی نرمال، مثلاً `0` یا `"0.00"`. |
| **Actual Result** | پاسخ شامل `"balance":"0E-16"` است (رشتهٔ نماد علمی ناشی از سریال‌سازی float). نکته: UI آن را درست به `$0.00` قالب می‌کند؛ نقص فقط در دادهٔ API است. |
| **Evidence** | پاسخ API: `{"status":"ready","value":[{"currency":"USD","balance":"0E-16"}],"bonusWallets":[{"currency":"USD","balance":"0"}]}` |
| **Root Cause** | سریال‌سازی float بدون قالب‌بندی/گرد کردن در لایهٔ backend. |
| **Suggested Fix** | بازگرداندن عدد صحیح یا رشتهٔ قالب‌بندی‌شده از سمت سرور (یا گرد کردن قبل از سریال‌سازی). |
| **Retest Status** | Not Retested (در انتظار اصلاح) |

---

## ۴) مواردی که بدون نقص کار می‌کنند (Verified OK)

- **احراز هویت:** توکن URL پس از بارگذاری به کوکی `HttpOnly` و امضا‌شده (bound به authority، انقضای ~۳۰ روز) تبدیل می‌شود؛ درخواست `/api/*` بدون توکن → `401`. امنیت صحیح است.
- **بارگذاری/بوت‌استرپ:** `200`، بدون خطای مرگبار، تزریق `__DSH_BOOT__` سالم.
- **مدیریت نشست:** ایجاد، جستجو، تغییر نام (از طریق دکمهٔ Rename)، منوی فورک/بایگانی/کپی Session ID و منوی «Open in» به‌درستی رندر می‌شوند.
- **جریان چت:** ارسال پیام → حباب کاربر → پاسخ استریمی عامل (تأیید شده با «Say exactly: OK»).
- **ارسال خالی:** دکمهٔ Send غیرفعال است (درست).
- **پیوست فایل:** بارگذاری و نمایش پیوست تأیید شد.
- **تم:** پیروی از `prefers-color-scheme`؛ گزینه‌های Appearance (Light/Dark/System) کار می‌کنند.
- **انتخاب مدل:** فهرست مدل‌ها (DeepSeek-V4.1-Flash / DeepSeek-V4-Pro) نمایش داده می‌شود.
- **پنل‌ها:** Plugins (با بازار)، Automation tasks (با empty-state)، Workspace chooser، سایدبار راست — همگی رندر می‌شوند.
- **پایداری:** صفر page error و صفر درخواست شکست‌خورده در جریان عادی (به‌جز ۴۰۴ عمدی آزمون).

---

## ۵) فهرست شواهد (Evidence Index)

**اسکرین‌شات‌ها** (پوشهٔ `_e2e/shots/`): `01-bootstrap.png`، `02-session-list.png`، `03-new-session.png`، `05-theme.png`، `06-settings.png`، `07-model.png`، `09-chat-streaming.png`، `09-chat-final.png`، `10-persian.png`، `account-menu.png`، `settings-dialog.png`، `more-panel.png`، `theme-dark.png`، `settings-general.png`، `settings-models.png`، `appearance-dark.png`، `language.png`، `session-actions.png`، `right-sidebar.png`، `plugins-panel.png`، `automation.png`، `rename-dialog.png`، `model-popover2.png`، `model-list2.png`، `file-attach.png` و ...

**نتایج ساخت‌یافته (JSON):** `_e2e/results.json`، `_e2e/results2.json`، `_e2e/results3.json`، `_e2e/results4.json`

**اسکریپت‌های آزمون:** `_e2e/e2e.cjs`، `_e2e/e2e2.cjs`، `_e2e/e2e3.cjs`، `_e2e/e2e4.cjs`، `_e2e/investigate*.cjs`

---

## ۶) یادداشت‌های تکمیلی

- آزمون روی یک نمونهٔ `dsh web` مجزا (پورت ۶۳۲۱) انجام شد که `DSH_HOME` یکسانی با پروفایل desktop دارد؛ بنابراین دادهٔ نشست‌ها مشترک است. در جریان آزمون چند نشست آزمایشی ایجاد شد (مانند «سلام دنیا» و «E2E-Renamed-Test») که در صورت تمایل قابل حذف هستند.
- اسکرین‌شات‌ها به‌عنوان شواهد ثبت شده‌اند؛ مرور بصری آن‌ها توسط مدل فعلی امکان‌پذیر نبود و بررسی نهایی تصاویر به کاربر واگذار می‌شود.
- سطح شدت‌ها با توجه به این‌که هیچ نقص عملکردی بحرانی (Crash/Data-loss) یافت نشد، در بازهٔ Low تا Medium قرار گرفتند.
