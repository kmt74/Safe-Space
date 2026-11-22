# thraeds · SafeSpace

Mạng xã hội thử nghiệm kết hợp kiểm duyệt nội dung tiếng Anh, thuộc **Chủ đề 2 — Nhóm 4**. Giao diện dùng tên **thraeds**; tên dịch vụ, database và công cụ vận hành vẫn là SafeSpace.

ML chấm điểm sáu nhãn độc hại. Backend áp dụng ngưỡng và chính sách để đăng nội dung hoặc chuyển sang hàng đợi. LLM soạn bản tóm tắt kiểm duyệt có trích dẫn; **moderator đưa ra quyết định cuối cùng**.

## Chức năng hiện có

- Đăng ký, đăng nhập, đăng xuất và phân quyền tác giả/moderator/admin. Luồng tài khoản hiện tại không yêu cầu xác minh email.
- Đăng bài, phản hồi và trả lời bình luận nhiều cấp; giới hạn 1.000 ký tự, hỗ trợ nội dung tiếng Anh.
- Thích, lưu riêng, repost, tìm kiếm và sao chép liên kết. Trạng thái tương tác được lưu theo tài khoản.
- Trang cá nhân gồm bài tự đăng và bài repost. Tác giả có thể xóa bài/bình luận qua menu dấu ba chấm và bước xác nhận.
- Bấm bài để mở lớp nổi: bài được chọn ở trên, phản hồi ở dưới, ô nhập ở cuối. Bấm bình luận để mở nhánh con; đóng bằng dấu ×, Escape hoặc bấm bên ngoài. Liên kết `?post=<id>` mở lại đúng nội dung sau đăng nhập.
- Báo cáo nội dung, xem trạng thái kiểm duyệt, nhận thông báo và khiếu nại quyết định ẩn.
- Hàng đợi kiểm duyệt, lịch sử brief/quyết định, chính sách có phiên bản và nhật ký audit. Job tạo brief có outbox, retry và lease để xử lý lỗi hoặc worker ngừng hoạt động.

Nội dung chưa xuất bản không xuất hiện trong các danh sách công khai. Xóa bài gốc cũng ẩn luồng phản hồi bên dưới khỏi công khai; lịch sử kiểm duyệt được giữ lại. ML lỗi sẽ chuyển nội dung sang xem xét thủ công, không tự coi là an toàn.

## Công nghệ và yêu cầu

| Thành phần | Công nghệ / phiên bản có trong cấu hình |
| --- | --- |
| Backend | Python **3.12**, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Frontend | Node.js **22**, React 19, TypeScript 5.7, Vite 6, Lucide |
| Dữ liệu | SQLite cho native/local; PostgreSQL **16** cho production |
| Job | Dispatcher local hoặc Celery + Redis **7** |
| ML | Baseline TF-IDF + Logistic Regression; chế độ demo và mã tích hợp DistilBERT |
| LLM | Demo không cần key; adapter Gemini và Anthropic |
| Triển khai | Docker Compose, Nginx; Caddy **2** cho HTTPS production |
| Kiểm tra | Pytest, Playwright, Ruff **0.14.5**, Prettier |

Dependencies Python được khóa theo hệ điều hành trong `requirements/windows.lock`, `requirements/linux.lock`; image dùng `requirements/production.lock`. Frontend dùng `frontend/package-lock.json`. Không thay các lockfile bằng bản freeze của hệ điều hành khác.

Baseline có tại `artifacts/current/`, gồm model và manifest phiên bản/checksum. DistilBERT cần dependencies và bundle tương ứng; repository chưa có sẵn bundle DistilBERT. Dataset huấn luyện/đánh giá không kèm theo.

## Cài đặt và chạy development

Chạy các lệnh từ **thư mục gốc repository**. Native Windows cần Python 3.12 và Node.js 22; không cần Docker khi dùng `JOB_MODE=local`.

