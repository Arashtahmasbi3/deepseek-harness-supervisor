# اصلاحات سورس — ۵ باگ E2E (DeepSeek Harness 0.2.2-rc.5)

این سند اصلاح دقیق هر ۵ باگ را با **مسیر فایل + شماره خط + کد قبل/بعد** ارائه می‌دهد. این تغییرات باید در **سورس‌کد DSH** اعمال و سپس build شوند؛ روی برنامهٔ بسته‌بندی‌شده (`app.asar`) قابل اعمال نیستند.

> **مهم:** این فایل‌ها داخل `app.asar` (محصول نصب‌شده) هستند. برای اعمال واقعی، این اصلاحات باید روی clone سورس `deepseek-harness` (یا فایل‌های `src/` متناظر) اعمال شده و پکیج‌ها بازسازی شوند.

---

## فهرست

| # | باگ | فایل(ها) | ماهیت |
|---|---|---|---|
| 1 | فارسی/RTL | `dsh-client-locale/src/**` | افزودن locale فارسی + جهت RTL |
| 2 | لاگ خطای «account read failed» | `dsh-client-ui-settings-account/src/client/index.ts` | تنزل سطح error→warn |
| 3 | ۴۰۴ مسیر ناشناخته | `dsh-host-frontend-static/src/index.ts` | SPA fallback |
| 4 | ARIA تب‌های تنظیمات | `dsh-client-ui-settings-general/src/client/SettingsRoot.tsx` | افزودن tablist/tab/aria-selected |
| 5 | موجودی «0E-16» | `dsh-deepseek-account/src/details.ts` | نرمال‌سازی decimal |

---

## باگ ۱ — زبان فارسی + راست‌چین (RTL)

معماری locale از قبل «language-pack» را پشتیبانی می‌کند (`addLanguage` + `register` با fallback به انگلیسی). فقط باید فارسی به مجموعهٔ shipped اضافه شود و جهت `dir` روی `<html>` ست شود.

### 1a) فایل جدید: `dsh-client-locale/src/locales/fa.ts`

```ts
import type { CommonKey } from './zh.ts'

/** fa base dictionary for the common namespace; falls back to en for every other namespace. */
export const fa = {
  'ok': 'تأیید',
  'cancel': 'انصراف',
  'close': 'بستن',
  'copy': 'کپی',
  'copied': 'کپی شد',
  'codeBlock.title': 'بلوک کد',
  'codeBlock.wrap': 'شکستن خطوط',
  'codeBlock.unwrap': 'بدون شکستن خطوط',
  'copy.failed': 'کپی ناموفق بود',
  'copy.value': 'کپی مقدار',
  'copy.json': 'کپی JSON',
  'copy.path': 'کپی مسیر خصوصیت',
  'copy.prettyJson': 'کپی JSON زیبا',
  'copy.compactJson': 'کپی JSON فشرده',
  'copy.optionsHint': '{action}؛ برای گزینه‌های کپی راست‌کلیک کنید',
  'retry': 'تلاش مجدد',
  'loading': 'در حال بارگذاری…',
  'load.failed': 'بارگذاری ناموفق بود',
  'submit': 'ارسال',
  'submitting': 'در حال ارسال…',
  'next': 'بعدی',
  'previous': 'قبلی',
  'skip': 'رد کردن',
  'delete': 'حذف',
  'edit': 'ویرایش',
  'save': 'ذخیره',
  'search': 'جستجو',
  'more': 'بیشتر',
  'collapse': 'جمع کردن',
  'expand': 'باز کردن',
  'back': 'بازگشت',
  'brand.localBuild': 'DSH نسخهٔ محلی',
  'workspace.defaultName': 'فضای کاری پیش‌فرض',
  'unknown': 'ناشناخته',
  'none': 'هیچ',
  'truncated': 'کوتاه‌شده',
  'json.label': 'JSON',
  'markdown.footnotes': 'پانوشت‌ها',
  'markdown.truncatedCharacters': '… کوتاه‌شده در {total} نویسه',
  'number.thousand': '{value}K',
  'number.million': '{value}M',
} satisfies Record<CommonKey, string>
```

### 1b) `dsh-client-locale/src/locales/index.ts` — افزودن export

```diff
 export { ru } from './ru.ts'
 export { pt } from './pt.ts'
+export { fa } from './fa.ts'
```

### 1c) `dsh-client-locale/src/locales/settings.ts` — دیکشنری فارسی ردیف Language

```diff
 export const pt = {
   'language.title': 'Idioma',
 } satisfies Record<keyof typeof en, string>
+
+/** Persian dictionary, checked against the English keys. */
+export const fa = {
+  'language.title': 'زبان',
+} satisfies Record<keyof typeof en, string>
```

### 1d) `dsh-client-locale/src/client/index.ts` — ثبت زبان + جهت RTL

افزودن import:

