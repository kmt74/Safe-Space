# thraeds · SafeSpace

Mạng xã hội thử nghiệm có kiểm duyệt nội dung tiếng Anh, thuộc **Chủ đề 2 — Nhóm 4**. Giao diện dùng tên **thraeds**; tên dịch vụ và database vẫn là SafeSpace. Đăng ký và đăng nhập **không yêu cầu xác minh email**.

ML chấm điểm sáu nhãn độc hại; backend áp dụng chính sách để đăng hoặc tạm giữ nội dung. Gemini/LLM soạn brief có dẫn chứng để hỗ trợ moderator quyết định cuối cùng.

## Chạy lại local trên máy đã setup

Nếu đã có `.venv`, `frontend/node_modules`, `.env` và model, không cần cài lại dependencies. Khi cập nhật backend/schema, dừng instance do launcher tạo, sao lưu DB rồi chạy lại. Ví dụ dưới dành cho SQLite mặc định `data/safespace.db`; nếu `DATABASE_URL` trỏ nơi khác, dùng đúng đường dẫn hoặc cách backup PostgreSQL ở phần 7.

```powershell
.\.venv\Scripts\python.exe scripts/local.py --stop
$localBackup = 'backups/local-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.db'
.\.venv\Scripts\python.exe scripts/sqlite_backup.py backup --source data/safespace.db --output $localBackup
if ($LASTEXITCODE -ne 0) { throw 'Backup thất bại; chưa khởi động bản mới.' }
.\.venv\Scripts\python.exe scripts/local.py
```

Launcher tự cập nhật migration rồi mở các dịch vụ; truy cập **http://localhost:5173**. Nó giữ cấu hình hiện có trong `.env`, gồm lựa chọn model và LLM. Nếu cổng vẫn bận sau `--stop`, kiểm tra instance chạy bằng terminal/Docker khác; lệnh này chỉ dừng tiến trình được launcher ghi nhận.

## Chạy lại trên máy đã setup Vercel

Nếu máy đã có `.venv`, `.env.demo`, bundle model và project liên kết ở `frontend/.vercel/`, mở Docker Desktop, chờ `docker info` chạy được rồi dùng PowerShell tại thư mục gốc:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py --status
# Sao lưu PostgreSQL theo phần 7 trước khi cập nhật code/schema.
.\.venv\Scripts\python.exe scripts/deploy_vercel.py --restart-backend
```

Lệnh thứ hai rebuild backend, chạy migration/quyền DB, tạo lại tunnel và deploy frontend vào project Vercel đang liên kết. Mở URL được in sau khi hoàn tất. Giữ nguyên `.env.demo` và volume PostgreSQL để tiếp tục dùng tài khoản/bài viết cũ. Sau lần tạo đầu tiên, Docker đọc cấu hình model/key từ `.env.demo`; sửa `.env` không tự cập nhật stack này.

Kiểm tra demo public sau deploy (cần browser Playwright đã cài):

```powershell
$env:PLAYWRIGHT_CHANNEL='msedge'
.\.venv\Scripts\python.exe scripts/test_vercel_demo.py --base-url https://thraeds.vercel.app
```

Smoke này dùng ML/Gemini thật, tạo một tài khoản thử, đăng hai bài, kiểm duyệt và khiếu nại qua UI; tự xóa các bài của tài khoản thử khi kết thúc. Có gọi Gemini và dùng quota của cấu hình hiện có. [Kết quả kiểm thử và lỗi đã sửa ngày 27/11](docs/reports/vercel-demo-2026-11-27.md).

Muốn thử riêng trên máy, dùng phần 1–2 bên dưới. Cách native mặc định dùng SQLite riêng, nên tài khoản và bài viết có thể khác bản PostgreSQL/Vercel. Không chạy đồng thời hai dịch vụ cùng chiếm cổng 8000, 8001 hoặc 5173.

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
- Cảnh báo spam theo tài khoản, bằng chứng được gom theo đợt; moderator xem lịch sử, cảnh cáo hoặc cấm đăng/phản hồi 1, 3, 6, 24 giờ; người dùng có thể khiếu nại.

Nội dung được hỗ trợ là **tiếng Anh, tối đa 1.000 ký tự**. Nội dung chưa xuất bản và phản hồi dưới bài đã ẩn/xóa không xuất hiện công khai.

## Công nghệ và yêu cầu

| Thành phần | Phiên bản / cấu hình trong dự án |
| --- | --- |
| Backend | Python **3.12**, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Frontend | Node.js **22**, React 19, TypeScript 5.7, Vite 6 |
| Dữ liệu / job Docker | PostgreSQL **16**, Redis **7**, Celery |
| Model | TF-IDF + Logistic Regression; MiniLM qua `ML_MODE=transformer` |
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
RATE_LIMIT_BACKEND=memory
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
ML_MODE=transformer
MODEL_DIR=./artifacts/minilm-v1/minilm-v1
ML_FALLBACK_ENABLED=true
ML_FALLBACK_MODEL_DIR=./artifacts/current
LLM_PROVIDER=gemini
GEMINI_API_KEY=replace-with-your-own-key
GEMINI_MODEL=replace-with-your-accessible-model-name
DEMO_SEED=false
```