### 1. Chuẩn bị môi trường

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/windows.lock ruff==0.14.5
npm.cmd --prefix frontend ci
if (-not (Test-Path .env)) { Copy-Item config/.env.example .env }
```

Linux dùng `python3.12 -m venv .venv`, `.venv/bin/python` và `requirements/linux.lock`; gọi `npm` thay cho `npm.cmd`. [Mẫu môi trường](config/.env.example) được đọc từ file `.env` ở root.

### 2. Cấu hình native không cần API key

Chỉnh các giá trị sau trong `.env`; giữ thông tin của môi trường đang có nếu không muốn đổi cấu hình:

```dotenv
APP_ENV=development
DATABASE_URL=sqlite:///./data/safespace.db
WORKER_DATABASE_URL=
JOB_MODE=local
ML_URL=http://127.0.0.1:8001
ML_MODE=baseline
MODEL_DIR=./artifacts/current
ML_SERVICE_TOKEN=replace-with-your-own-random-token
LLM_PROVIDER=demo
COOKIE_SECURE=false
REGISTRATION_ENABLED=true
DEMO_SEED=false
ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Thay token mẫu bằng giá trị ngẫu nhiên của bạn, dùng cùng token giữa API và ML. Có thể sinh bằng:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

`LLM_PROVIDER=demo` chỉ tạo brief minh họa, không gọi dịch vụ bên ngoài. Dùng Gemini thật: đặt `LLM_PROVIDER=gemini`, điền `GEMINI_API_KEY` và chọn `GEMINI_MODEL` khả dụng với tài khoản. Anthropic dùng `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`.

Với MiniLM/Transformers (`ML_MODE=distilbert`), có thể bật TF-IDF dự phòng:

```dotenv
ML_FALLBACK_ENABLED=true
ML_FALLBACK_MODEL_DIR=./artifacts/current
```

Khởi động lại API và ML sau khi đổi cấu hình. API nạp sẵn và chạy thử bundle TF-IDF đã kiểm checksum ngay khi khởi động. Khi model chính không tải được, suy luận lỗi hoặc mất kết nối/timeout, API dùng TF-IDF ngay trong tiến trình của mình, với **model version và thresholds của TF-IDF**. Prediction lưu điểm và phiên bản thực tế; audit `COMMENT_ROUTED` có `fallback_used`, `primary_error` và số lượt phân tích.

Khi bật fallback, circuit breaker tạm ngừng gọi model chính sau ba lượt phân tích lỗi vận hành liên tiếp. Sau 20 giây, một yêu cầu được thử lại model chính; những yêu cầu khác tiếp tục dùng TF-IDF. Circuit có trạng thái riêng trong từng tiến trình API. Đầu vào bị ML từ chối (HTTP 422) và lỗi xác thực/quyền (401/403) không được chuyển model để bỏ qua lỗi.

Nếu model chính gặp lỗi tạm thời và TF-IDF cũng không dùng được, nội dung giữ ở `PENDING_ANALYSIS`, chưa công khai và chưa mở ca cho mod. Dispatcher thử lại tối đa ba lần, cách nhau 30, 60 và 120 giây; lịch và số lượt được lưu trong DB để tiếp tục sau khi khởi động lại. Hết lượt vẫn lỗi thì chuyển `UNANALYZED` cho mod. Lỗi chính sách/cấu hình hoặc đầu vào không hợp lệ vẫn chuyển xem xét thủ công ngay. Nội dung đã xóa hoặc đã được xử lý không bị tự đăng lại. Các tham số mặc định:

```dotenv
ML_CIRCUIT_FAILURES=3
ML_CIRCUIT_COOLDOWN_SECONDS=20
ML_ANALYSIS_RETRY_ENABLED=true
ML_ANALYSIS_MAX_RETRIES=3
ML_ANALYSIS_RETRY_SECONDS=30
ML_RULES_SHADOW_ENABLED=true
```

Rule phát hiện một số mẫu đe dọa/xúc phạm và đánh dấu ngữ cảnh trích dẫn/phủ định, nhưng **chỉ ghi nhận** trong audit `rules_shadow`, không quyết định đăng/giữ bài. `/api/health` hiển thị `ml_fallback.ready` của chính API và `ml_circuit`; `/api/ops` dành cho admin có thêm số nội dung đang chờ thử lại. Migration `007` bổ sung hai cột phục hồi vào bảng bình luận; sao lưu DB cũ trước khi nâng cấp và duy trì dispatcher để chạy các lượt thử lại.

Docker production/PostgreSQL dùng `FALLBACK_MODEL_BUNDLE_DIR` để chỉ bundle TF-IDF trên host; container tự dùng `/fallback-models`. Bundle chính và dự phòng phải ở thư mục riêng, không copy đè khi đang chạy. Khi model chính lỗi khởi động nhưng TF-IDF dùng được, ML health trả HTTP 200 với `status=degraded`, `primary_available=false` và `fallback_available=true`; `/predict` của ML vẫn báo lỗi model chính để API thực hiện fallback. Health 200 lúc này chỉ báo hệ thống có đường dự phòng, không chứng minh MiniLM đang suy luận được.

