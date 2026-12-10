# سازگاری SDK رسمی DSH — فاز پنج

**تاریخ بررسی:** ۲۰۲۶-۱۲-۰۹  
**نسخهٔ نصب‌شده:** `@deepseek-ai/dsh` **0.2.2-rc.5**  
**Profile:** `desktop` (Desktop app) — برای پروتکل SDK از `dsh --profile sdk` استفاده شد.

---

## ۱. SDK رسمی چیست و چه چیزی نصب است؟

بررسی manifest نصب:

- `DSH_INSTALL_DIR/package.json` → `@deepseek-ai/dsh`, version `0.2.2-rc.5`
- `dsh --version` → `0.2.2-rc.5`
- `dsh --profile sdk --help` → «Serve DeepSeek Harness SDK clients over stdio JSON-RPC.» (موفق)

بسته‌های رسمی مرتبط در همان نصب:

| بسته | نسخه | نقش |
|---|---|---|
| `@deepseek-ai/dsh-sdk-protocol` | 0.2.2-rc.5 | transport + named wire types |
| `@deepseek-ai/dsh-sdk-jsonrpc-server` | 0.2.2-rc.5 | stdio JSON-RPC server |
| `@deepseek-ai/dsh-sdk-app` | 0.2.2-rc.5 | `dsh --profile sdk` bundle |
| `@deepseek-ai/dsh-base` | 0.2.2-rc.5 | agent/model/tools/persistence |

**SDK پایتون جداگانه‌ای در این نصب وجود ندارد.** پروتکل رسمی، newline-delimited JSON-RPC 2.0 است و مستندات آن در
`@deepseek-ai/dsh-sdk-protocol/README.md` و `dsh-sdk-jsonrpc-server/README.md` آمده است.
`DSHAdapter` این wire را با کتابخانهٔ استاندارد Python پیاده می‌کند؛ وابستگی به SDK پایتون شخص ثالث ندارد.

---

## ۲. قرارداد wire که Adapter استفاده می‌کند

- Transport: یک JSON-RPC 2.0 در هر خط روی stdio.
- Handshake: `initialize` با:
  - `cwd`
  - `provider: "deepseek-official"`
  - `model: "deepseek-flash"`
  - `approvalRequests: false`
- پاسخ: `serverInfo.name = "deepseek-harness-sdk-runtime"`, `serverInfo.version = "0.0.1"`.
- ارسال: `session/query` با `{sessionId, contentBlocks:[{type:"text",text:...}]}`.
- رویدادها:
  - `session.status` → `running` / `idle`
  - `session.event` → `assistant/message`, `tool/call`, `turn/end`, usage
- نتیجه: آخرین `assistant/message`، usage، و `session.status=idle`.
- `session/resume` برای بازیابی Session ذخیره‌شده.
- `shutdown` برای بستن runtime.

---

## ۳. محدودیت‌های رسمی (مهم)

مطابق README همان نسخه:

1. **هیچ متد cancel برای prompt یا close برای session نیست.** تنها راه توقف، بستن/کشتن process است. `DSHAdapter.cancel()` دقیقاً همین کار را می‌کند و `capabilities.cancel = "process"` را گزارش می‌کند.
2. **هیچ نتیجهٔ per-prompt نیست.** `session/query` فقط `messageId` برای صف‌شدن می‌دهد؛ نتیجهٔ نهایی از رویدادهای `assistant/message` و `session.status=idle` استخراج می‌شود.
3. **`session/prompt` ممکن است در حین اجرا صف شود**، اما نتیجه/زمان‌بندی آن سمت کلاینت است. لایه، revision/sequence و correlation را خودش نگه می‌دارد.
4. **No protocol version negotiation**: `serverInfo.version` ثابت `0.0.1` است و کلاینت آن را اعتبارسنجی نمی‌کند. Adapter نسخهٔ نصب CLI را جدا گزارش می‌کند.
5. **Approvals/Questions**: با `approvalRequests:false` و بدون `userQuestions`، درخواست‌های approval پاسخ «rejected» و سؤال‌ها «cancelled» می‌گیرند. Adapter هیچ تأیید خودکاری نمی‌دهد.
6. **stdout مخصوص پروتکل است**؛ لاگ‌ها روی stderr هستند.

این محدودیت‌ها در `DSHAdapter.capabilities()`/`limits()` قابل discovery هستند.

---

## ۴. آزمون واقعی روی همین نصب

### ۴٫۱. initialize

```text
initialize → {"serverInfo":{"name":"deepseek-harness-sdk-runtime","version":"0.0.1"}}
```

### ۴٫۲. task + follow-up روی همان Session

```text
session-41950cc411d5420f
revision 1: "Reply with exactly PHASE5-OK"  → final "PHASE5-OK"   usage total 9418
revision 2: "Reply with exactly PHASE5-TWO" → final "PHASE5-TWO"  usage total 9440
```

- همان `session_id`، همان `task_id`، `revision` 1→2، `sequence` 1→2.
- این همان معیار پذیرش «ارسال پیام جدید به Session فعال» است.

### ۴٫۳. CLI

```text
python -m supervisor agent --project healthcheck --dispatch "Reply with exactly CLI-P5..."
```

نتیجه: Session `session-2a6682be54324587`، `last_final=CLI-P5`، صف شامل
`task.assign/processed`، `task.result/processed`، `task.ack/acked`.

---

## ۵. سیاست سازگاری

- Adapter برای `0.2.2-rc.5` تست شده است؛ `sdk_compatible=true` فقط برای همین نسخه.
- نسخهٔ دیگر: `sdk_available` بر اساس وجود profile/help بررسی می‌شود؛
  `sdk_compatible=false` گزارش می‌شود و استفاده نیازمند آزمون دستی است.
- اگر profile `sdk` در نصب نباشد، `HeadlessAdapter` به‌عنوان fallback با
  capabilityهای محدود (`streaming=false`, `cancel=false`) انتخاب می‌شود.
- تغییرات آیندهٔ SDK باید در `agent_adapters.py` و همین سند به‌روزرسانی شوند.
