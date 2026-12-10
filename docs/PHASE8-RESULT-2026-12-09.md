# گزارش فاز هشت — امنیت، Sandbox و کنترل انتشار

**تاریخ:** ۲۰۲۶-۱۲-۰۹ (Asia/Tehran)  
**وضعیت:** انجام شد؛ Allowlist جای Denylist را به‌عنوان کنترل اصلی گرفت، اجرای فرمان‌ها Sandbox/Resource/Secret دارد، Release با Branch مستقل و Quality Gate انجام می‌شود و Push/Merge/Deploy خودکار ممنوع است.

---

## ۱. کنترل فرمان: Allowlist

**`supervisor/security.py`**

- `validate_command` قبل از هر اجرا:
  - executable باید در Allowlist باشد.
  - `git push/merge/reset` ممنوع.
  - عملیات production/انتشار ممنوع.
  - shell metacharacterها فقط در مسیرهای controlشده.
- Denylist قدیمی (`evidence.DANGEROUS_PATTERNS`) **دروازهٔ دوم** است، نه کنترل اصلی.
- Allowlist پیش‌فرض: Python/pytest/node/npm/npx/git/ruff/mypy/bandit/pip/go/cargo/…؛ قابل توسعه با config.
- هر اجرا در `logs/commands.jsonl` ثبت می‌شود: role, task, revision, command, cwd, exit, duration, timeout.

`evidence.run_check` و `executor` (script mode) از همین کنترل عبور می‌کنند.

---

## ۲. Sandbox واقعی

**`supervisor/sandbox.py`** (توسعه‌یافته)

| لایه | کار |
|---|---|
| Windows Job Object | kill-on-close، ActiveProcessLimit=۲، MemoryLimit (پیش‌فرض ۲GB)، CPU limit |
| Timeout | timeout از config و `SUPERVISOR_SANDBOX_CPU_S` |
| Network | همهٔ proxyها به `127.0.0.1:9` (dead) → کلاینت‌های proxy-aware قطع |
| Docker (اختیاری) | `--network none --read-only` + فقط workspace mount |
| Env | فقط Allowlist env؛ Secretها حذف |

**محدودیت صادقانه:** بدون Docker این Job Object + proxy block است، نه VM/محدودیت کامل شبکه. Docker backend ایزوله‌سازی واقعی‌تری می‌دهد. DSH Producer هم داخل sandbox خود DSH (`workspace-write`) اجرا می‌شود؛ این از رویداد `sandbox/mode` در SDK دیده شد.

---

## ۳. Secret و فایل حساس

`security.py`:

- `SAFE_ENV`: فقط PATH/PYTHON/npm/DSH/DEEPSEEK_API_KEY/Proxy…
- هر کلید شامل TOKEN/SECRET/PASSWORD/PRIVATE_KEY حذف می‌شود (به‌جز DEEPSEEK_API_KEY).
- `SENSITIVE_NAMES`: `.env`, `id_rsa`, `credentials`, `secrets`, `.git-credentials`, `production`, …
- `SENSITIVE_SUFFIXES`: `.pem`, `.key`, `.p12`, `.pfx`
- `ensure_inside(workspace, path)`: خارج workspace یا حساس → `CommandDenied`.
- `evidence._inside` و previewها مسیرهای حساس/خارج workspace را رد می‌کنند.
- `isolated_copy` برای تست ایزوله، Secretها و cacheها را کپی نمی‌کند.

---

## ۴. جداسازی Producer/Reviewer

- **Producer**: می‌تواند در workspace بنویسد (تحت DSH workspace-write + sandbox فرمان).
- **Reviewer/Verifier**:
  - فقط check/diff/test را می‌بیند.
  - TestOrchestrator با `role="reviewer"` اجرا می‌شود.
  - Reviewer مستقل هیچ فایل تولیدی Producer را مستقیماً نمی‌نویسد.
- جداسازی OS-level کاربر جداگانه پیاده نشده؛ جداسازی **logical + read-only evidence + isolated test copy** است. Docker/User جداگانه می‌تواند در آینده اضافه شود.

---

## ۵. Isolation تست

- `tests.isolated=true`:
  - workspace با `security.isolated_copy` در `state/test-runs/<run>/workspace` کپی می‌شود (بدون `.env`/Secret/cache).
  - Unit/Integration/API در کپی اجرا می‌شوند.
  - Browser روی workspace اصلی اجرا می‌شود (Screenshot evidence).
- `tests.allow_network=false` (پیش‌فرض):
  - proxyهای test command به dead port؛
  - `allow_network=true` فقط برای محیط/سرویس محلی مجاز.

---

## ۶. Git Branch / Commit / Rollback

**`supervisor/release.py`**

`ReleaseManager`:

- `prepare(task, revision)`:
  - branch `supervisor/<task>-<revision>` از HEAD؛
  - base commit ثبت می‌شود.
- `quality_gate(step)`:
  - `intake.gate` + `TestOrchestrator` (اگر tests فعال باشد).
- `commit(message, task, revision, quality)`:
  - کیفیت ناموفق → **رد commit**؛
  - branch main/master → رد؛
  - commit با trailer:
    ```
    Supervisor-Task: <task>
    Supervisor-Revision: <rev>
    ```
  - release record با commit/base/branch.
- `rollback(release_id, approved=True)`:
  - بدون `approved` رد می‌شود؛
  - explicit `git reset --hard base`.
- `push()`, `merge()`, `deploy()`:
  - همیشه `ReleaseError`؛ انسان باید انجام دهد.
- `production_guard()`: auto_push/merge/deploy = false.

