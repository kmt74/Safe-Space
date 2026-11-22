# thraeds · SafeSpace

Mạng xã hội thử nghiệm có kiểm duyệt nội dung tiếng Anh, thuộc **Chủ đề 2 — Nhóm 4**. Giao diện dùng tên **thraeds**; tên dịch vụ và database vẫn là SafeSpace. Đăng ký và đăng nhập **không yêu cầu xác minh email**.

ML chấm điểm sáu nhãn độc hại; backend áp dụng chính sách để đăng hoặc tạm giữ nội dung. Gemini/LLM soạn brief có dẫn chứng để hỗ trợ moderator quyết định cuối cùng.

## Chọn cách chạy

| Nhu cầu | Cách chạy | Cần chuẩn bị |
| --- | --- | --- |
| Thử trên máy cá nhân | Native, SQLite, baseline TF-IDF, brief demo | Python và Node.js; không cần Docker/API key |
| Chia sẻ link HTTPS tạm | Docker, PostgreSQL mới, MiniLM + TF-IDF, Gemini | Docker, bundle MiniLM và Gemini API key |
| Địa chỉ Vercel cố định | React trên Vercel; backend Docker trên máy cá nhân | Như demo HTTPS, thêm tài khoản/project Vercel |
| Chạy liên tục trên server | PostgreSQL, Redis/Celery, API/ML, Nginx/Caddy | Server, domain/DNS, secrets và backup |

Vercel chỉ lưu giao diện trong cấu hình này. **Máy chạy backend và Docker phải bật** để đăng nhập, đăng bài và kiểm duyệt hoạt động. Mỗi người setup dùng tài khoản, API key, project và dữ liệu riêng của mình.

## Chức năng hiện có

- Đăng ký, đăng nhập, đăng xuất; phân quyền tác giả/moderator/admin.
- Đăng bài, phản hồi nhiều cấp, thích, lưu riêng, repost, tìm kiếm và chia sẻ liên kết.
- Trang cá nhân gồm bài tự đăng và repost; xóa bài/bình luận của mình qua bước xác nhận.
- Bấm bài để mở lớp nổi có bài gốc và phản hồi; liên kết `?post=<id>` khôi phục đúng luồng.
- Báo cáo, thông báo và khiếu nại; hàng đợi kiểm duyệt có bộ lọc, sắp xếp theo thời gian, lịch sử brief/quyết định và audit.
- Lý do xử lý có mẫu và phần moderator tự sửa; job brief có outbox, retry và lease.
- MiniLM có fallback TF-IDF, circuit breaker và thử lại có giới hạn; rule hiện chỉ ghi nhận trong audit.

Nội dung được hỗ trợ là **tiếng Anh, tối đa 1.000 ký tự**. Nội dung chưa xuất bản và phản hồi dưới bài đã ẩn/xóa không xuất hiện công khai.

## Công nghệ và yêu cầu

| Thành phần | Phiên bản / cấu hình trong dự án |
| --- | --- |
| Backend | Python **3.12**, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Frontend | Node.js **22**, React 19, TypeScript 5.7, Vite 6 |
| Dữ liệu / job Docker | PostgreSQL **16**, Redis **7**, Celery |
| Model | TF-IDF + Logistic Regression; MiniLM qua `ML_MODE=distilbert` |
| HTTPS | Cloudflare Quick Tunnel cho demo; Caddy **2** cho domain riêng |
| Kiểm tra | Pytest, Playwright, Ruff **0.14.5**, Prettier |

Python dependencies được khóa tại `requirements/windows.lock`, `requirements/linux.lock`; Docker dùng `requirements/production.lock`. Frontend dùng `frontend/package-lock.json`. Không thay lockfile hệ điều hành khác bằng `pip freeze` từ máy mình.

Docker Desktop/Engine và Compose chỉ cần cho các cách chạy Docker. Mở Docker và chờ `docker info` hoạt động trước khi chạy launcher public.

## 1. Lấy source và cài dependencies

Chạy từ thư mục gốc repository. Ví dụ PowerShell trên Windows:

```powershell
git clone --branch main https://github.com/kmt74/Safe-Space.git
cd Safe-Space
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/windows.lock ruff==0.14.5
npm.cmd --prefix frontend ci
if (-not (Test-Path .env)) { Copy-Item config/.env.example .env }
```

Linux dùng `python3.12 -m venv .venv`, cài `requirements/linux.lock`, thay `.\.venv\Scripts\python.exe` bằng `.venv/bin/python`, `npm.cmd`/`npx.cmd` bằng `npm`/`npx`. Tạo `.env` bằng `test -f .env || cp config/.env.example .env`.

Không đưa `.env*`, API key, mật khẩu, DB, `.vercel/`, `logs/` hoặc backup vào Git. Không dùng biến `VITE_*` để chứa secret vì chúng có thể đi vào JavaScript gửi cho trình duyệt.

## 2. Chạy local nhanh, không cần API key

Sửa `.env` theo cấu hình sau:

```dotenv
APP_ENV=development
DATABASE_URL=sqlite:///./data/safespace.db
WORKER_DATABASE_URL=
JOB_MODE=local
ML_URL=http://127.0.0.1:8001
ML_MODE=baseline
MODEL_DIR=./artifacts/current
ML_FALLBACK_ENABLED=false
ML_SERVICE_TOKEN=replace-with-your-own-random-token
LLM_PROVIDER=demo
COOKIE_SECURE=false
REGISTRATION_ENABLED=true
DEMO_SEED=false
ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Sinh token riêng rồi thay giá trị mẫu `ML_SERVICE_TOKEN` bằng kết quả:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
.\.venv\Scripts\python.exe scripts/local.py
```

Launcher chạy ML, migration/seed policy, API, dispatcher và Vite. Mở **http://localhost:5173**; API docs tại **http://localhost:8000/docs**. `LLM_PROVIDER=demo` tạo brief minh họa, không gọi dịch vụ bên ngoài. DB ở `data/safespace.db`, log ở `logs/`.

Nhấn **Ctrl+C** để dừng. Hoặc chạy nền rồi dừng các tiến trình do launcher tạo:

```powershell
.\.venv\Scripts\python.exe scripts/local.py --detach
.\.venv\Scripts\python.exe scripts/local.py --stop
```

Tạo admin cho DB native bằng CLI nhập mật khẩu tương tác:

```powershell
.\.venv\Scripts\python.exe -m backend.create_admin
```

Tài khoản thường tạo ở giao diện. Nếu bật `DEMO_SEED=true`, seed tạo `author@safespace.local`, `moderator@safespace.local`, `admin@safespace.local` với `DEMO_PASSWORD` trong `.env`; không đổi mật khẩu tài khoản đã có. Không bật demo seed trên bản public.

## 3. Chuẩn bị MiniLM và Gemini cho bản public

Bước này cần cho demo HTTPS, Vercel + backend Docker và server dùng MiniLM.

**Bundle MiniLM không nằm trong Git.** Người setup cần nhận bundle đã bàn giao từ người phụ trách ML. Không thay bằng model Hugging Face bất kỳ: bundle phải có đúng sáu nhãn, thresholds, tokenizer và checksum của release. Baseline TF-IDF tại `artifacts/current/` đã được quản lý trong Git; dataset huấn luyện/đánh giá không kèm theo.

Ví dụ sau khi giải nén và đặt bundle:

```text
artifacts/
  current/
    manifest.json
    model.joblib
  minilm-v1/minilm-v1/       # nhận riêng, không commit
    manifest.json
    config.json
    tokenizer_config.json
    model.safetensors      # hoặc weights theo manifest của bundle
    ...                    # giữ đủ các file đã được seal
```

Kiểm tra bundle, không sửa thủ công model hoặc manifest:

```powershell
.\.venv\Scripts\python.exe scripts/model_release.py verify artifacts/current
.\.venv\Scripts\python.exe scripts/model_release.py verify artifacts/minilm-v1/minilm-v1
```