```diff
-import { en, ja, es, fr, de, ru, pt, zh, type CommonKey } from '../locales/index.ts'
+import { en, ja, es, fr, de, ru, pt, fa, zh, type CommonKey } from '../locales/index.ts'
 import {
   en as settingsEn, ja as settingsJa, es as settingsEs, fr as settingsFr,
-  de as settingsDe, ru as settingsRu, pt as settingsPt, zh as settingsZh, type SettingsLocaleKey,
+  de as settingsDe, ru as settingsRu, pt as settingsPt, fa as settingsFa, zh as settingsZh, type SettingsLocaleKey,
 } from '../locales/settings.ts'
```

افزودن جهت RTL در `syncDocumentLanguage`:

```diff
 function syncDocumentLanguage(snapshot: LocaleSnapshot): void {
   // Non-browser runs (node boots of the client tree) have no document.
   if (typeof document === 'undefined') return
   const language = snapshot.active === 'zh' ? 'zh-CN' : snapshot.active
   if (document.documentElement.lang !== language) document.documentElement.lang = language
+  const dir = RTL_LOCALES.has(language.split('-')[0].toLowerCase()) ? 'rtl' : 'ltr'
+  if (document.documentElement.dir !== dir) document.documentElement.dir = dir
 }
```

و ثابت `RTL_LOCALES` (نزدیک `FALLBACK_LOCALE`):

```diff
 export const FALLBACK_LOCALE: BuiltInLocaleId = 'en'
+
+/** Primary subtags whose script is read right-to-left. */
+const RTL_LOCALES: ReadonlySet<string> = new Set(['ar', 'fa', 'he', 'ur'])
```

ثبت زبان فارسی و دیکشنری‌ها در `apply`:

```diff
-  for (const [id, label] of [['ja', '日本語'], ['es', 'Español'], ['fr', 'Français'], ['de', 'Deutsch'], ['ru', 'Русский'], ['pt', 'Português']] as const) {
+  for (const [id, label] of [['ja', '日本語'], ['es', 'Español'], ['fr', 'Français'], ['de', 'Deutsch'], ['ru', 'Русский'], ['pt', 'Português'], ['fa', 'فارسی']] as const) {
     ctx.effect(() => locale.addLanguage({ id, label, fallback: 'en' }), `locale: ${id} language`)
   }
-  ctx.effect(() => locale.register(COMMON_NS, { zh, en, ja, es, fr, de, ru, pt }), 'locale: common dictionaries')
-  ctx.effect(() => locale.register(SETTINGS_NS, { zh: settingsZh, en: settingsEn, ja: settingsJa, es: settingsEs, fr: settingsFr, de: settingsDe, ru: settingsRu, pt: settingsPt }), 'locale: settings dictionaries')
+  ctx.effect(() => locale.register(COMMON_NS, { zh, en, ja, es, fr, de, ru, pt, fa }), 'locale: common dictionaries')
+  ctx.effect(() => locale.register(SETTINGS_NS, { zh: settingsZh, en: settingsEn, ja: settingsJa, es: settingsEs, fr: settingsFr, de: settingsDe, ru: settingsRu, pt: settingsPt, fa: settingsFa }), 'locale: settings dictionaries')
```

> **نکته:** namespaceهای سایر featureها (چت، نشست و …) با زنجیرهٔ fallback به انگلیسی برمی‌گردند؛ برای ترجمهٔ کامل همهٔ پکیج‌ها، به ازای هر پکیج یک دیکشنری `fa` اضافه کنید (الگوی فعلی `ja/es/fr/...` در هر پکیج). حداقلِ این اصلاح، فارسی را به‌عنوان زبان انتخابی + جهت RTL فعال می‌کند.

---

## باگ ۲ — تنزل سطح لاگ «account read failed»

**فایل:** `dsh-client-ui-settings-account/src/client/index.ts` — خط ۷۷

`status: "failed"` یک خروجیِ مدیریت‌شده است (UI پیام «Account details are not available yet.» را نشان می‌دهد)، نه یک crash. لاگ باید `warn` باشد نه `error`.

```diff
       let value: AccountDetails[K] | null
       try { value = await query() }
       catch { value = { status: 'failed' } }
-      if (value?.status === 'failed') console.error('[deepseek-account] account read failed', { field })
+      // A failed read is a handled UI state (details not available), not a crash.
+      if (value?.status === 'failed') console.warn('[deepseek-account] account read failed', { field })
```

---

## باگ ۳ — SPA fallback برای مسیر ناشناخته

**فایل:** `dsh-host-frontend-static/src/index.ts` — تابع `serveStatic` (خطوط ۱۱۸–۱۲۳)

وقتی مسیر با هیچ فایلی منطبق نشود (ENOENT)، اگر مسیر **بدون پسوند** باشد (یک route کلاینت)، باید `index.html` سرو شود نه ۴۰۴ خام.

```diff
   } catch (error) {
     // Only absent or non-file targets are 404; other filesystem failures reach
     // the caller, which the webserver answers with 400 over HTTP.
     if (!STATIC_MISS_CODES.has((error as NodeJS.ErrnoException).code)) throw error
-    return new Response(null, { status: 404 })
+    // SPA history fallback: an extensionless path naming no file is a client
+    // route — serve the index so the app shell can resolve it.
+    if (extname(new URL(request.url).pathname) === '') {
+      const refusal = authorizeIndex()
+      if (refusal !== undefined) return refusal
+      body = renderIndex(await readFile(distIndex, 'utf8'))
+      headers = { 'content-type': HTML_MIME }
+    } else {
+      return new Response(null, { status: 404 })
+    }
   }
```