Không đưa `.env`, key hoặc mật khẩu thật vào Git; không đặt secret trong biến `VITE_*` vì frontend được gửi xuống trình duyệt.

### 3. Khởi động và dừng

```powershell
.\.venv\Scripts\python.exe scripts/local.py
```

Launcher khởi động ML, chạy migration/seed policy, rồi chạy API, dispatcher và Vite. **Ctrl+C** dừng các tiến trình do launcher tạo. PowerShell có [wrapper](scripts/start-local.ps1) tự cài dependencies và gọi launcher:

```powershell
.\scripts\start-local.ps1 -Detach
.\scripts\start-local.ps1 -Stop
```

| Dịch vụ native | Địa chỉ |
| --- | --- |
| Web | http://localhost:5173 |
| API / tài liệu tương tác | http://localhost:8000/docs |
| API health | http://localhost:8000/api/health |
| ML health | http://localhost:8001/health |

Vite chuyển tiếp `/api` tới API local. Log nằm trong `logs/`; DB mặc định là `data/safespace.db`. Launcher không ghi đè `.env` đã có. Với DB cũ, sao lưu trước khi chạy migration; không chạy native và Docker đồng thời trên cùng SQLite/cổng.

### Tài khoản và luồng dùng thử

1. Mở web, đăng ký tài khoản rồi đăng nhập nếu cần.
2. Đăng một câu tiếng Anh, chẳng hạn `Thank you for the thoughtful discussion.`; kiểm tra trạng thái tại Trang cá nhân.
3. Bấm bài để mở phản hồi; thử trả lời bình luận, thích/lưu/repost và tải lại trang để kiểm tra dữ liệu.
4. Moderator mở hàng đợi, đọc nguồn/brief và ghi quyết định kèm lý do. Tác giả theo dõi thông báo hoặc khiếu nại quyết định ẩn.

Tạo admin bằng CLI nhập tương tác; mật khẩu không xuất hiện trong lệnh:

```powershell
.\.venv\Scripts\python.exe -m backend.create_admin
```

Bật `DEMO_SEED=true` sẽ tạo `author@safespace.local`, `moderator@safespace.local`, `admin@safespace.local` với `DEMO_PASSWORD` bạn cấu hình. Seed không đổi mật khẩu tài khoản đã tồn tại; không bật demo seed trong production.

## Biến môi trường quan trọng

| Biến | Ý nghĩa |
| --- | --- |
| `DATABASE_URL`, `WORKER_DATABASE_URL` | Kết nối DB; worker có thể dùng role DB riêng trên PostgreSQL |
| `JOB_MODE`, `REDIS_URL` | `local` chạy job qua dispatcher; `celery` dùng Redis/Celery |
| `ML_MODE`, `MODEL_DIR`, `ML_URL`, `ML_SERVICE_TOKEN` | Chế độ/bundle ML, địa chỉ và token nội bộ |
| `LLM_PROVIDER` | `demo`, `gemini` hoặc `anthropic` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Key/model Gemini, chỉ dùng phía server |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Key/model khi chọn Anthropic |
| `ALLOWED_ORIGINS`, `COOKIE_SECURE` | Origin frontend và cookie HTTPS |
| `REGISTRATION_ENABLED` | Cho phép đăng ký mới |
| `DEMO_SEED`, `DEMO_PASSWORD` | Dữ liệu/tài khoản thử ở môi trường phát triển |
| `MAX_COMMENT_CHARS`, `ML_TIMEOUT_SECONDS`, `LLM_TIMEOUT_SECONDS`, `JOB_MAX_ATTEMPTS` | Giới hạn nội dung, timeout và số lần thử job |
| `MODEL_BUNDLE_DIR` | Đường dẫn bundle trên host cho các Compose hỗ trợ biến này; nên dùng đường dẫn tuyệt đối |

Mẫu chỉ chứa giá trị phát triển. Compose có thể ghi đè biến `.env` bằng cấu hình từng service; đọc [deploy/README.md](deploy/README.md) trước khi đổi topology.

## Docker và production

### Docker local: baseline + Gemini + SQLite

Cần Docker Desktop/Engine và Compose. Stack này cố định baseline, Gemini và Celery: điền `ML_SERVICE_TOKEN`, `GEMINI_API_KEY`, `GEMINI_MODEL` trước khi chạy. Dừng bản native trước nếu đang dùng cùng DB/cổng.