Tạo API key của mình trong [Google AI Studio](https://aistudio.google.com/docs/get-started). Sửa `.env` theo đường dẫn thực tế; thay hai giá trị Gemini mẫu bằng key và model tài khoản của bạn được phép dùng:

```dotenv
ML_MODE=distilbert
MODEL_DIR=./artifacts/minilm-v1/minilm-v1
ML_FALLBACK_ENABLED=true
ML_FALLBACK_MODEL_DIR=./artifacts/current
LLM_PROVIDER=gemini
GEMINI_API_KEY=replace-with-your-own-key
GEMINI_MODEL=replace-with-your-accessible-model-name
DEMO_SEED=false
```

Mode `distilbert` được dùng trong code để nạp bundle Transformers, bao gồm MiniLM. Docker build target `transformer` có PyTorch/Transformers; native muốn chạy MiniLM cần cài runtime phù hợp bundle ngoài bộ baseline dependencies.

Lần đầu, launcher public đọc model/Gemini từ `.env`, tạo mật khẩu DB/token/admin ngẫu nhiên vào **`.env.demo`**. File này được giữ qua các lần chạy. Sau khi đã tạo, muốn đổi cấu hình Docker thì sửa `.env.demo` (`MODEL_BUNDLE_DIR`, `FALLBACK_MODEL_BUNDLE_DIR`, `GEMINI_API_KEY`, `GEMINI_MODEL`) và chạy lại launcher. Không xóa file để đổi mật khẩu DB đang có.

## 4. Demo miễn phí qua HTTPS, dùng PostgreSQL mới

Sau bước 1 và 3, mở Docker rồi chạy:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py
```

Launcher tạo project `safespace-demo`, PostgreSQL/Redis riêng, migration và admin; không nhập dữ liệu SQLite. URL `https://…trycloudflare.com` được in ra và lưu tại `logs/demo/url.txt`. Không cần mua domain hoặc có tài khoản Cloudflare.

- Mở link HTTPS để đăng ký/đăng nhập, không xác minh email.
- Admin được sinh lần đầu ở `logs/demo/admin.txt`; không chia sẻ file này.
- Cổng `127.0.0.1:18080` là origin nội bộ; dùng HTTPS để kiểm tra đăng nhập với secure cookie.
- Máy và Docker phải bật; [Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) đổi hostname khi tạo lại và không cam kết uptime.

Xem trạng thái hoặc dừng, **giữ dữ liệu DB**:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py --status
.\.venv\Scripts\python.exe scripts/demo.py --stop
```

Không thêm `--volumes` vào lệnh Docker nếu cần giữ dữ liệu. Giữ `.env.demo` cùng các volume DB qua các lần chạy.

## 5. Giao diện trên Vercel, backend trên máy cá nhân

Hoàn thành bước 1 và 3 trước. Cách này dùng cùng PostgreSQL của project `safespace-demo`, giữ dữ liệu khi chuyển từ demo HTTPS sang Vercel. Frontend gọi `/api/*` cùng origin; Vercel proxy về backend qua `BACKEND_ORIGIN`. Backend chỉ phục vụ API, trả 404 cho trang gốc của tunnel.

### Setup Vercel lần đầu

1. Tạo tài khoản Vercel hoặc đăng nhập bằng GitHub.
2. Chọn **tên project riêng**. Ví dụ dưới dùng `thraeds-demo-cua-ban`; thay ở cả hai lệnh. `thraeds.vercel.app` đang thuộc project của nhóm, không phải địa chỉ mặc định cho mọi người clone repo.
3. Đăng nhập CLI, tạo project, link đúng thư mục `frontend`:

```powershell
npx.cmd --yes vercel@66.6.0 login
npx.cmd --yes vercel@66.6.0 project create thraeds-demo-cua-ban
npx.cmd --yes vercel@66.6.0 --cwd frontend link --yes --project thraeds-demo-cua-ban
```

Mở link xác thực do `login` in ra và xác nhận phiên CLI của mình. Nếu project đã có trong tài khoản/team của bạn, bỏ qua `project create`. Không link vào project của người khác. CLI lưu liên kết ở `frontend/.vercel/`; không commit thư mục này hoặc `.env.local` được CLI tạo.

4. Bật backend và deploy production:

```powershell
.\.venv\Scripts\python.exe scripts/deploy_vercel.py --restart-backend
```

Launcher kiểm tra đăng nhập, bật backend, cập nhật biến `BACKEND_ORIGIN` của project đã link, deploy frontend, rồi cập nhật origin được phép của API theo URL Vercel thực tế. Chỉ frontend được upload; model, DB và Gemini key ở máy backend. URL được in ra và lưu tại `logs/vercel/url.txt`.

### Chạy lại, cập nhật và dừng

```powershell
# Sau khi tắt máy, Docker hoặc tunnel
.\.venv\Scripts\python.exe scripts/deploy_vercel.py --restart-backend

# Chỉ cập nhật frontend khi backend/tunnel hiện tại vẫn chạy
.\.venv\Scripts\python.exe scripts/deploy_vercel.py

# Dừng backend, giữ volume PostgreSQL
.\.venv\Scripts\python.exe scripts/demo.py --stop
```

Khi backend tắt, giao diện Vercel vẫn tải được nhưng các chức năng cần API không hoạt động. Tunnel mới có thể đổi URL; chạy launcher để cập nhật kết nối, domain Vercel vẫn giữ nguyên nếu không đổi cấu hình project. Không chạy chế độ `scripts/demo.py` thông thường nếu muốn duy trì backend cho Vercel.

Git push/merge **không tự cập nhật tunnel hoặc model**. Thiết lập bằng CLI hiện chưa kết nối Git repository với Vercel. Nếu tự kết nối Git sau này, đặt Root Directory là `frontend`, Framework là Vite, Build là `npm run build`, Output là `dist`, giữ `BACKEND_ORIGIN` đúng URL backend và không đưa secret vào frontend. Xem [hướng dẫn CLI của Vercel](https://vercel.com/docs/projects/deploy-from-cli).

## 6. Kiểm tra sau khi setup

1. Mở web bằng cửa sổ riêng tư, đăng ký tài khoản rồi tải lại để kiểm tra phiên đăng nhập.
2. Đăng `Thank you for the thoughtful discussion.`; thử thích/lưu/repost, mở bài và phản hồi nhiều cấp.
3. Thử xóa nội dung của mình, đăng xuất rồi đăng nhập lại.
4. Admin/moderator mở hàng đợi, xem brief, chọn lý do và quyết định; tác giả kiểm tra thông báo.
5. Mở `/api/health` trên cùng địa chỉ web. Docker MiniLM + fallback cần `ml_mode=distilbert`, `ml_fallback.ready=true`, `job_mode=celery`. API health không tự chứng minh model chính đang suy luận; ML health có thêm `primary_available`.

Với native, `scripts/check_ai.py` kiểm tra model thật; thêm `--check-llm` gửi một yêu cầu brief thật tới provider khi đã có key/model và chấp nhận dùng quota.

## 7. Dữ liệu, backup và vận hành

| Dữ liệu | Vị trí |
| --- | --- |
| DB native | `data/safespace.db` |
| DB demo/Vercel | Docker volume `safespace-demo_production_postgres` |
| Secrets demo | `.env.demo`, gồm mật khẩu DB/token/key và đường dẫn model |
| Admin ban đầu | `logs/demo/admin.txt`; đổi mật khẩu sau này không tự cập nhật file này |
| URL | `logs/vercel/url.txt`, `logs/demo/url.txt`, `logs/demo/backend-url.txt` |
| Log | `logs/` cho native; Docker logs cho các container `safespace-demo-*` |

Sao lưu DB trước khi nâng schema hoặc chuyển máy, giữ một bản ngoài máy chạy web. Ví dụ PowerShell cho demo/Vercel tạo dump trên container rồi copy file nhị phân ra host, không dùng chuyển hướng `>`:

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
$backupName = 'safespace-demo-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.dump'
docker exec safespace-demo-postgres-1 pg_dump -U ss_owner -Fc -f "/tmp/$backupName" safespace
docker exec safespace-demo-postgres-1 pg_restore --list "/tmp/$backupName"
docker cp "safespace-demo-postgres-1:/tmp/$backupName" "backups/$backupName"
```

Lưu riêng `.env.demo` ở nơi chỉ người quản trị truy cập. Danh sách archive đọc được chưa thay thế diễn tập restore vào DB riêng; xem [OPERATIONS](docs/OPERATIONS.md). SQLite dùng `scripts/sqlite_backup.py`, không dùng công cụ đó cho PostgreSQL. Chuyển SQLite sang PostgreSQL cần nhập/đối soát riêng; launcher hiện tạo DB riêng.

Web chạy liên tục khi tắt máy cá nhân cần backend/model/DB trên server luôn bật. [Stack production](deploy/compose/production.yml) có PostgreSQL, các role DB riêng, Redis/Celery, Nginx và Caddy. Cấu hình đầy đủ, DNS/HTTPS và nghiệm thu ở [deploy/README.md](deploy/README.md). Theo dõi hạn mức/chi phí Gemini của tài khoản đang dùng.

## ML fallback và cấu hình

API nạp sẵn TF-IDF đã kiểm checksum. Khi MiniLM lỗi, fallback dùng chính version/thresholds của baseline; audit lưu `fallback_used` và `primary_error`. Rule chỉ ghi nhận tín hiệu, không tự xuất bản/ẩn nội dung.

| Biến | Ý nghĩa / mặc định |
| --- | --- |
| `ML_FALLBACK_ENABLED`, `ML_FALLBACK_MODEL_DIR` | Bật fallback local cho `ML_MODE=distilbert`, đường dẫn baseline native |
| `ML_CIRCUIT_FAILURES`, `ML_CIRCUIT_COOLDOWN_SECONDS` | 3 lượt lỗi vận hành; tạm ngừng gọi model chính 20 giây, sau đó cho một probe trong mỗi tiến trình |
| `ML_ANALYSIS_RETRY_ENABLED`, `ML_ANALYSIS_MAX_RETRIES`, `ML_ANALYSIS_RETRY_SECONDS` | Thử lại tối đa 3 lần sau 30, 60, 120 giây khi cả hai model không dùng được do lỗi tạm thời |
| `ML_RULES_SHADOW_ENABLED` | `true`: chỉ ghi rule vào audit, không thay quyết định |
| `DATABASE_URL`, `WORKER_DATABASE_URL`, `JOB_MODE`, `REDIS_URL` | Kết nối DB và job; Docker ghi đè theo từng service |
| `ALLOWED_ORIGINS`, `COOKIE_SECURE`, `REGISTRATION_ENABLED` | Origin frontend, cookie HTTPS và quyền đăng ký |
| `MODEL_BUNDLE_DIR`, `FALLBACK_MODEL_BUNDLE_DIR` | Đường dẫn bundle trên host Docker; native dùng `MODEL_DIR`, `ML_FALLBACK_MODEL_DIR` |
| `LLM_PROVIDER` | `demo`, `gemini`, `anthropic`; demo/Vercel Docker hiện dùng Gemini |
| `BACKEND_ORIGIN` | URL HTTPS backend ở Vercel; không thêm `/api`, không chứa secret |

Nội dung đang thử lại vẫn kín ở `PENDING_ANALYSIS`, chưa tạo ca cho mod. Hết lượt lỗi thì chuyển `UNANALYZED`; lỗi đầu vào/quyền/chính sách không được coi an toàn. Migration `007` lưu lịch/số lượt vào DB; dispatcher phải chạy để phục hồi. Không tự đổi ngưỡng vì dịch vụ lỗi.

Mẫu đầy đủ ở [config/.env.example](config/.env.example). Đánh giá fallback dùng `scripts/evaluate_fallback.py` với validation/test đúng checksum trong `evaluation/data_protocol.json`; output là đề xuất, không tự sửa artifact/ngưỡng đang dùng.

## Kiểm tra code và build

```powershell
.\.venv\Scripts\python.exe -m ruff check
.\.venv\Scripts\python.exe -m ruff format --check
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run format:check
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe scripts/check_compose.py
.\.venv\Scripts\python.exe scripts/test_pg_roles.py
```

Build gồm TypeScript và Vite, output `frontend/dist/`. `vite preview` chỉ xem bundle, không chạy backend. Compose validation không khởi động stack; PG role tests cần Docker và DB test riêng. Pytest mặc định loại nhóm integration, thiếu DSN thì skip role tests; không tính skip là PASS. CI: [.github/workflows/ci.yml](.github/workflows/ci.yml).

Kiểm thử trình duyệt; Windows có thể đặt `$env:PLAYWRIGHT_CHANNEL='msedge'` để dùng Edge đã cài:

```powershell
Push-Location frontend
npx.cmd playwright install chromium
$env:PLAYWRIGHT_START_SERVER='1'
$env:TEST_BASE_URL='http://127.0.0.1:15173'
npx.cmd playwright test e2e/product.spec.ts
Remove-Item Env:PLAYWRIGHT_START_SERVER
Remove-Item Env:TEST_BASE_URL
Pop-Location
.\.venv\Scripts\python.exe scripts/test_accounts_e2e.py
```

Runner account E2E dùng API/DB tạm, Vite ở 18100/15173; không chạy cùng test mock trên 15173. Integration/race Docker: `scripts/test-integration.ps1`, `scripts/test-pg-races.ps1`; không dùng DB người dùng cho test phá hủy.

## Xử lý lỗi thường gặp

| Hiện tượng | Cách kiểm tra |
| --- | --- |
| `Missing model bundle` / `Expected distilbert bundle` | Nhận đúng MiniLM bundle; `MODEL_DIR` trỏ tới thư mục có `manifest.json`, không phải thư mục ZIP ngoài cùng |
| `.env` đổi nhưng Docker vẫn dùng cấu hình cũ | Sau lần tạo đầu tiên, sửa `.env.demo` và chạy lại launcher |
| Vercel báo chưa link / không tìm thấy project | Tạo project trong tài khoản/team của mình, link thư mục `frontend`; kiểm tra `npx vercel whoami` |
| Giao diện tải nhưng API 502/503 hoặc không đăng nhập được | Bật Docker/backend; chạy `scripts/deploy_vercel.py --restart-backend` để cập nhật tunnel/origin |
| `Origin không được phép` | Dùng domain production in từ launcher; preview URL khác không tự được cấp quyền |
| ML health degraded | Xem log ML và bundle/checksum/runtime; baseline vẫn có thể phục vụ fallback |
| Brief đang chờ/lỗi | Xem worker/dispatcher, Gemini key/model/quota; moderator vẫn có thể xử lý thủ công |
| Cổng 5173/8000/8001 hoặc 18080 bận | Dừng đúng instance đang dùng cổng; không reset/clean DB để xử lý lỗi cổng |
| Test thiếu browser | Cài Chromium hoặc chọn Edge; giữ 15173/18100 trống cho runner |

## Cấu trúc và đóng góp

| Thư mục | Nội dung |
| --- | --- |
| `backend/`, `ml_service/` | API, tài khoản, kiểm duyệt, jobs và inference |
| `frontend/` | React/TypeScript, Vercel routing, Nginx và Playwright |
| `config/`, `requirements/`, `migrations/` | Cấu hình mẫu, lockfiles và schema |
| `deploy/` | Compose, Dockerfile backend, Caddy và quyền PostgreSQL |
| `scripts/`, `tests/` | Launcher, deploy, backup/release, đánh giá và kiểm thử |
| `artifacts/current/` | Baseline đã bàn giao; MiniLM và dataset nhận riêng |
| `docs/`, `evaluation/`, `training/` | Vận hành, kế hoạch, đánh giá và huấn luyện |

Tuân thủ [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), dùng đúng lockfile và kiểm tra phần bị ảnh hưởng trước khi gửi thay đổi. Không sửa tay artifact/file sinh tự động hoặc đưa secret vào commit. [docs/reports/](docs/reports/) là bằng chứng lịch sử, không thay nghiệm thu release hiện tại. Repository chưa có tệp `LICENSE` hoặc `CONTRIBUTING` riêng.
