# گزارش فاز نه — چندعاملی، هوشمندسازی و توسعه پیشرفته

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ Reviewerهای تخصصی با Evidence، Board با وتو/اختلاف، انتخاب Producer بر اساس قابلیت+عملکرد، اجرای موازی کنترل‌شده، بودجه، گزارش عملکرد و Prompt نسخه‌دار.

> اصل حاکم: چندعاملی یعنی **کنترل بیشتر**، نه اعتماد بیشتر. هر Reviewer باید Evidence بدهد، Security/Test وتو دارند و اختلاف به انسان می‌رود.

---

## ۱. Reviewerهای تخصصی

**`supervisor/multiagent.py`**

| Reviewer | چه چیزی را می‌بیند | وتو/شدت |
|---|---|---|
| `SecurityReviewer` | diff، فایل‌های حساس، Secret، auth change، security tests | وتوی امنیتی (critical) |
| `UIReviewer` | CSS/UI files، browser/visual evidence، console/network | high |
| `ArchitectureReviewer` | scope، تعداد فایل، diff | high/medium |
| `TestEngineer` | TestOrchestrator evidence | وتوی تست |

هر Reviewer خروجی ساختاریافته می‌دهد:

```json
{
  "reviewer": "security",
  "domain": "security",
  "verdict": "fail",
  "status": "fail",
  "confidence": 0.95,
  "severity": "critical",
  "findings": [{"title": "...", "file": "..."}],
  "evidence": {},
  "weight": 2.0
}
```

### ReviewBoard

- اجرای موازی Reviewerها (`ThreadPoolExecutor`, `max_workers`).
- Aggregation:
  - Security fail → **fail + security_veto**
  - Test-Engineer fail → **fail + test_veto**
  - high/critical → fail
  - اختلاف pass/fail → fail + `requires_human=true`
  - همه pass → pass
- Reviewer crash → fail/critical + انسان.
- `ReviewBoard.from_config(project)` با `reviewers.domains`/`max_workers`.
- در `ClosedLoopCorrector` اگر `reviewers.enabled=true` باشد، Board جای Reviewer تکی می‌آید؛ `requires_human` فوراً Escalation می‌شود.

---

## ۲. چند Producer و انتخاب هوشمند

`AgentSelector`:

- ورودی: `task_type`, `requires`, `preferred`.
- Capability discovery از `ProducerRegistry`.
- Performance از `PerformanceStore`.
- امتیاز:
  ```
  score = 2*success_rate - 0.5*revision_rate + preference_bonus
  ```
- خروجی: `{selected, candidates, reason}`.

`ProducerRegistry` همچنان Adapterهای DSH SDK/headless و آینده را مدیریت می‌کند.
`AgentCommunicationLayer` مسیر dispatch/session/ACK را حفظ می‌کند.

---

## ۳. اجرای موازی

- `ReviewBoard` Reviewerها را موازی اجرا می‌کند.
- `ParallelExecutor`:
  - worker pool محدود
  - مرتب‌سازی بر اساس priority
  - نتیجه/خطای هر task جدا
- `TaskScheduler` (فاز ۳) موازی بین پروژه‌های مستقل با `max_concurrency` و ProjectLock.
- برای وظایف کدنویسی هم‌زمان، همان محدودیت‌های فاز ۳/۸ اعمال می‌شود؛ موازی‌سازی بی‌قید مجاز نیست.

---

## ۴. منابع و بودجه

`BudgetManager`:

- `max_tokens`, `max_cost_usd`, `hard`
- مصرف از `state.stats.total_tokens` + مصرف جدید
- `check(tokens, cost)` / `consume(...)`
- `status`: remaining tokens/cost
- بودجهٔ سخت → `RuntimeError` در consume.
- CLI: `budget --project`.

`ParallelExecutor` priority + `TaskScheduler` priority + `max_concurrency` = تخصیص منابع کنترل‌شده.

---

## ۵. عملکرد Agentها

`PerformanceStore` (`logs/agent-performance.json`):

- record: agent, task_type, ok, revisions, tokens, cost, duration
- metrics:
  - success_rate
  - revision_rate
  - tokens/cost
  - avg duration
- ranking
- report دوره‌ای (`performance --days 30`)

CLI:

```powershell
python -m supervisor performance --days 30 --rank
python -m supervisor performance --days 30 --write --project <p>
```

---

## ۶. Prompt نسخه‌دار

**`supervisor/prompts.py`**

- `PromptRegistry` در `state/prompts.json`:
  - version (`v1`, `v2`, …)
  - sha، metadata، evaluation
  - status: proposed/active
- `optimize(name, failures)`:
  - از Prompt فعال + درس‌های شکست، نسخهٔ جدید می‌سازد؛
  - فعال‌سازی خودکار ندارد.
- `evaluate(name, version, outcomes)` → score.
- `activate(..., approved=True)` اجباری.
- CLI:

```powershell
python -m supervisor prompts --project <p> --name planner --optimize "missing acceptance"
python -m supervisor prompts --project <p> --name planner --activate v2 --approve
```

---

## ۷. CLI

```powershell
python -m supervisor team --project <p> --step <s>
python -m supervisor performance --days 30 --rank
python -m supervisor budget --project <p>
python -m supervisor prompts --project <p> --name planner --optimize "..."
```

`team` شواهد step را به ReviewBoard می‌دهد.

---

## ۸. تست‌ها

`tests/test_multiagent.py` (۱۱ تست):

- Security secret detection
- UI evidence requirement
- Architecture scope
- Test Engineer evidence
- Board parallel + disagreement → human
- Security veto cannot be outvoted
- ParallelExecutor priority
- Budget hard limit
- Performance metrics/ranking
- AgentSelector performance choice
- Prompt versions/eval/explicit activation

```text
Ran 183 tests in 39.0s
OK
```

۱۱ فاز ۴ + ۱۵ فاز ۵ + ۷ فاز ۶ + ۶ فاز ۷ + ۶ فاز ۸ + ۱۱ فاز ۹ + ۱۲۷ قبلی = **۱۸۳**.

Health: ۹/۹ `OK`.

---

## ۹. انطباق با چک‌لیست

| بند | وضعیت |
|---|---|
| انتخاب چند Producer | ✅ Registry/DSH/headless |
| Producer متناسب با Task | ✅ AgentSelector + registry |
| اجرای موازی وظایف مستقل | ✅ ParallelExecutor/ReviewBoard/Scheduler |
| Reviewer تخصصی | ✅ Security/UI/Architecture/Test |
| Security Reviewer | ✅ وتو |
| UI Reviewer | ✅ browser/visual evidence |
| Architecture Reviewer | ✅ scope/size |
| Test Engineer Agent | ✅ test evidence/veto |
| بررسی مستقل چند Reviewer | ✅ Board موازی |
| مدیریت اختلاف | ✅ disagreement → human |
| تخصیص منابع بر اساس اولویت | ✅ parallel/scheduler priority |
| بودجه توکن/هزینه | ✅ BudgetManager |
| ارزیابی Agentها | ✅ PerformanceStore |
| نرخ موفقیت/Revision | ✅ |
| Agent مناسب برای Task | ✅ AgentSelector |
| گزارش دوره‌ای | ✅ `performance --days` |
| بهبود Prompt با نسخه/ارزیابی | ✅ propose/evaluate/approve |

---

## ۱۰. محدودیت‌ها

1. Reviewerهای تخصصی **Evidence-based/deterministic** هستند، نه چند مدل LLM مستقل؛ می‌توان بعداً Reviewer مدل تزریق کرد.
2. `AgentSelector`/`BudgetManager`/`PerformanceStore` به‌صورت API/CLI آماده‌اند؛ اتصال خودکار به هر dispatch در همهٔ مسیرها به‌صورت پیش‌فرض فعال نیست.
3. BudgetManager مصرف را از state stats می‌خواند؛ اگر stats قدیمی باشد، بودجه دقیق نیست (فاز ۲ هم این محدودیت را دارد).
4. ParallelExecutor برای وظایف مستقل است؛ اجرای هم‌زمان تغییر کد یک پروژه همچنان تحت ProjectLock ممنوع است.
5. Prompt optimizer فقط **پیشنهاد** می‌سازد؛ فعال‌سازی با `--approve` است و ارزیابی تاریخی/آفلاین است، نه A/B زنده.
6. PerformanceStore از Revision/اجراها تغذیه می‌شود؛ استفاده در همهٔ adapterها خودکار نیست.
7. UI Reviewer بدون browser/visual evidence شکست می‌دهد حتی اگر تغییر UI کوچک باشد.

---

## ۱۱. فایل‌ها

| فایل | نقش |
|---|---|
| `supervisor/multiagent.py` | Reviewerها، Board، ParallelExecutor، Performance، Budget، Selector |
| `supervisor/prompts.py` | Prompt versioning/eval/activation |
| `supervisor/__main__.py` | `team`، `performance`، `budget`، `prompts` |
| `supervisor/correction.py` | اتصال ReviewBoard اختیاری |
| `tests/test_multiagent.py` | ۱۱ تست |

---

## ۱۲. جمع‌بندی

فاز نه توانایی‌های پیشرفته را اضافه کرد بدون اینکه کنترل‌ها را سست کند:
Reviewerهای تخصصی موازی با وتوی امنیت/تست، انتخاب Producer بر اساس قابلیت و
عملکرد، اجرای موازی محدود، بودجه، گزارش عملکرد و Prompt نسخه‌دار با فعال‌سازی
صریح. اختلاف Reviewerها به انسان می‌رود، نه به رأی اکثریت.