CLI:

```powershell
python -m supervisor release --project <p> --prepare --task t1 --revision r1
python -m supervisor release --project <p> --commit "fix" --task t1 --revision r1
python -m supervisor release --project <p> --rollback <id> --approve
python -m supervisor release --project <p>   # status
```

Runner: اگر `release.quality_gate=true` باشد، قبل از `evidence.commit_step` گیت تست اجرا می‌شود و commit ناموفق، step را failed می‌کند.

---

## ۷. ثبت تغییرات

- فرمان‌ها: `logs/commands.jsonl`
- فایل‌ها: `logs/files.jsonl` (commit pathها، role/task/revision)
- Test evidence: `state/test-runs/<run>/...`
- Release: `state/releases.json`
- Revision/Issue: `state/revisions.json` / `state/issues.json`

---

## ۸. تست‌ها

`tests/test_security_release.py` (۶ تست):

- Allowlist: `curl`/`git push` رد؛ python مجاز.
- Secret scrub: `DEEPSEEK_API_KEY` می‌ماند، `GITHUB_TOKEN`/`AWS_SECRET...` حذف.
- Path guard: `../` و `.env` رد.
- Command log.
- Branch/commit با trailer Task/Revision.
- Commit بدون quality رد.
- Push/Merge/Deploy رد.
- Rollback بدون approve رد، با approve انجام شد.

`tests/test_orchestrator.py` هم پس از اتصال security سبز است.

```text
Ran 172 tests in 51.6s
OK
```

۱۱ فاز ۴ + ۱۵ فاز ۵ + ۷ فاز ۶ + ۶ فاز ۷ + ۶ فاز ۸ + ۱۲۷ قبلی = **۱۷۲**.

Health: ۹/۹ `OK`.

---

## ۹. انطباق با چک‌لیست

| بند | وضعیت |
|---|---|
| حذف اتکا به Denylist به‌عنوان کنترل اصلی | ✅ Allowlist اول؛ Denylist دوم |
| Allowlist فرمان‌ها | ✅ |
| Sandbox واقعی Producer | ✅ Job Object + DSH workspace-write + Docker optional |
| محدودیت فایل به Workspace | ✅ `ensure_inside` + DSH sandbox + test copy |
| محدودیت شبکه | ✅ proxy-dead / Docker `--network none` (بدون Docker محدود) |
| CPU/RAM/زمان | ✅ Job limits + timeout |
| جلوگیری از Secret | ✅ scrub/env/path |
| جداسازی Producer/Reviewer | ✅ logical/read-only/reviewer role |
| ثبت فرمان‌ها | ✅ `commands.jsonl` |
| ثبت تغییرات فایل | ✅ `files.jsonl`/git |
| حفاظت فایل حساس | ✅ |
| جلوگیری از Production data | ✅ sensitive name/env guard |
| تست در محیط ایزوله | ✅ `tests.isolated` |
| Git Branch مستقل | ✅ `ReleaseManager.prepare` |
| Commit ↔ Task/Revision | ✅ trailers |
| Quality Gate قبل Commit | ✅ `ReleaseManager.commit` + runner hook |
| Rollback Plan | ✅ explicit rollback |
| جلوگیری از Push/Merge خودکار | ✅ ReleaseError |
| ممنوعیت Deploy بدون تأیید | ✅ ReleaseError |

---

## ۱۰. محدودیت‌ها

1. **بدون Docker**، Job Object + proxy-dead است، نه firewall/VM؛ یک برنامه می‌تواند proxy را نادیده بگیرد.
2. **DSH Producer** داخل sandbox خود DSH اجرا می‌شود، نه داخل Job Object ما؛ DSH sandbox `workspace-write` است و دسترسی خواندن فایل‌های workspace را حذف نمی‌کند.
3. جداسازی Producer/Reviewer **OS-level user separation** نیست؛ logical + read-only reviewer + isolated copy است.
4. `SENSITIVE_NAMES` heuristic است؛ فایل production با نام غیرمعمول پوشش داده نمی‌شود.
5. Rollback یک `git reset --hard` صریح است؛ commitهای بعدی branch را از بین می‌برد.
6. ReleaseManager push/merge/deploy را مسدود می‌کند، اما کسی که دسترسی shell مستقیم دارد می‌تواند دور بزند.
7. Network برای TestOrchestrator با `allow_network` کنترل می‌شود؛ Browser probe خارج از این proxy control است.

---

## ۱۱. فایل‌ها

| فایل | نقش |
|---|---|
| `supervisor/security.py` | Allowlist، Secret scrub، path guard، command log، isolated copy |
| `supervisor/sandbox.py` | Job Object، proxy-dead، Docker backend، resource limits |
| `supervisor/release.py` | Branch/Commit/Quality/Rollback/Production guard |
| `supervisor/test_orchestrator.py` | isolated run + security command execution |
| `supervisor/executor.py` | script/dsh env/allowlist |
| `supervisor/evidence.py` | sensitive path guard + file audit |
| `supervisor/runner.py` | release quality-gate hook |
| `supervisor/__main__.py` | `release` command |
| `tests/test_security_release.py` | ۶ تست |

---

## ۱۲. جمع‌بندی

کنترل اجرا از Denylist به **Allowlist + Sandbox + Secret scrub + Path guard** منتقل شد.
Release اکنون branch مستقل، quality gate، commit با Task/Revision و rollback صریح دارد؛
Push/Merge/Deploy خودکار غیرممکن است. مرزهای باقی‌مانده (VM/network کامل و
User-level isolation) شفاف مستند شده‌اند.