(`extname`، `readFile`، `renderIndex`، `authorizeIndex` همگی در همین فایل موجودند؛ `body` و `headers` پیش از `try` با `let` اعلام شده‌اند.)

---

## باگ ۴ — معناشناسی ARIA تب در ناوبری تنظیمات

**فایل:** `dsh-client-ui-settings-general/src/client/SettingsRoot.tsx` — خطوط ۷۹–۱۱۰

ناوبری فعلاً `<button>`های ساده با `aria-current` (نادرست برای تب) است. باید الگوی WAI-ARIA Tabs اعمال شود.

```diff
-        <nav className={css.nav}>
+        <nav className={css.nav} role="tablist" aria-label="Settings">
           <div className={css.navList}>
             {rows.map(row => (
               <button
                 key={row.id}
                 type="button"
+                role="tab"
+                id={`settings-tab-${row.id}`}
                 className={clsx(css.navCell, row.id === active && css.active)}
-                aria-current={row.id === active ? 'true' : undefined}
+                aria-selected={row.id === active}
+                aria-controls="settings-tabpanel"
                 data-modal-autofocus={row.id === active ? '' : undefined}
                 onFocus={(event) => { event.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }}
                 onClick={() => { onSelect(row.id) }}
               >
```

و پنل محتوا:

```diff
-        <div className={css.options}>
+        <div className={css.options} role="tabpanel" id="settings-tabpanel"
+          tabIndex={0} aria-labelledby={active !== undefined ? `settings-tab-${active}` : undefined}>
           {active !== undefined && renderSlot('settings.section', { close: onClose }, { only: active })}
         </div>
```

> اختیاری (برای انطباق کامل WAI-ARIA): پشتیبانی از کلیدهای جهت‌نما (↑/↓) برای جابه‌جایی بین تب‌ها و مدیریت `tabindex="-1"` روی تب‌های غیرفعال.

---

## باگ ۵ — نرمال‌سازی decimal موجودی

**فایل:** `dsh-deepseek-account/src/details.ts` — خطوط ۱۱–۱۶

موجودی به‌صورت رشتهٔ نماد علمی (`"0E-16"`) از Platform می‌آید. یک `transform` آن را به شکل عددی عادی (`"0"`) برمی‌گرداند.

```diff
 // balance and amount arrive as strings that Platform's Web client passes to big.js, whose decimal
 // grammar also accepts an omitted integer or fraction part and a decimal exponent (0E-16, 1e+3).
 const decimal = /^-?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i
+/** Rewrite an exponent-form decimal (0E-16, 1e+3) to plain positional text. */
+function normalizeDecimal(input: string): string {
+  if (!/[eE]/.test(input)) return input
+  const value = Number(input)
+  if (!Number.isFinite(value)) return input
+  if (value === 0) return '0'
+  return value.toString()
+}
 const wallet = z.object({
-  currency: z.enum(['CNY', 'USD']), balance: z.string().regex(decimal),
+  currency: z.enum(['CNY', 'USD']), balance: z.string().regex(decimal).transform(normalizeDecimal),
 })
```

> **نکته:** برای ارقام بسیار بزرگ که نیاز به دقت کامل اعشاری دارند، بهتر است به‌جای `Number` از یک کتابخانهٔ decimal (مثل `big.js` که در همین مسیر ذکر شده) استفاده شود؛ برای موجودی‌های عادی USD/CNY همین کفایت می‌کند.

---

## اعمال و آزمون مجدد

1. اصلاحات بالا را روی clone سورس `deepseek-harness` اعمال کنید.
2. `pnpm build` (یا بیلد پکیج‌های مربوطه) را اجرا کنید.
3. `dsh web` را اجرا و E2E زیر را بازاجرا کنید (همان سناریوهای قبلی): بارگذاری، چت، نشست‌ها، تنظیمات/تم، مسیر ۴۰۴، `getBalance`، لاگ کنسول.
4. انتظار می‌رود پس از اصلاح: فارسی در فهرست زبان ظاهر شود و متن فارسی RTL/راست‌چین شود؛ لاگ کنسول به `warn` تنزل یابد؛ مسیر ناشناخته به پوستهٔ اپ برگردد؛ ناوبری تنظیمات `tablist/tab/aria-selected` داشته باشد؛ `getBalance` مقدار `"0"` برگرداند.

> **محدودیت این محیط:** چون در این ماشین فقط بستهٔ `app.asar` (بدون سورس/خط build) در دسترس است، اصلاحات **قابل اجرا روی نمونهٔ در حال اجرا نیستند** و بازاجرای E2E روی همین نمونه، همان ۵ باگ را نشان خواهد داد. تأیید نهایی نیازمند بیلد سورس اصلاح‌شده است.