Mode `transformer` nạp bundle Transformers, bao gồm MiniLM. Tên cũ `distilbert` được nhận như alias trong env, manifest và phản hồi ML cũ; runtime/API dùng tên chuẩn `transformer`. Manifest đã seal được giữ nguyên để bảo toàn release ID và checksum. Docker build target `transformer` có PyTorch/Transformers; native muốn chạy MiniLM cần cài runtime phù hợp bundle ngoài bộ baseline dependencies. Khởi động lại cả API, ML và worker sau khi đổi mode.

Lần đầu, launcher public đọc cấu hình AI từ `.env` (biến shell được ưu tiên), chuyển đường dẫn bundle sang đường dẫn tuyệt đối trên host và tạo mật khẩu DB/token/admin riêng trong **`.env.demo`**. Các lần khởi động sau giữ nguyên file này. Muốn đồng bộ lựa chọn ML, provider/model LLM, fallback và các giới hạn AI từ `.env` mà giữ mật khẩu DB/token/admin, chạy:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py --sync-ai-env
```

Lệnh chỉ cập nhật cấu hình, không khởi động hoặc deploy. Sau đó chạy lại launcher đang dùng để áp dụng. Có thể sửa trực tiếp `.env.demo` nếu cần cấu hình Docker riêng; không xóa file này để đổi mật khẩu DB đang có. Khi dùng Compose trực tiếp, truyền `--env-file` tới đúng file; `MODEL_BUNDLE_DIR`/`FALLBACK_MODEL_BUNDLE_DIR` phải là đường dẫn host tuyệt đối. Launcher tự chuyển từ `MODEL_DIR`/`ML_FALLBACK_MODEL_DIR` khi không có override host.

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
5. Mở `/api/health` trên cùng địa chỉ web. Docker MiniLM + fallback cần `ml_mode=transformer`, `ml_fallback.ready=true`, `job_mode=celery`. API health không tự chứng minh model chính đang suy luận; ML health có thêm `primary_available`.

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
| `ML_FALLBACK_ENABLED`, `ML_FALLBACK_MODEL_DIR` | Bật fallback local cho `ML_MODE=transformer`, đường dẫn baseline native |
| `ML_CIRCUIT_FAILURES`, `ML_CIRCUIT_COOLDOWN_SECONDS` | 3 lượt lỗi vận hành; tạm ngừng gọi model chính 20 giây, sau đó cho một probe trong mỗi tiến trình |
| `ML_ANALYSIS_RETRY_ENABLED`, `ML_ANALYSIS_MAX_RETRIES`, `ML_ANALYSIS_RETRY_SECONDS` | Thử lại tối đa 3 lần sau 30, 60, 120 giây khi cả hai model không dùng được do lỗi tạm thời |
| `ML_RULES_SHADOW_ENABLED` | `true`: chỉ ghi rule vào audit, không thay quyết định |
| `DATABASE_URL`, `WORKER_DATABASE_URL`, `JOB_MODE`, `REDIS_URL` | Kết nối DB và job; Docker ghi đè theo từng service |
| `ALLOWED_ORIGINS`, `COOKIE_SECURE`, `REGISTRATION_ENABLED` | Origin frontend, cookie HTTPS và quyền đăng ký |
| `MODEL_BUNDLE_DIR`, `FALLBACK_MODEL_BUNDLE_DIR` | Đường dẫn bundle trên host Docker; native dùng `MODEL_DIR`, `ML_FALLBACK_MODEL_DIR` |
| `LLM_PROVIDER` | `demo`, `gemini`, `anthropic`, `openrouter`; local và Docker cùng đọc từ env, public cần provider thật |
| `GEMINI_MODEL`, `ANTHROPIC_MODEL`, `LLM_MODEL` | Model chính cho Gemini, Anthropic, OpenRouter tương ứng; không có tên model thật mặc định |
| `LLM_FALLBACK_PROVIDER`, `LLM_FALLBACK_MODEL` | Cùng để trống để tắt; bật bằng provider khác provider chính, model cụ thể và API key của provider đó |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` | Key theo provider; production/SQLite Docker chỉ cấp key cho worker tạo brief |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_OUTPUT_TOKENS`, `LLM_MAX_INPUT_CHARS` | Timeout mỗi lần gọi và giới hạn đầu ra/đầu vào, được truyền tới worker |
| `JOB_LEASE_SECONDS` | Lease phục hồi tối thiểu; timeout Celery, lease thực tế và Redis visibility được tính theo timeout của chuỗi provider chính/dự phòng |
| `BACKEND_ORIGIN` | URL HTTPS backend ở Vercel; không thêm `/api`, không chứa secret |

Nội dung đang thử lại vẫn kín ở `PENDING_ANALYSIS`, chưa tạo ca cho mod. Hết lượt lỗi thì chuyển `UNANALYZED`; lỗi đầu vào/quyền/chính sách không được coi an toàn. Migration `007` lưu lịch/số lượt vào DB; dispatcher phải chạy để phục hồi. Không tự đổi ngưỡng vì dịch vụ lỗi.

Mẫu đầy đủ ở [config/.env.example](config/.env.example). Đánh giá fallback dùng `scripts/evaluate_fallback.py` với validation/test đúng checksum trong `evaluation/data_protocol.json`; output là đề xuất, không tự sửa artifact/ngưỡng đang dùng.

Fallback LLM thử provider chính rồi provider dự phòng trong cùng attempt khi lỗi mạng/HTTP hoặc đầu ra không hợp lệ. Cả hai đều qua cùng lớp kiểm tra dữ liệu, schema, quote và policy. Hết attempt thì báo admin, moderator vẫn có thể xử lý thủ công. `scripts/check_ai.py` dùng provider đã chọn trong env, hỗ trợ cả OpenRouter; `--check-llm` có thể gọi thêm fallback và dùng quota của cả hai provider. Thiếu model/key hoặc fallback cấu hình dở dang được launcher báo trước khi ghi `.env.demo`; không tự chọn model thay thế hoặc dùng bản demo khi provider thật lỗi.

Kiểm tra cấu hình ở launcher không chặn luồng moderator của API đang chạy: thiếu model vẫn cho mở ca và quyết định thủ công; worker đánh dấu brief `FAILED / LLM_NOT_CONFIGURED`. Sau khi sửa cấu hình, moderator yêu cầu tạo lại brief sẽ có job mới dùng lựa chọn hiện tại, giữ nguyên job lỗi trong lịch sử.

## Chống spam và hạn chế tài khoản

Vào **Kiểm duyệt → Cảnh báo spam** để xem danh sách gọn các đợt đang chờ, đã xử lý và khiếu nại tài khoản. Bấm **Xem hồ sơ** để mở popup với ba tab **Bằng chứng · Quyết định · Lịch sử**. Nút **Nghi spam · Xem hồ sơ** ở bình luận trong hàng đợi hoặc chi tiết ca mở thẳng đúng cảnh báo, giữ nguyên ca đang xem khi đóng popup. Cảnh báo là nghi ngờ, không phải kết luận vi phạm.

Luồng gửi: xác thực → trả kết quả cũ nếu cùng idempotency key → kiểm tra cấm/hạn mức → kiểm tra spam → cache/ML. Mặc định, lần gửi thứ 3 có nội dung lặp trong 120 giây, lần thứ 8 trong 60 giây, hoặc 3 nội dung bị model giữ lại trong 120 giây mở một cảnh báo chung. Chuẩn hóa chữ/Unicode chỉ dùng nhận diện gửi lặp, không dùng sao chép kết luận toxic. Cửa sổ tính lại sau khi mod đóng đợt; xóa bình luận không xóa bằng chứng đã liên kết.

Bình luận chạm ngưỡng và các lượt sau vẫn đi qua cache/ML theo luồng bình thường: nội dung phù hợp được đăng, nội dung bị model gắn cờ tạo ca kiểm duyệt; brief LLM vẫn tạo khi mod mở ca. Cảnh báo spam không tự giữ nội dung hoặc bỏ qua ML/LLM. Tối đa 20 nội dung được lấy mẫu làm bằng chứng cho mỗi đợt; đủ mẫu không chặn các lượt gửi tiếp theo. Chỉ quyết định **cấm** của moderator mới chặn bài viết/phản hồi mới của tài khoản trước khi gọi ML. Hạn mức gửi và ngân sách tài nguyên chung vẫn áp dụng cho mọi tài khoản; quá hạn mức trả `429`/thử lại, không phải kết luận spam. Đóng cảnh báo hoặc cấm tài khoản không tự duyệt/ẩn nội dung đã nhận.

Moderator chọn cảnh cáo, đóng cảnh báo không phải spam, cấm 1/3/6/24 giờ hoặc gỡ cấm sớm, nhập lý do gửi người dùng và xác nhận. Thời hạn lưu trong PostgreSQL/SQLite; kiểm tra ở backend cho mọi bài viết và mọi cấp phản hồi, tự hết hiệu lực khi đến hạn. Người bị cấm vẫn đăng nhập, đọc, xóa nội dung của mình và khiếu nại được. Vào **Hoạt động → Lịch sử xử lý tài khoản** để đọc lý do và gửi khiếu nại cho từng cảnh cáo/lệnh cấm. Hủy lệnh cấm cũ không gỡ nhầm lệnh mới; lịch sử vẫn giữ quyết định gốc cùng kết quả khiếu nại.

| Nhóm cấu hình | Mặc định |
| --- | --- |
| `SPAM_ENABLED`, `SPAM_WINDOW_SECONDS` | `true`, 120 giây; tắt phát hiện không hủy lệnh cấm/cảnh báo hiện có |
| `SPAM_DUPLICATE_THRESHOLD`, `SPAM_BURST_THRESHOLD`, `SPAM_TOXIC_THRESHOLD` | 3 lần lặp, 8 lượt/60 giây, 3 kết quả model giữ lại |
| `SPAM_EVIDENCE_LIMIT` | Tối đa 20 mẫu bằng chứng/đợt, không phải giới hạn số bình luận được tiếp nhận |
| `SUBMISSION_PER_MINUTE`, `SUBMISSION_PER_TEN_MINUTES` | 10/phút và 20/10 phút/tài khoản, tính chung bài viết và phản hồi |
| `SUBMISSION_GLOBAL_PER_MINUTE`, `PENDING_PER_USER`, `PENDING_GLOBAL_LIMIT` | 300 lượt mới/phút toàn hệ thống; tối đa 10 nội dung chờ phân tích/tài khoản, 500 nội dung chờ toàn hệ thống |
| `ML_MAX_CONCURRENT`, `ML_CALLS_PER_MINUTE` | 2 lượt phân tích đồng thời; 120 lần thực thi model/phút, gồm retry và TF-IDF dự phòng |
| `PREDICTION_CACHE_SECONDS` | 3600 giây; cache theo đầu vào chính xác và release, vẫn áp dụng policy hiện tại |
| `LLM_MAX_CONCURRENT`, `LLM_CALLS_PER_MINUTE`, `LLM_CALLS_PER_DAY` | 2 đồng thời, 10/phút, 200/24 giờ; cửa sổ bắt đầu từ lượt đầu, không phải ngày lịch |
| `LLM_MAX_OUTPUT_TOKENS`, `LLM_MAX_INPUT_CHARS` | 1600 token đầu ra và 80000 ký tự snapshot đầu vào; không phải hạn mức chi phí bằng tiền |

Các ngưỡng là cấu hình khởi đầu, cần theo dõi hạn chế nhầm và tải thực tế. Bộ đếm dùng các cửa sổ cố định bắt đầu ở lượt đầu. Redis chia sẻ hạn mức/cache/lease giữa các API và worker; bộ nhớ trong tiến trình chỉ dành cho development. Redis lỗi thì không bỏ qua bảo vệ để gọi model vô hạn. Quá tải ML giữ nội dung kín ở `PENDING_ANALYSIS`, không đổ thêm ca cho mod; dispatcher thử lại. Hết hạn mức LLM hiển thị `LLM_RESOURCE_LIMIT`, mod vẫn quyết định thủ công và có thể thử tạo brief lại sau. Không dùng LLM để phát hiện spam hoặc tự cấm tài khoản.

Migration mới nhất là **010**, hợp nhất nhánh retention `008` và nhánh spam `008_spam` → `009` về một head. Nó hỗ trợ cả DB retention `008` lẫn bản local đã ghi spam là `008`/`009`, giữ dữ liệu và bổ sung `deleted_at` nếu thiếu. Migration `009` đưa nội dung `SPAM_HELD` từ cơ chế cũ về `PENDING_ANALYSIS` để dispatcher xử lý bình thường; bằng chứng, lệnh cấm và quyết định nội dung khác được giữ nguyên. Khi cập nhật bản cài đang chạy, sao lưu DB rồi chạy `.\.venv\Scripts\python.exe scripts/init_db.py` và khởi động lại API/dispatcher/worker; lệnh này cũng cấp quyền bảng/cột mới khi chạy bằng owner PostgreSQL. Docker dùng service `init` với cấu hình `.env`/`.env.demo` tương ứng như phần setup, sau đó rebuild/recreate các service ứng dụng và build/deploy lại frontend. Không chạy test vào DB đang sử dụng.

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
| `Missing model bundle` / `Expected transformer bundle` | Nhận đúng MiniLM bundle; `MODEL_DIR` trỏ tới thư mục có `manifest.json`, không phải thư mục ZIP ngoài cùng |
| `.env` đổi nhưng Docker vẫn dùng cấu hình cũ | Chạy `scripts/demo.py --sync-ai-env` rồi chạy lại launcher, hoặc sửa trực tiếp `.env.demo` |
| Vercel báo chưa link / không tìm thấy project | Tạo project trong tài khoản/team của mình, link thư mục `frontend`; kiểm tra `npx vercel whoami` |
| Giao diện tải nhưng API 502/503 hoặc không đăng nhập được | Bật Docker/backend; chạy `scripts/deploy_vercel.py --restart-backend` để cập nhật tunnel/origin |
| `Origin không được phép` | Dùng domain production in từ launcher; preview URL khác không tự được cấp quyền |
| ML health degraded | Xem log ML và bundle/checksum/runtime; baseline vẫn có thể phục vụ fallback |
| Brief đang chờ/lỗi | Xem worker/dispatcher, Gemini key/model/quota; moderator vẫn có thể xử lý thủ công |
| Cổng 5173/8000/8001 hoặc 18080 bận | Dừng đúng instance đang dùng cổng; không reset/clean DB để xử lý lỗi cổng |
| Local không có tài khoản/bài viết như bản Vercel | Native mặc định dùng SQLite; Vercel dùng PostgreSQL của `safespace-demo`. Kiểm tra đúng cách chạy và DB, không tạo lại volume hoặc đổi mật khẩu DB để sửa lỗi đăng nhập |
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