```powershell
docker compose --env-file .env -f deploy/compose/sqlite.yml up --build -d
docker compose --env-file .env -f deploy/compose/sqlite.yml logs --tail 100 api dispatcher worker
docker compose --env-file .env -f deploy/compose/sqlite.yml down
```

Web Docker: **http://localhost:8080**; API docs ở cổng 8000. SQLite dùng `data/safespace.db`; Redis dùng volume. `down` giữ volume, không thêm `--volumes` khi cần giữ dữ liệu. `postgres.yml` cung cấp stack local với PostgreSQL riêng, không tự chuyển dữ liệu SQLite sang PostgreSQL.

### Production

[Topology production](deploy/compose/production.yml) dùng PostgreSQL, ba role DB owner/API/worker, Redis/Celery, Nginx và Caddy HTTPS. Cần host/domain có DNS, cổng 80/443 và file môi trường riêng có:

- `PUBLIC_DOMAIN`, `ACME_EMAIL`.
- `POSTGRES_PASSWORD`, `OWNER_DB_PASSWORD`, `API_DB_PASSWORD`, `WORKER_DB_PASSWORD`: dùng mật khẩu riêng, chuỗi hex phù hợp cách URL kết nối hiện tại được ghép.
- `ML_SERVICE_TOKEN` ngẫu nhiên ít nhất 32 ký tự, `GEMINI_API_KEY`, `GEMINI_MODEL`.
- Bundle model đúng phiên bản; `REGISTRATION_ENABLED` mặc định là `false` ở topology production.

Ví dụ lệnh trên host Linux, sau khi đã tạo file môi trường tại đường dẫn được chỉ định:

```bash
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml config --quiet
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml up --build -d
```

Đây là cấu hình triển khai, không phải bằng chứng đã nghiệm thu production. Xem [vận hành/backup](docs/OPERATIONS.md), [quy ước release](docs/DEVELOPMENT.md) và [điều kiện còn lại](docs/PLAN.md) trước khi mở public.

## Build, định dạng và kiểm thử

```powershell
# Python: lint, định dạng, unit/regression tests
.\.venv\Scripts\python.exe -m ruff check
.\.venv\Scripts\python.exe -m ruff format --check
.\.venv\Scripts\python.exe -m pytest -q

# Frontend: định dạng; build gồm kiểm tra TypeScript rồi Vite
npm.cmd --prefix frontend run format:check
npm.cmd --prefix frontend run build

# Validate Compose bằng giá trị giả, không khởi động stack
.\.venv\Scripts\python.exe scripts/check_compose.py
```

Bundle sinh tại `frontend/dist/`. Image Nginx phục vụ bundle và proxy API; `vite preview` chỉ xem bản build, không thay thế toàn bộ stack ứng dụng.

### Kiểm thử trình duyệt

Cài Chromium cho Playwright, rồi chạy giao diện với API mock trên Vite riêng:

```powershell
Push-Location frontend
npx playwright install chromium
$env:PLAYWRIGHT_START_SERVER='1'
$env:TEST_BASE_URL='http://127.0.0.1:15173'
npx playwright test e2e/product.spec.ts
Remove-Item Env:PLAYWRIGHT_START_SERVER
Pop-Location

# API/DB tạm thật, ML giả lập xác định; không cần key hoặc Docker
.\.venv\Scripts\python.exe scripts/test_accounts_e2e.py
```

Windows có thể đặt `$env:PLAYWRIGHT_CHANNEL='msedge'` để dùng Edge đã cài. Runner account E2E tự quản lý API ở 18100 và Vite ở 15173; cần hai cổng đang trống, không chạy cùng lúc với test mock trên 15173. Log/ảnh nằm trong `logs/evaluation/accounts-e2e/`.

### PostgreSQL và integration

```powershell
# PostgreSQL tạm, kiểm tra quyền owner/API/worker
.\.venv\Scripts\python.exe scripts/test_pg_roles.py

# Stack test riêng: workflow/fault injection và race tests PostgreSQL
.\scripts\test-integration.ps1
.\scripts\test-pg-races.ps1
```

Các runner này cần Docker và dọn tài nguyên của project test riêng. Pytest mặc định loại nhóm `integration`; PG role tests không có DSN sẽ bị skip. Không tính test skip là đã xác minh. CI thực hiện lint/format, unit, role tests, build frontend, browser tests và build/smoke image: xem [.github/workflows/ci.yml](.github/workflows/ci.yml).

