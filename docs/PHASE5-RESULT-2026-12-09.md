# گزارش فاز پنج — ارتباط دوطرفه و مدیریت Producer

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ Supervisor اکنون Task را به Producer می‌دهد، رویداد/نتیجه را با mission/task/session/revision/correlation به همان Task متصل می‌کند و پیام جدید به Session فعال می‌فرستد.

---

## ۰. تصمیم کلیدی: SDK رسمی DSH

بررسی نصب:

```text
@deepseek-ai/dsh              0.2.2-rc.5
@deepseek-ai/dsh-sdk-protocol 0.2.2-rc.5
@deepseek-ai/dsh-sdk-app      0.2.2-rc.5
dsh --profile sdk --help      OK
```

- SDK رسمی **stdio JSON-RPC 2.0** است.
- SDK پایتون جداگانه در این نصب نبود؛ Adapter با کتابخانهٔ استاندارد Python همان wire را پیاده می‌کند.
- محدودیت‌های رسمی: **cancel/close برای prompt/session وجود ندارد**، نتیجهٔ per-prompt نیست، نسخهٔ protocol مذاکره نمی‌شود.
- `DSHAdapter.cancel()` = بستن process؛ `resume()` = `session/resume`؛ این محدودیت‌ها در `capabilities()` افشا می‌شوند.

جزئیات و شواهد: [`PHASE5-SDK-COMPAT.md`](PHASE5-SDK-COMPAT.md).

---

## ۱. لایه‌ها

```text
Supervisor
   │  task.assign (mission, task, session, revision, correlation, sequence)
   ▼
AgentCommunicationLayer
   ├── SessionManager (lifecycle + revision/sequence)
   ├── MessageQueue (SQLite: outbound/inbound/ACK/retry/DLQ)
   └── ProducerAdapter
         ├── DSHAdapter      → dsh --profile sdk  (JSON-RPC)
         └── HeadlessAdapter → dsh --profile headless (fallback)
```

Supervisor هیچ import‌ای از wire types یا DSH SDK ندارد؛ فقط `AgentCommunicationLayer`.
`agent_adapters.py` تنها جایی است که جزئیات DSH را می‌شناسد.

### فایل‌ها

| فایل | نقش |
|---|---|
| `supervisor/agent_protocol.py` | schema پیام، validation، ACK، dedupe key |
| `supervisor/agent_queue.py` | صف SQLite، idempotency، retry، DLQ، timestamp |
| `supervisor/agent_session.py` | Session Manager پایدار + revision/sequence |
| `supervisor/agent_adapters.py` | `ProducerAdapter`، `DSHAdapter`، `HeadlessAdapter`، registry |
| `supervisor/agent_comm.py` | `AgentCommunicationLayer` و اتصال Task→نتیجه→ACK |
| `supervisor/__main__.py` | فرمان `agent` |

---

## ۲. قرارداد پیام

`AgentMessage`:

```json
{
  "message_id": "msg-…",
  "type": "task.assign|task.message|task.result|task.error|task.ack|task.status",
  "sender": "supervisor",
  "recipient": "producer",
  "mission_id": "m-…",
  "task_id": "t-…",
  "session_id": "session-…",
  "revision": 1,
  "correlation_id": "t-…",
  "sequence": 1,
  "payload": {},
  "created_at": "...",
  "sent_at": "...",
  "received_at": "...",
  "processed_at": "...",
  "ack_of": ""
}
```

اعتبارسنجی:

- type در enum مجاز
- sender/recipient فقط supervisor/producer
- mission/task/session/correlation/message ID بدون whitespace/slash
- revision ≥ 1، sequence ≥ 0
- payload شیء JSON و حداکثر 2MiB
- `message_id` و `dedupe_key = session:revision:sequence:type` یکتا
- ACK با `ack_of` به پیام اصلی وصل می‌شود
- پیام ناقص/نامعتبر `ProtocolError` می‌دهد و وارد صف نمی‌شود

---

## ۳. صف پایدار

`logs/agent-queue.sqlite`:

| ستون | معنی |
|---|---|
| direction | outbound / inbound |
| status | pending, sent, received, processed, acked, retry_wait, dead |
| attempts/max_attempts | retry policy |
| dedupe_key UNIQUE | idempotency |
| created/sent/received/processed | زمان‌ها |
| ack_of | اتصال ACK |
| error | خطا |

قابلیت‌ها:

- `enqueue` با `INSERT OR IGNORE` → پیام تکراری یک‌بار
- `fail` → `retry_wait` تا `max_attempts`، سپس `dead`
- `retry` → بازگرداندن از DLQ
- `dead()` → Dead Letter Queue
- restart: همان فایل SQLite؛ پیام‌های pending/retry حفظ می‌شوند
- ACK در صف ثبت می‌شود (`status=acked`)
- رکورد نتیجه inbound (`task.result`/`task.error`) و ACK

