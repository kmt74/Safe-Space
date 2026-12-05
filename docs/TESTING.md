# Kiểm thử và bằng chứng

Chạy từ repository root, dùng Python trong `.venv` với lock đúng hệ điều hành. Các test tự động dùng DB/stack/tài khoản tạm; không trỏ test vào DB hoặc domain đang phục vụ người dùng.

## Các tầng kiểm tra

| Tầng | Công cụ | Phạm vi |
| --- | --- | --- |
| Mã/tài liệu | Ruff, Prettier, `check_docs.py`, TypeScript | Import, format, local doc links và build |
| Unit/API | Pytest mặc định | Logic, RBAC, workflow, safety, ML resilience và release tooling; SQLite tạm |
| PostgreSQL roles | `test_pg_roles.py` | Container DB tạm, owner/API/worker grants thực tế |
| Integration | `test_stack.py` | SQLite + Redis/Celery + API/dispatcher + AI HTTP mocks |
| PostgreSQL race | `test_stack.py --postgres` | Race/CAS/idempotency/ownership trên PostgreSQL thật |
| Browser product | Playwright `product.spec.ts` | UI với API mock, desktop/mobile và bàn phím |
| Browser accounts | `test_accounts_e2e.py` | UI với API/DB tạm thật, login/register, ownership và moderation |
| Model/provider thật | Các runner đánh giá/live opt-in | Cần bundle/dataset/key/quota; không nằm trong PASS của các tầng mock |

## Kiểm tra nhanh và unit/API

```powershell
.\.venv\Scripts\python.exe -m ruff check
.\.venv\Scripts\python.exe -m ruff format --check
.\.venv\Scripts\python.exe scripts/check_docs.py
npm.cmd --prefix frontend run format:check
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe scripts/check_compose.py
.\.venv\Scripts\python.exe -m pytest -q --junitxml=.cache/verification/unit.xml
```

`pyproject.toml` mặc định chọn `not integration and not live`. Role tests thiếu DSN được skip; dùng runner dưới để kiểm thật. Fixture seed dùng hash mật khẩu thật, DB riêng và cấu hình demo; không sửa schema/database của ứng dụng. Kết quả fallback tự động mặc định ở `.cache/pytest/fallback_results.csv`; đặt `FALLBACK_RESULTS_PATH` để lưu một lượt đánh giá chủ đích ở đường dẫn riêng.

## Docker và PostgreSQL

Cần Docker đang chạy, Compose hỗ trợ `!override` (tối thiểu 2.24.4) và các cổng test đang trống:

```powershell
.\.venv\Scripts\python.exe scripts/test_pg_roles.py
.\.venv\Scripts\python.exe scripts/test_stack.py
.\.venv\Scripts\python.exe scripts/test_stack.py --postgres
```

Hai wrapper PowerShell `scripts/test-integration.ps1` và `scripts/test-pg-races.ps1` gọi cùng runner; có thể truyền `-TestFilter` để chẩn đoán. Python dùng `--filter` cho biểu thức pytest `-k`; lượt lọc không thay kết quả full suite.

| Runner | Project/DB | Host ports |
| --- | --- | --- |
| Roles | Container ngẫu nhiên, tmpfs PostgreSQL | 15440 |
| Integration | `safespace-test`, SQLite và test volumes | API 18000, ML control 19001, LLM mock 19002 |
| PostgreSQL race | `safespace-pg-races`, DB test riêng | API 18010, PostgreSQL 15439, ML control 19011, LLM mock 19012 |

Runner chỉ dựng/dọn project test cố định, bao gồm volumes của project test khi kết thúc; không dùng project `.env.demo` hoặc production. Logs ở `logs/evaluation/integration/` và `logs/evaluation/pg-races/`; JUnit ở `.cache/verification/`. Lỗi startup/cleanup là FAIL, không coi là PASS vì chưa chạy test.

## Browser

Cài browser một lần:

```powershell
Push-Location frontend
npx.cmd playwright install chromium
Pop-Location
```

Trên Windows có thể dùng Edge bằng `$env:PLAYWRIGHT_CHANNEL='msedge'`. Để test UI mock:

```powershell
$env:PLAYWRIGHT_START_SERVER='1'
$env:TEST_BASE_URL='http://127.0.0.1:15173'
try {
    Push-Location frontend
    try { npx.cmd playwright test e2e/product.spec.ts }
    finally { Pop-Location }
} finally {
    Remove-Item Env:PLAYWRIGHT_START_SERVER -ErrorAction SilentlyContinue
    Remove-Item Env:TEST_BASE_URL -ErrorAction SilentlyContinue
}
.\.venv\Scripts\python.exe scripts/test_accounts_e2e.py
```

Chạy hai runner tuần tự vì dùng chung cổng Vite 15173. Account runner còn cần API port 18100 và tự dọn DB/process của nó. Logs ở `logs/evaluation/accounts-e2e/`; Playwright artifacts ở `frontend/test-results/`.

## Model và LLM thật

`scripts/model_release.py verify` kiểm manifest/checksum, không xác nhận chất lượng model. Parity, validation/test metrics và human ratings phải dùng cùng bundle/split/prompt/policy. Không huấn luyện lại hoặc đổi thresholds trong một lượt dọn source.

`scripts/check_ai.py --check-llm`, `scripts/evaluate_briefs.py --live` và `scripts/test_vercel_demo.py` có thể gọi provider thật, dùng quota và tạo nội dung thử theo runner. Đọc `--help`, chọn tài khoản/dữ liệu tổng hợp và thư mục kết quả mới trước khi chạy.

`tests/live/test_fallback_live.py` yêu cầu cả `RUN_LIVE_FALLBACK=1`, lựa chọn `-m live` và model/key đã khai báo; thiếu opt-in thì skip. Test provider mock không chứng minh key hiện có, độ trễ hay chất lượng provider thật.

## CI và báo cáo

[CI](../.github/workflows/ci.yml) kiểm mã/tài liệu, Compose, unit/API, PostgreSQL roles, frontend/browser, build image và integration/race trên project test. Artifact lỗi gồm JUnit/logs/screenshots theo job. CI không deploy, không dùng secret/provider thật và không chạy vào DB ứng dụng.

Ghi command, ngày, revision/dirty state, môi trường, PASS/FAIL/SKIPPED và đường dẫn raw evidence. Báo cáo historical hoặc lượt test lọc không thay thế full verification của release mới. Các gate capacity, quality/human study, HTTPS, off-site restore và RPO/RTO vẫn cần [nghiệm thu riêng](PLAN.md).