### Đánh giá ngưỡng fallback và rule

Khi có hai CSV tương ứng với checksum trong `evaluation/data_protocol.json`, chạy từ root:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_fallback.py --validation data/clean/clean/validation.csv --test data/clean/clean/test.csv --output logs/evaluation/fallback-strategy
```

Công cụ chọn ngưỡng trên validation, lưu đề xuất trước khi đọc test độc lập, rồi báo recall, tỷ lệ chuyển review và tác động bổ sung của rule. Chỉ dùng lệnh trên khi các file dữ liệu có đúng tại những đường dẫn đó. Báo cáo không tự thay ngưỡng hoặc artifact; không điều chỉnh ngưỡng theo kết quả test. Bộ đề xuất chỉ được đánh dấu đạt khi cả hai tập vượt các tiêu chí chất lượng và không giảm recall so với baseline.

## Cấu trúc thư mục

| Đường dẫn | Nội dung |
| --- | --- |
| `backend/` | API, xác thực/phân quyền, nghiệp vụ kiểm duyệt, adapter LLM và job |
| `ml_service/` | Dịch vụ inference và hợp đồng phản hồi ML |
| `frontend/` | React/TypeScript, CSS, Playwright, Vite và Nginx |
| `config/`, `requirements/` | Mẫu môi trường, Alembic và dependencies/lockfiles |
| `migrations/` | Các phiên bản schema DB |
| `deploy/` | Compose, Dockerfile backend, Caddy và quyền PostgreSQL |
| `scripts/`, `tests/` | Launcher, migration/backup/release, công cụ nghiệm thu và kiểm thử |
| `training/`, `evaluation/` | Huấn luyện, đánh giá ML và ma trận nghiệm thu |
| `docs/` | Vận hành, kế hoạch, quy ước phát triển và báo cáo lịch sử |
| `artifacts/current/` | Bundle baseline được quản lý phiên bản |
| `data/`, `logs/`, `backups/`, `.cache/` | Dữ liệu/cache local; không commit |

## Xử lý vấn đề thường gặp

| Hiện tượng | Kiểm tra / cách xử lý |
| --- | --- |
| Launcher báo cổng 5173/8000/8001 đang dùng | Dừng instance cũ bằng `scripts/start-local.ps1 -Stop` hoặc đúng stack Docker; không chạy hai bản trên cùng DB/cổng |
| ML health trả 503 | Kiểm tra `ML_MODE`, bundle/manifest/checksum, `MODEL_DIR` và `logs/ml.log` hoặc log service `ml`. Đổi bundle cần khởi động lại API và ML |
| Nội dung bị từ chối với 422 | Kiểm tra tiếng Anh, không rỗng và không vượt giới hạn; backend không tự cắt nội dung dài |
| Brief đang chờ/lỗi | Xem dispatcher; với Celery kiểm tra Redis/worker. Kiểm tra provider, key/model và timeout; moderator vẫn có thể xử lý thủ công khi brief không có |
| Đổi `DEMO_PASSWORD` nhưng mật khẩu cũ không đổi | Seed chỉ tạo tài khoản chưa có, không cập nhật tài khoản đã tồn tại |
| Browser test báo thiếu browser hoặc cổng bận | Cài Chromium hoặc chọn Edge qua `PLAYWRIGHT_CHANNEL`; để trống 15173/18100 cho runner |

Không chạy migration/downgrade hoặc test phá hủy trên DB người dùng để thử một thay đổi. Công cụ SQLite dùng backup API, chỉ ghi ra đích mới: `scripts/sqlite_backup.py backup --source <db> --output <backup-moi>`; xem tài liệu vận hành trước khi restore.

## Đóng góp và giấy phép

Tuân thủ [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): giữ thay đổi nhỏ, không đổi API trong lượt chỉ định dạng, kiểm tra migration và dùng đúng lockfile. Không commit secret, DB, cache, build hoặc kết quả test. Không thay artifact ML được bàn giao trong lượt dọn source.

Repository chưa có tệp `LICENSE` hoặc `CONTRIBUTING`; quy ước phát triển nằm trong tài liệu liên kết ở trên. [docs/reports/](docs/reports/) là báo cáo lịch sử, không thay thế kết quả kiểm thử của checkout hiện tại.