---

## ۴. Session Manager

`logs/agent-sessions.json`:

```json
{
  "session_id": "session-…",
  "mission_id": "m-…",
  "task_id": "t-…",
  "producer": "dsh",
  "status": "idle|starting|running|error|cancelled|closed",
  "revision": 2,
  "sequence": 2,
  "workspace": "...",
  "last_final": "...",
  "last_error": "",
  "last_correlation": "t-…"
}
```

- `next()` اتمیک revision/sequence می‌دهد.
- lifecycle: create/start، update، cancel، close.
- پس از restart از فایل بازخوانی می‌شود.
- `status()` وضعیت adapter (alive/initialized/last_error/tool_events) را هم برمی‌گرداند.

---

## ۵. DSHAdapter

### مسیر موفق

```text
initialize (provider=deepseek-official, model=deepseek-flash)
  → serverInfo deepseek-harness-sdk-runtime 0.0.1
session/query
  → {kind:"prompt", messageId}
session.status running
session.event assistant/message (text + usage)
session.status idle
```

### قابلیت‌ها

| capability | مقدار |
|---|---|
| streaming/events | true |
| mid_turn_prompt | true (صف پیام جدید) |
| cancel | process termination |
| resume | `session/resume` |
| session_close | false (محدودیت SDK) |
| structured_result | true |
| approval_requests | false |
| tool_status | events (`tool/call`) |

### آزمون واقعی

```text
session-41950cc411d5420f
revision 1: "PHASE5-OK"  → final "PHASE5-OK"
revision 2: "PHASE5-TWO" → final "PHASE5-TWO"
```

همان Session، همان task؛ این معیار اصلی پذیرش را پوشش می‌دهد.
CLI:

```powershell
python -m supervisor agent --project healthcheck --dispatch "Reply with exactly CLI-P5..." --producer dsh --timeout 90
```

نتیجه: `last_final=CLI-P5`، صف `task.assign/processed` + `task.result/processed` + `task.ack/acked`.

### Fallback

`HeadlessAdapter` برای ماشینی که profile `sdk` ندارد:

- `streaming=false`, `events=final-only`, `cancel=false`
- از `dsh --profile headless --json` موجود استفاده می‌کند.
- capability discovery این محدودیت را قبل از انتخاب نشان می‌دهد.

### پل Supervisor

`executor.agent_exec` همان `AgentCommunicationLayer.dispatch` را برای یک step صدا می‌زند؛
`Supervisor` با `executor.mode="agent"` مستقیماً از SDK استفاده می‌کند و `ExecResult`
شامل `session_id/producer/task_id/message_id/revision/sequence/usage` است.
تست `TestSupervisorExecutorBridge` این اتصال را پوشش می‌دهد. پیش‌فرض پروژه‌های فعلی
`dsh` headless می‌ماند تا رفتار قبلی تغییر نکند.

---

## ۶. CLI

```powershell
# انتخاب Producer و مشاهدهٔ قابلیت‌ها
python -m supervisor agent --capabilities
python -m supervisor agent --select --task-type interactive

# ارسال Task
python -m supervisor agent --project healthcheck --dispatch "..." --producer dsh --timeout 120

# پیام جدید به همان Session
python -m supervisor agent --session session-... --message "..." --timeout 120

# وضعیت/تاریخچه
python -m supervisor agent --session session-... --status
python -m supervisor agent --session session-... --history

# توقف/بازیابی
python -m supervisor agent --session session-... --cancel
python -m supervisor agent --session session-... --recover
```

`--keep` از بستن Session پس از دستور جلوگیری می‌کند.

---

## ۷. Producerهای دیگر

`ProducerAdapter` قرارداد مشترک است:

```python
capabilities() -> dict
limits() -> dict
start(session, workspace)
send(session, text, timeout, on_event)
cancel(session)
resume(session, workspace)
close(session)
status(session)
```

- `ProducerRegistry` capability discovery و انتخاب بر اساس `task_type`/`requires`/preferred.
- `CodexAdapter` یا `OpenHandsAdapter` آینده فقط همین قرارداد را پیاده می‌کند؛
  `AgentCommunicationLayer` و Supervisor تغییر نمی‌کنند.
- محدودیت‌ها/پارامترها در `limits()` و `capabilities()` هستند.
- سیاست انتخاب: taskهای `interactive/long_running/self_correcting` یا نیازمند
  streaming/events → DSH SDK؛ task کوتاه و بدون نیاز → headless.

---

## ۸. تست

`tests/test_agent.py` (۱۵ تست):

- schema/validation/ACK/IDs
- queue persistence، dedupe، retry، DLQ، reopen
- Session revision/sequence و persistence
- dispatch → same task/session/revision/correlation در صف
- follow-up روی همان Session با revision بعدی
- cancel/recover
- capability discovery و selection
- invalid message وارد صف نمی‌شود

```text
$ python -m unittest discover -s tests -q
Ran 153 tests in 19.1s
OK
```

۱۱ تست فاز ۴ + ۱۵ تست فاز ۵ + ۱۲۷ تست قبلی = **۱۵۳**.

Health نهایی: ۹/۹ `OK` — DSH ۸٫۸۳s، داوری ۱٫۳۰s، پنل ۰٫۱۱s.

---

## ۹. انطباق با چک‌لیست

### ۵٫۱

| بند | وضعیت |
|---|---|
| AgentCommunicationLayer | ✅ |
| بررسی SDK رسمی/سازگاری | ✅ `PHASE5-SDK-COMPAT.md` |
| Adapter مستقل DSH | ✅ `dsh` |
| جداسازی Supervisor از DSH | ✅ فقط agent_adapters.py |
| Session Manager | ✅ |
| چرخهٔ عمر Session | ✅ create/start/update/cancel/close/recover |
| ارسال فرمان به Session فعال | ✅ `send_message` |
| دریافت رویداد حین اجرا | ✅ JSON-RPC `session.event` |
| وضعیت Agent/ابزار | ✅ `session.status` + `tool/call` |
| Timeout/Cancel/Recovery | ✅ (cancel = process؛ محدودیت SDK) |
| تاریخچه ارتباطات | ✅ SQLite + `agent-events.jsonl` |

### ۵٫۲

| بند | وضعیت |
|---|---|
| Schema رسمی پیام | ✅ |
| sender/recipient | ✅ |
| mission/task/session ID | ✅ |
| Revision ID | ✅ |
| Correlation ID | ✅ |
| Sequence | ✅ |
| Validation | ✅ |
| ACK | ✅ |
| جلوگیری از تکرار | ✅ dedupe/UNIQUE |
| پیام نامعتبر | ✅ ProtocolError، وارد صف نمی‌شود |

### ۵٫۳

| بند | وضعیت |
|---|---|
| Message Queue | ✅ SQLite |
| ذخیرهٔ ارسال‌نشده | ✅ pending/retry |
| ذخیرهٔ دریافت‌شده | ✅ inbound |
| Retry | ✅ attempts + retry |
| DLQ | ✅ status=dead |
| بازیابی restart | ✅ فایل پایدار |
| Idempotency | ✅ dedupe_key UNIQUE |
| زمان‌ها | ✅ created/sent/received/processed |

### ۵٫۴

| بند | وضعیت |
|---|---|
| ProducerAdapter مشترک | ✅ |
| Adapter DSH | ✅ |
| Codex/OpenHands آینده | ✅ قرارداد آماده |
| جداسازی قابلیت‌ها | ✅ capabilities/limits |
| Capability Discovery | ✅ registry |
| محدودیت‌ها/پارامترها | ✅ |
| سیاست انتخاب Producer | ✅ task_type/requires/preferred |

---

## ۱۰. محدودیت‌ها

1. **Cancel در SDK رسمی وجود ندارد**؛ `cancel` یعنی terminate process. بازیابی با `session/resume` است، نه ادامهٔ همان turn.
2. **نتیجه per-prompt نیست**؛ لایه از `assistant/message` + `status=idle` استفاده می‌کند.
3. **Approvals** در SDK خاموش است؛ عملیات نیازمند approval در Producer خودکار تأیید نمی‌شود (fail closed).
4. **stdout فقط پروتکل** است؛ لاگ‌ها stderr.
5. **CLI** به‌صورت پیش‌فرض Session را می‌بندد؛ `--keep` برای بررسی.
6. **پروتکل نسخه‌مذاکره ندارد**؛ compat فقط `0.2.2-rc.5` تأیید شده.
7. **Headless fallback** رویداد زنده/cancel ندارد.
8. **پیش‌فرض Runner هنوز headless است**؛ برای استفادهٔ مستقیم `Supervisor` از SDK،
   `executor.mode="agent"` را در config پروژه بگذار. پل `executor.agent_exec` در همین
   فاز اضافه شده و تست دارد.

---

## ۱۱. جمع‌بندی

Supervisor اکنون یک Task را با شناسه‌های کامل به Producer می‌دهد، رویداد/نتیجه را
دریافت می‌کند، پیام جدید به همان Session می‌فرستد و نتیجه را با
`mission/task/session/revision/correlation/sequence` به همان Task متصل می‌کند.
صف پایدار، ACK، dedupe، retry/DLQ و capability discovery آماده‌اند؛
DSH SDK رسمی روی نصب `0.2.2-rc.5` واقعاً تست شد.
