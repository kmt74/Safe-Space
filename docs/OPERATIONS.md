# SafeSpace

Ứng dụng hỗ trợ kiểm duyệt bình luận tiếng Anh: mô hình phân loại sáu nhãn độc hại, LLM tạo brief có dẫn chứng, moderator quyết định cuối cùng. Dự án thuộc **Chủ đề 2 — Nhóm 4**.

Tài liệu này hướng dẫn kiến trúc, cài đặt, kiểm thử và vận hành. [PLAN.md](PLAN.md) ghi việc còn lại, phân công 4 người và điều kiện nghiệm thu; [DEVELOPMENT.md](DEVELOPMENT.md) ghi quy ước mã nguồn và release.

Các cấu hình Docker nằm trong [`deploy/compose/`](../deploy/README.md). Chạy lệnh từ thư mục gốc repo: SQLite cho local, PostgreSQL cho production; bộ kiểm thử và hộp thư thử có cấu hình riêng.

## 1. Trạng thái hiện tại

- Đã có đăng nhập/phân quyền, đăng bình luận, publish/hold, report, quyết định kèm lý do, notification, appeal, policy version và audit.
- Baseline **TF-IDF word/char + Logistic Regression** và **Gemini thật** đang được dùng trong stack local SQLite. Production dùng PostgreSQL với ba role owner/API/worker.
- Đã bổ sung strict ML contract/version, retry chống trùng, truy cập comment cũ, phân trang, lịch sử brief và pin provider/model/prompt theo job.
- Có code huấn luyện DistilBERT, release/checksum, backup/restore, quản lý tài khoản và cấu hình production. **Chưa có bundle DistilBERT, đánh giá nghiệm thu đầy đủ hoặc triển khai domain thật.**

Trạng thái tích hợp **16/11/2026**; kết quả lịch sử được ghi rõ ngày và phạm vi:

| Kiểm tra | Kết quả | Phạm vi |
| --- | --- | --- |
| Pytest | 91 passed ngày 16/11; chạy lại parity/integrity 7/7 passed | Suite bỏ qua 6 PG role tests và loại 257 integration cases; sau bổ sung regression có tổng 7 PG role tests chưa chạy |
| Playwright `product.spec.ts` | 3 passed trên Edge ngày 16/11 | API mock, có kiểm tra mobile overflow |
| Frontend | Build PASS ngày 16/11 | TypeScript + Vite |
| PostgreSQL race | 240/240 passed ngày 14/11 | Nghiệm thu đủ RACE-01–07 từ nhánh thao; [log gốc](../docs/reports/pg-races/2026-11-14.txt) |
| PostgreSQL roles/workflow | 6/6 role tests và smoke PASS theo báo cáo nhánh BE ngày 14/11 | Có bổ sung regression cho dispatcher lease recovery trong lần merge |
| Baseline parity | 50/50 mẫu PASS ngày 16/11 | Max diff 0.0, cùng release; dịch vụ ML HTTP riêng tại loopback |
| Rollback code SQLite | PASS ngày 16/11 | Code `7baec88` đăng nhập/submit trên bản sao schema `003`; hash snapshot nguồn giữ nguyên; ML demo |
| Production | PostgreSQL trong `deploy/compose/production.yml` | Chưa deploy/DNS/cấp certificate/backup off-site hoặc nghiệm thu HTTPS thật |

Manifest baseline lưu **test recall 83,97%**, **ML-review rate 11,40%**; chưa tái tính vì thiếu CSV. Recall còn dưới mục tiêu 85%. Chưa có bằng chứng brief phù hợp ≥90% hoặc routing p95 ≤3 giây. Các test xanh không thay thế đánh giá chất lượng trong PLAN.

Nhánh ML đã bổ sung validator, evaluator, comparator, notebook và [báo cáo so sánh](../evaluation/ml_comparison_report.md), nhưng checkout hiện tại chưa có CSV test, predictions/metrics gốc hoặc bundle `artifacts/distilbert-v1` để tái kiểm chứng. Báo cáo có số recall DistilBERT không thống nhất giữa phần diễn giải (84,28%) và bảng (84,35%); cả hai đều dưới 85%, nên chưa coi ML-03/04 là nghiệm thu đạt.

Mục tiêu bàn giao theo yêu cầu cập nhật 16/11 là **website công khai cho mọi người sử dụng**. [docs/PLAN.md](../docs/PLAN.md) tập trung vào các requirement ngoài ML, cách kiểm chứng bằng test/đánh giá người dùng/host thật và lộ trình staging → production → đăng ký tự phục vụ. [Ma trận nghiệm thu](../evaluation/acceptance.csv) theo dõi 50 mục yêu cầu/kiến trúc/giá trị người dùng và 10 mục public-release, kèm công cụ, môi trường, tiêu chí PASS và evidence cần lưu. Phần train/đánh giá ML do người phụ trách khác bàn giao; đội web kiểm tích hợp runtime. Nhánh `kmt` đã có code và UI xác minh email/reset/đổi mật khẩu/quản lý phiên; production mặc định vẫn tắt đăng ký, còn chờ SMTP/domain thật, quota chi phí LLM và alert/backup ngoài host hoàn chỉnh; chưa coi cấu hình Compose hiện có là bản public đã nghiệm thu.

Lần kiểm tra 16/11: Docker daemon không phản hồi trong 15 giây; chưa chạy lại 17 SQLite integration cases, 240 PostgreSQL race cases hoặc 7 PostgreSQL role tests. Cả năm cấu hình Compose (local PostgreSQL, local SQLite, production SQLite, production PostgreSQL, integration) validate PASS. Bản merge bổ sung quyền `lease` cho API/dispatcher PostgreSQL để khôi phục worker hết hạn; regression quyền DB cần chạy khi có stack PostgreSQL riêng.

## 2. Kiến trúc và luồng xử lý

```mermaid
flowchart LR
    Web["C1 · React/TypeScript"] --> API["C2 · FastAPI"]
    API -->|predict HTTP| ML["C3 · ML Inference"]
    ML -->|scores + versions| API
    API --> DB["C7 · DB: comments, cases, jobs, outbox"]
    DB --> Dispatcher[Dispatcher]
    Dispatcher -->|job_id| Redis["C4 · Redis"]
    Redis --> Worker["C5 · Celery Worker"]
    Worker <-->|brief request/result| LLM["C6 · Gemini adapter"]
    Worker -->|validated brief| DB
    Training["C8 · Training"] --> Artifacts["C9 · Versioned bundle"]
    Artifacts --> ML
    Artifacts --> API
```

1. API commit comment ở `PENDING_ANALYSIS` trước khi gọi ML; response phải khớp content/model/threshold/mode và fingerprint release.
2. Backend áp thresholds và policy: publish, hold hoặc `UNANALYZED` để review thủ công khi phân tích lỗi. Review queue nằm trong **DB**, Redis dùng cho job tạo brief.
3. Mở case tạo snapshot và outbox trong transaction; dispatcher gửi `job_id`; worker claim job, gọi LLM và kiểm tra schema/quote/clause trước khi lưu. Có lease/retry/dedupe và đánh dấu kết quả cũ khi context đổi.
4. Moderator đọc nguồn và quyết định với reason/version; status, decision, audit và notification được commit cùng nhau. LLM không có quyền quyết định cuối. Tác giả có thể appeal quyết định ẩn.

**So với bản kiến trúc:** C3 hiện dùng baseline, chưa hoàn thành DistilBERT đã chọn. Chế độ local SQLite là lựa chọn phát triển; Compose PostgreSQL dùng ba role DB riêng và là cấu hình production hiện tại. Gemini qua adapter phù hợp lựa chọn provider. Admin được review như moderator; `assigned_to` ghi người mở gần nhất, không khóa độc quyền.

## 3. Chạy local bằng Docker — baseline + Gemini + SQLite

Yêu cầu **Docker Desktop** đang chạy. Cách này không cần cài Python/Node trên host. Baseline đã được lưu tại `artifacts/current`; dataset và Gemini key không kèm repo.

**Bước 1 — Chuẩn bị cấu hình.** Tại thư mục repo, chỉ tạo `.env` nếu chưa có:

```powershell
if (-not (Test-Path .env)) { Copy-Item config/.env.example .env }
```

Điền trực tiếp trong `.env`; giữ key/model hiện có nếu đã cấu hình:

```dotenv
ML_MODE=baseline
MODEL_DIR=./artifacts/current
LLM_PROVIDER=gemini
GEMINI_API_KEY=your-key-on-this-machine
GEMINI_MODEL=your-accessible-model-id
ML_SERVICE_TOKEN=your-random-service-token-at-least-32-characters
DEMO_SEED=false
```

Các giá trị `your-...` là placeholder cần thay. Token nội bộ phải giống giữa API và ML. `.env` bị bỏ qua Git; không đặt secret trong biến `VITE_*`. `deploy/compose/sqlite.yml` cố định baseline/Gemini/Celery và tắt seed, chỉ worker nhận Gemini key.

**Bước 2 — Khởi động.** Dừng bản native trước nếu đang dùng cùng cổng/DB:

```powershell
.\scripts/start-local.ps1 -Stop
docker compose --env-file .env -f deploy/compose/sqlite.yml up --build -d
docker compose --env-file .env -f deploy/compose/sqlite.yml ps
```

| Dịch vụ | Địa chỉ |
| --- | --- |
| Web | http://localhost:8080 |
| API docs / health | http://localhost:8000/docs · http://localhost:8080/api/health |
| ML health | http://localhost:8001/health |

DB nằm tại `data/safespace.db`, Redis có volume riêng; `init` chạy migration tới `004`. Không chạy native và Docker cùng DB/cổng. Các thao tác thường dùng:

```powershell
docker compose --env-file .env -f deploy/compose/sqlite.yml logs -f api dispatcher worker
docker compose --env-file .env -f deploy/compose/sqlite.yml exec api python -m backend.create_admin
docker compose --env-file .env -f deploy/compose/sqlite.yml down
```

Dùng tài khoản hiện có hoặc tạo admin thật qua CLI. `DEMO_SEED=false` không xóa tài khoản/dữ liệu đã tồn tại; đổi `DEMO_PASSWORD` không đổi mật khẩu tài khoản cũ. `down` giữ dữ liệu; không dùng `down -v` nếu cần giữ volumes.

### Stack kiểm thử tích hợp

Stack riêng trong `deploy/compose/test.yml` dùng SQLite và Redis volumes độc lập, ML demo, Celery và LLM HTTP mock; không dùng `.env`, DB ứng dụng hay API key thật. API kiểm thử mở tại http://localhost:18000. `init` chạy migration và seed policy, không tạo tài khoản demo.

Chạy trọn vòng setup, test và cleanup bằng PowerShell:

```powershell
.\scripts\test-integration.ps1
```

Script xóa trước trạng thái cũ của riêng Compose project `safespace-test`, dựng/chờ stack khỏe, chạy integration test, rồi luôn dừng stack và xóa DB/Redis volumes test (kể cả khi test fail). Cần có Docker Desktop đang chạy và `.venv` đã cài dependencies. Để debug thủ công mà giữ stack, dùng `docker compose -f deploy/compose/test.yml up --build -d`, xem bằng `docker compose -f deploy/compose/test.yml logs -f api ml dispatcher worker llm-mock`, rồi dọn bằng `docker compose -f deploy/compose/test.yml down -v`.

Test tự đăng ký author dùng một lần, đăng comment để ML tạo case, mở case bằng moderator test, rồi poll brief đến khi worker/Celery hoàn tất qua LLM mock. `init` tạo riêng các tài khoản moderator và admin chỉ dùng trong SQLite test. `api`, `worker`, `dispatcher` và `init` cùng mount volume SQLite `test_data`; không đổi project/volume thành volume của môi trường ứng dụng.

Fault-injection matrix (`tests/integration/test_fault_injection.py`) bao gồm ML down/slow/schema sai, thiếu policy, Redis stop/restart, worker chết sau claim, LLM 429/503/timeout/JSON sai và DB lỗi trước/sau commit. ML/LLM test controls chỉ bind loopback ở cổng 19001/19002; lease ngắn chỉ cấu hình cho Compose test. Các test xác nhận lỗi/fallback, manual review, tính toàn vẹn dữ liệu đã commit và retry/recovery.

BE-03 race/state tests (`tests/integration/test_be03_races.py`) dùng hai HTTP requests đồng thời đồng bộ bằng barrier cho decision–decision, policy–decision và report–decision; kiểm tra status, versions, decision/audit/notification consistency, RBAC, ownership, stale/closed actions và appeal lặp. Kết quả gần nhất: SQLite integration 17 passed; kết quả mặc định 41 passed tại thời điểm 14/11 (trước khi gộp ML/BE evaluator); 257 integration tests gồm 17 SQLite + 240 PostgreSQL parametrized cases.

Để nghiệm thu lặp race trên PostgreSQL 16 cô lập, chạy:

```powershell
.\scripts\test-pg-races.ps1
```

Runner dùng Compose project và database test riêng, chạy 7 nhóm RACE-01–07 × 30 vòng cộng thêm 30 vòng kiểm tra tuần tự hai hướng của RACE-03 (240 ca), ghi kết quả vào `logs/evaluation/pg-races/<timestamp>.txt` bằng UTF-8, rồi dừng stack và xóa volumes riêng đó. Kết quả gần nhất: **240 passed** trong 761,14 giây. RACE-03 xác nhận cả hai luồng tuần tự hợp lệ—report→approve và approve→report sau khi comment được publish—đồng thời vẫn kiểm tra request decision stale cạnh tranh report. Theo API hiện tại, hai request không thể cùng hợp lệ tại một trạng thái ban đầu: report yêu cầu comment `PUBLISHED` và chuyển sang `HELD`, còn decision yêu cầu case `OPEN`; vì vậy không kết luận cả hai request đồng thời đều thắng.

<details>
<summary>Các chế độ khác: native Windows, PostgreSQL, DistilBERT, Anthropic</summary>

**Native Windows:** cần Python 3.12, Node.js ≥22. Đặt `.env` với `JOB_MODE=local`, DB SQLite và origins cổng 5173. Launcher cài dependency từ lockfile, chạy ML/API/Vite và dispatcher đọc DB; chế độ này không chạy Redis/Celery.

```powershell
.\scripts/start-local.ps1 -Detach
# Web http://localhost:5173; dừng bằng:
.\scripts/start-local.ps1 -Stop
```

Nếu PowerShell chặn script, dùng lệnh tương đương:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/windows.lock
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe scripts/local.py --detach
```

**PostgreSQL:** `docker compose --env-file .env -f deploy/compose/postgres.yml up --build -d` dùng PostgreSQL/Redis/Celery. Cấu hình `POSTGRES_PASSWORD` (bootstrap, chỉ dùng bởi service `db-roles`), `OWNER_DB_PASSWORD`, `API_DB_PASSWORD`, `WORKER_DB_PASSWORD` và AI trong `.env`; nên tạo mật khẩu DB bằng `openssl rand -hex 32`. `init` chạy migration bằng `ss_owner`, API dùng `ss_api`, worker chỉ được đọc `review_cases`/`brief_jobs` và cập nhật các cột xử lý brief. `deploy/postgres/roles.sql` cấp quyền theo cột sau migration; `tests/integration/test_db_roles.py` kiểm quyền trên DB thật. Không chạy song song với stack local dùng cùng cổng.

**Transformers (MiniLM/DistilBERT):** chọn `ML_MODE=transformer`, trỏ `MODEL_BUNDLE_DIR` tới đường dẫn host tuyệt đối của bundle đã seal và ghép overlay `-f deploy/compose/ml.yml` vào topology đang dùng (PostgreSQL hoặc SQLite). Native dùng `MODEL_DIR`. Alias `distilbert` vẫn được đọc cho cấu hình/bundle cũ; không sửa manifest đã seal chỉ để đổi tên mode.

**Anthropic:** adapter có sẵn với `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`; phải chọn model có hỗ trợ output schema. Stack SQLite/production hiện cố định Gemini nên cần đổi cấu hình tương ứng. Không fallback ngầm từ provider lỗi sang demo.

</details>

## 4. Tài khoản và kiểm tra workflow

```powershell
# Password được nhập ẩn; không truyền trên command line.
docker compose --env-file .env -f deploy/compose/sqlite.yml exec api python -m backend.manage_user create --email moderator@example.com --name Moderator --role moderator
docker compose --env-file .env -f deploy/compose/sqlite.yml exec api python -m backend.manage_user password --email moderator@example.com
```

CLI hỗ trợ tạo `author`, `moderator`, `admin`; đổi password hủy session cũ. Tài khoản demo chỉ có khi đã seed; mật khẩu là `DEMO_PASSWORD` lúc seed lần đầu, chỉ dùng local.

### Tạo tài khoản và đăng nhập

**Phạm vi cập nhật 21/11/2026:** chỉ có hai use case tài khoản: tạo tài khoản và đăng nhập. Người dùng nhập tên, email và mật khẩu (tối thiểu 10 ký tự); tạo thành công sẽ vào ứng dụng ngay với role `author`. Email chỉ là định danh đăng nhập, không gửi email xác minh. Tài khoản cũ chưa xác minh vẫn đăng nhập được bằng mật khẩu hiện có.

Đã bỏ xác minh/gửi lại email, quên/reset/đổi mật khẩu, trang quản lý thiết bị và dịch vụ mailer. Không cần SMTP, Mailpit hay account token secret. Nút đăng xuất và cookie session vẫn phục vụ luồng đăng nhập. Quản trị viên tạo moderator/admin hoặc hỗ trợ đổi mật khẩu bằng CLI ở trên.

Schema `004` và các bảng/cột legacy được giữ để bảo toàn dữ liệu và tương thích migration; chúng không kích hoạt gửi email. Không downgrade hoặc xóa DB khi nâng cấp.

Kiểm tra trên DB cô lập:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_accounts.py tests/test_account_migration.py
$env:PLAYWRIGHT_CHANNEL='msedge'
.\.venv\Scripts\python.exe scripts/test_accounts_e2e.py
```

Runner browser kiểm đăng ký dùng được ngay, duy trì phiên sau reload, đăng xuất, từ chối mật khẩu sai và đăng nhập lại. Không cần Docker/SMTP/API key thật.

Để kiểm tra luồng: author đăng comment → xem routing/trạng thái → moderator mở case và đọc brief → quyết định kèm lý do → author xem notification; nếu HIDDEN thì appeal → moderator UPHELD/OVERTURNED. Một author khác có thể report nội dung đang PUBLISHED. Với model thật, kết quả hold/publish theo thresholds, không mặc định mọi câu thử đều có kết quả như demo.

### Tương tác bài viết và giao diện thraeds

Giao diện có Dành cho bạn, Tìm kiếm, Hoạt động, Trang cá nhân và thư viện Đã lưu/Đã thích/Đã đăng lại. Không có tin nhắn, insights, ghost posts, archive, feed tùy chỉnh hoặc cột widget bên phải.

- Tim lưu yêu thích; dấu trang lưu riêng cho tài khoản; nút đăng lại tạo một mục công khai trong bảng tin, giữ liên kết với bài gốc. Bấm lại để bỏ tương tác.
- Các tương tác dùng PUT/DELETE để retry không tạo bản ghi trùng. Trạng thái nằm trong DB và được tải lại khi đăng nhập/reload. Bài bị ẩn không xuất hiện trong bảng tin, tìm kiếm, danh sách lưu hay repost; liên kết chia sẻ cũng không mở được.
- Tìm kiếm chạy trên nội dung đã xuất bản. Chia sẻ sao chép liên kết mở chi tiết bài viết sau đăng nhập.
- Migration **005** thêm `comment_saves` và `comment_reposts`; giữ nguyên dữ liệu hiện có. Backup trước khi chạy `scripts/init_db.py`; PostgreSQL cần áp lại grants bằng bước init. Worker không có quyền đọc hai bảng tương tác mới.

Kiểm tra: `python -m pytest -q tests/test_social.py tests/test_workflows.py tests/test_account_migration.py`. Runner `scripts/test_accounts_e2e.py` có hai bài browser trên API/DB thật, gồm đăng ký/đăng nhập và thao tác thích/lưu/repost qua reload; dùng dữ liệu tạm và không gọi LLM thật.

## 5. Cấu trúc mã nguồn và kiểm thử

| Thư mục / file | Trách nhiệm |
| --- | --- |
| `frontend/src/`, `frontend/e2e/` | C1 UI và browser tests |
| `backend/api.py`, `services.py`, `models.py`, `auth.py` | C2 nghiệp vụ, routing, quyền, persistence |
| `ml_service/app.py` | C3 inference HTTP, xác thực service, startup smoke |
| `backend/tasks.py`, `dispatcher.py`, `jobs.py`, `brief_config.py` | C4/C5/C6 broker, outbox/recovery, provider adapter và prompt |
| `migrations/`, `training/`, `artifacts/` | C7 schema, C8 train/tune, C9 model/tokenizer/manifest |
| `scripts/` | Công cụ chạy local, kiểm thử, backup và đóng gói |
| `deploy/compose/`, `deploy/postgres/`, `deploy/Caddyfile` | Môi trường Docker, DB roles và HTTPS; xem [hướng dẫn triển khai](../deploy/README.md) |

Các lệnh Python dưới đây dùng `.venv` đã cài `requirements/windows.lock`; Linux dùng `requirements/linux.lock`. Frontend dùng `npm ci` và `package-lock.json`.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe scripts/check_ai.py
# Tùy chọn: một request Gemini thật, có dùng quota/chi phí:
.\.venv\Scripts\python.exe scripts/check_ai.py --provider gemini --check-llm
```

Browser mock tests chỉ cần Vite ở cổng 5173. Ở terminal khác, sau `npm ci` và cài browser một lần:

```powershell
cd frontend
npm.cmd exec playwright -- install chromium
npm.cmd run dev
# Terminal khác, cũng tại frontend/:
npm.cmd exec playwright -- test e2e/product.spec.ts
```

Có thể chọn Edge đã cài bằng `$env:PLAYWRIGHT_CHANNEL='msedge'`. `workflow.spec.ts` là bài tích hợp riêng cần backend/worker và demo accounts; không chạy mặc định trên DB người dùng hoặc mong đợi template demo khi dùng Gemini. `scripts/benchmark.py` còn cần sửa cách phân nhóm kết quả trước nghiệm thu p95 — xem PLAN.

## 6. Huấn luyện và phát hành model

Cần CSV train/validation/test chung gồm `comment_text` và sáu cột 0/1: `toxic`, `severe_toxic`, `obscene`, `threat`, `insult`, `identity_hate`. Không tự random split thay protocol giảng viên; không tune trên test. API giới hạn 1000 ký tự, tokenizer kiểm tra số token; không âm thầm cắt text hoặc loại mẫu không khai báo.

```powershell
.\.venv\Scripts\python.exe training/train.py --mode baseline --train data/train.csv --validation data/validation.csv --test data/test.csv --output artifacts/baseline-v2
.\.venv\Scripts\python.exe -m pip install -r requirements/ml.txt
.\.venv\Scripts\python.exe training/train.py --mode transformer --train data/train.csv --validation data/validation.csv --test data/test.csv --output artifacts/distilbert-v1 --epochs 3 --batch-size 8
.\.venv\Scripts\python.exe scripts/model_release.py verify artifacts/current
```

Training ghi config/seed/dependency/provenance, model/tokenizer, labels, thresholds, split hashes, metrics và checksum. Chọn checkpoint/threshold bằng validation. `validation_targets_met=true` không chứng minh test đạt. Chỉ nạp artifact tin cậy; joblib có thể thực thi mã khi load.

Phát hành bằng `model_release.py prepare <bundle> --output <new-directory>` rồi chọn `MODEL_BUNDLE_DIR` cho Compose SQLite/production hoặc `MODEL_DIR` cho native. Compose PostgreSQL mặc định mount `artifacts/current`. Dừng API/dispatcher/worker/ML trước đổi release, khởi động lại đồng bộ; không ghi đè file trong bundle đang phục vụ. Rollback trỏ về release cũ và kiểm tra workflow. `seal` chỉ dành cho bundle legacy đã tin cậy chưa có checksum, không dùng để bỏ qua artifact bị sửa.

## 7. Backup, production và bàn giao

```powershell
.\.venv\Scripts\python.exe scripts/sqlite_backup.py backup --source data/safespace.db --output backups/snapshot-01.db
.\.venv\Scripts\python.exe scripts/sqlite_backup.py restore --source backups/snapshot-01.db --output data/restored-01.db
.\.venv\Scripts\python.exe scripts/package_source.py --output ../outputs/SafeSpace-release-01.zip --model artifacts/current
```

Backup API lấy dữ liệu WAL đã commit; restore chỉ vào file mới, kiểm tra integrity/FK, SHA-256 và counts. Chạy migration/health/workflow trên môi trường khôi phục trước khi chuyển sang dùng. Với PostgreSQL, dump/restore vào database rỗng và chạy lại `roles.sql` sau restore:

```powershell
docker compose --env-file .env -f deploy/compose/postgres.yml exec -T postgres pg_dump -U safespace -Fc safespace > backups/safespace.dump
docker compose --env-file .env -f deploy/compose/postgres.yml cp backups\safespace.dump postgres:/tmp/safespace.dump
docker compose --env-file .env -f deploy/compose/postgres.yml exec -T postgres pg_restore --list /tmp/safespace.dump
docker compose --env-file .env -f deploy/compose/postgres.yml exec -T postgres createdb -U safespace -O ss_owner safespace_restore
docker compose --env-file .env -f deploy/compose/postgres.yml exec -T postgres pg_restore -U ss_owner --no-owner -d safespace_restore /tmp/safespace.dump
docker compose --env-file .env -f deploy/compose/postgres.yml cp deploy\postgres\roles.sql postgres:/tmp/roles.sql
docker compose --env-file .env -f deploy/compose/postgres.yml exec -T postgres psql -v ON_ERROR_STOP=1 -U ss_owner -d safespace_restore -f /tmp/roles.sql
```

Sau restore, cấu hình một stack khôi phục trỏ tới `safespace_restore`, rồi chạy role checks và smoke test. Giữ bản dump ngoài host production; không coi volume hoặc bản backup cùng ổ đĩa là backup off-site.

### Chính sách retention dữ liệu

Lệnh dưới đây là one-shot, cần chạy trong maintenance window sau khi backup đã xác minh. Trên PostgreSQL, chạy qua service `init` dùng role `ss_owner`; không cấp quyền purge cho API hoặc worker. Trên SQLite, `init` truy cập file DB qua bind mount.

```powershell
docker compose --env-file .env -f deploy/compose/sqlite.yml run --rm --no-deps init python -m backend.retention
docker compose --env-file /etc/safespace/production.env -p safespace-production -f deploy/compose/production.yml run --rm --no-deps init python -m backend.retention
```

Build image từ source có migration `008` trước khi gọi lệnh. Trên PostgreSQL, service `init` dùng role `ss_owner`; không chạy bằng API/worker role. Lệnh xóa session hết hạn và account email/token hết hạn; với comment đã ở trạng thái `DELETED` ít nhất 30 ngày, thay nội dung tự do trong comment/case/report/appeal/decision/notification/audit/brief bằng nhãn redacted, xóa kết quả brief có thể trích nội dung, nhưng giữ cấu trúc case/decision; xóa audit cũ hơn 365 ngày. Kết quả chỉ in số lượng bản ghi, không in dữ liệu người dùng. Migration `008` ghi `deleted_at`; comment `DELETED` cũ được tính thời hạn từ lúc migration, không bị purge ngay.

Đây chưa phải lịch tự chạy hằng ngày. Task 10 cần thiết lập scheduler, backup mã hóa ngoài host, retention backup và cảnh báo trước khi bật vận hành tự động. Kiểm tra báo cáo counts và integrity sau mỗi lần chạy.

### Backup PostgreSQL mã hóa và kiểm tra vận hành

`scripts/backup_postgres.py` tạo PostgreSQL custom dump; `scripts/backup_sqlite.py` dùng SQLite online backup và kiểm tra integrity/foreign key. Cả hai mã hóa bằng `age`, giải mã đối chiếu SHA-256, upload/đối chiếu nội dung qua `rclone` và giữ 30 ngày theo prefix riêng. Cần cài Docker Compose (PostgreSQL), `age`, `rclone`; cấu hình remote rclone riêng cho từng DB và giữ `AGE_RECIPIENT`, `AGE_IDENTITY_FILE` trong secret store của host. Không đặt private identity trong repo, backup directory hoặc rclone remote. Hạn chế quyền đọc identity cho tài khoản scheduler; nếu host backup bị chiếm quyền thì cần xử lý identity theo quy trình incident.

Ví dụ chạy thủ công trên host PostgreSQL production (dùng remote/path riêng đã được cấp; lệnh không ghi secret ra terminal):

```powershell
$env:AGE_RECIPIENT = '<age public recipient>'
$env:AGE_IDENTITY_FILE = 'C:\ProgramData\SafeSpace\secrets\backup-identity.txt'
python scripts/backup_postgres.py `
  --compose-file deploy/compose/production.yml `
  --env-file C:\ProgramData\SafeSpace\production.env `
  --project safespace-production `
  --output-dir D:\SafeSpaceBackupStaging `
  --remote safespace-backups:production/database
```

Thay thư mục staging bằng volume riêng có ACL chặt; remote phải là dịch vụ/lưu trữ độc lập host. Chỉ scheduler account được đọc env/key/rclone config. Template systemd đã có trong repo, nhưng chỉ được enable sau khi host, lịch, secret và tài khoản vận hành thực tế được xác định. Script xóa object backup quá 30 ngày trong đúng remote directory truyền vào, tên file phải theo prefix riêng `safespace-<UTC>-<nonce>.dump.age`; không trỏ `--remote` vào thư mục dùng chung.

Với SQLite, dùng nguồn file DB ứng dụng đang mount (không lấy bản sao DB đang chạy bằng cách copy file thường; công cụ dùng SQLite online backup):

```powershell
python scripts/backup_sqlite.py `
  --source data/safespace.db `
  --output-dir D:\SafeSpaceBackupStaging `
  --remote safespace-backups:local-db/database
```

Runner kiểm tra `/api/health`, manifest/artifact backup cục bộ và có thể đăng nhập để đọc `/api/ops` bằng tài khoản admin chuyên dụng. Đặt email/mật khẩu trong secret store qua `DB_MONITOR_ADMIN_EMAIL` và `DB_MONITOR_ADMIN_PASSWORD`; chúng chỉ được gửi qua HTTPS tới login endpoint và không ghi vào báo cáo. Có thể dùng `--ops-snapshot` đã lọc thay cho login. `--require-ops` buộc runner fail nếu không lấy được backlog, revision và DB metrics. Runner trả exit code 1 khi check fail, 2 nếu webhook lỗi. Chỉ cấu hình webhook sau khi chỉ định người trực:

```powershell
$env:DB_ALERT_WEBHOOK = '<secret webhook URL>'
$env:DB_MONITOR_ADMIN_EMAIL = '<dedicated admin email>'
$env:DB_MONITOR_ADMIN_PASSWORD = '<secret password>'
python scripts/db_ops_check.py `
  --api-url https://<public-domain> `
  --backup-dir D:\SafeSpaceBackupStaging `
  --max-backup-age-hours 30 `
  --backup-remote safespace-backups:production/database `
  --require-remote `
  --require-ops
```

`/api/ops` trả migration revision, database size, active PostgreSQL connections, deadlock count, WAL generation counters, SQLite WAL bytes và queue/lease metrics. Runner so sánh revision với `--expected-revision` (mặc định `010`), kiểm tra remote artifact/manifest qua rclone và hỗ trợ ngưỡng `--max-db-size-gb`, `--max-active-connections`. Tạo tài khoản admin chỉ dành cho monitor, giữ credential trong secret manager, bật `--require-ops --require-remote` ở job vận hành; đăng nhập admin qua HTTPS, còn webhook/remote credentials không được in vào report. WAL generation là bộ đếm tích lũy, không phải dung lượng WAL đang chiếm; disk trống trên host, slow-query latency và autovacuum vẫn cần exporter/alert rules của nền tảng giám sát. Chọn ngưỡng theo capacity thực tế trước khi bật cảnh báo.

Sau khi merge spam moderation, schema target là `010`; revision `009` vẫn là trạng thái của database personal đã nâng ở Task 9. Không đổi `SAFE_SPACE_EXPECTED_REVISION` của một job đang vận hành sang `010` và không rebuild API mới cho tới khi clone upgrade đạt, backup mới có sẵn và migration active được duyệt. Nếu đã deploy release `010` mà DB còn `009`, operations check phải fail để ngăn release chạy với schema thiếu bảng spam.

Đã diễn tập `pg_dump` → `pg_restore` vào database mới bằng dữ liệu tổng hợp Task 9; ghi kết quả trong `logs/evaluation/task9-baseline-20261123/restore-drill/report.json`. Đây là DB-only smoke, chưa xác nhận role mapping của production, API workflow, remote object, scheduler, webhook hoặc RTO production. Theo checklist [DB_RELEASE_CHECKLIST.md](DB_RELEASE_CHECKLIST.md), cần diễn tập đủ trước public release.

### Lịch systemd cho production Linux

Repo có template one-shot tại `deploy/ops/systemd/safespace-db-maintenance.service`, timer hằng ngày lúc 12:00 giờ Hà Nội (`Asia/Bangkok`, GMT+7) có jitter tối đa 10 phút, và mẫu secret environment `deploy/ops/ops.env.example`. Job chạy theo thứ tự: backup mã hóa/upload/verify, rồi retention chỉ khi opt-in, sau đó health, remote và `/api/ops` check. Retention không chạy nếu backup thất bại.

Chỉ áp dụng trên host production Linux đã được duyệt, không áp dụng mặc định cho SQLite local/personal/demo. Trước khi enable timer, cài `age` và `rclone`; cấu hình rclone dưới account Unix `safespace`; tạo account này thuộc group `docker`; và đặt rclone config, age identity, `production.env`, `ops.env` ngoài Git. Không đưa private age identity hay mật khẩu monitor vào chat/repo. `ops.env` cần có `RCLONE_CONFIG=/etc/safespace/rclone.conf`; chỉ `root` và `safespace` được đọc secrets (ví dụ env `root:safespace` mode `640`, age identity `safespace:safespace` mode `600`).

```bash
sudo install -d -o safespace -g safespace -m 750 /var/lib/safespace/backup-staging
sudo install -o root -g safespace -m 640 deploy/ops/ops.env.example /etc/safespace/ops.env
sudo install -o root -g root -m 644 deploy/ops/systemd/safespace-db-maintenance.service /etc/systemd/system/
sudo install -o root -g root -m 644 deploy/ops/systemd/safespace-db-maintenance.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/safespace-db-maintenance.service
sudo systemctl start safespace-db-maintenance.service
sudo journalctl -u safespace-db-maintenance.service -n 100 --no-pager
```

Chỉ sau khi manual run tạo artifact + manifest ở remote, giải mã/restore vào DB mới, role/API workflow smoke và webhook thử đều đạt, mới bật lịch:

```bash
sudo systemctl enable --now safespace-db-maintenance.timer
systemctl list-timers safespace-db-maintenance.timer
```

Giữ `SAFE_SPACE_RETENTION_ENABLED=false` đến khi owner duyệt maintenance window. `SAFE_SPACE_BACKUP_KIND=postgres` là lựa chọn production hiện tại; `sqlite` chỉ dành cho deployment SQLite riêng và cần `SAFE_SPACE_SQLITE_SOURCE`. Ngưỡng ban đầu đã duyệt là database 50 GB và 1.000 active connection. Đây là ngưỡng cảnh báo của runner, không thay đổi PostgreSQL `max_connections`; trước khi bật, xác minh `SHOW max_connections` và năng lực CPU/RAM/pool của host để ngưỡng 1.000 không cao hơn mức hệ thống có thể đạt. Không bật timer khi chưa có remote độc lập host, age recipient công khai, identity file riêng và người nhận alert.

Workflow hồi quy HTTP:

```powershell
$env:SMOKE_USER_PASSWORD = '...'
$env:SMOKE_MOD_PASSWORD = '...'
.\.venv\Scripts\python.exe scripts/smoke_workflow.py --base-url http://localhost:8000 --user author@example.org --mod admin@example.org
```

Smoke tạo một bình luận test và quyết định ẩn; dùng tài khoản kiểm thử. Tài khoản `--mod` cần là admin để kiểm chứng audit qua API. Để đối chiếu offline/HTTP, dùng cùng bundle và token với service đang chạy:

```powershell
$env:ML_SERVICE_TOKEN = '...'
.\.venv\Scripts\python.exe scripts/parity_check.py --base-url http://localhost:8001 --text 'A respectful discussion.' --output logs/evaluation/parity.csv
```

<details>
<summary>Production HTTPS trên một host</summary>

`deploy/compose/production.yml` dùng Caddy → Nginx → API, model/broker/worker private và PostgreSQL trên volume production riêng. Cần máy chủ Docker, DNS trỏ về host, cổng 80/443 và `.env` riêng với `PUBLIC_DOMAIN` (hostname không có scheme), `ACME_EMAIL`, `ML_MODE=baseline`, token nội bộ ≥32 ký tự, Gemini key/model hợp lệ và bốn mật khẩu DB (`POSTGRES_PASSWORD`, `OWNER_DB_PASSWORD`, `API_DB_PASSWORD`, `WORKER_DB_PASSWORD`). Nếu đặt `MODEL_BUNDLE_DIR`, dùng đường dẫn tuyệt đối trên host; mặc định là `artifacts/current` trong repo.

```powershell
docker compose --env-file .env -f deploy/compose/production.yml config --quiet
docker compose --env-file .env -f deploy/compose/production.yml up --build -d
docker compose --env-file .env -f deploy/compose/production.yml exec api python -m backend.create_admin
```

Cấu hình bật Secure cookie/HTTPS origins, không seed demo, tắt đăng ký public, dùng Redis rate limit chung và log rotation. Cấp thêm tài khoản bằng `backend.manage_user`; code reset password/email verification tự phục vụ đã có; cần cấu hình SMTP/domain thật và kiểm chứng delivery trước khi mở đăng ký public. Model DistilBERT cần ML build target `transformer` và dependency đúng bundle.

Theo dõi API/ML health và `/api/ops` bằng admin để xem backlog/pending/lease hết hạn. Đặt quota/ngân sách Gemini ở provider; ứng dụng chưa tự chặn theo USD. Lên lịch backup ra ngoài host, giữ source/image/model cũ; rollback code/model không tự rollback schema.

`db-roles` tạo ba role, `init` chạy migration và grants bằng `ss_owner`, API/mailer dùng `ss_api`, worker dùng `ss_worker`. Stack không tự chuyển dữ liệu SQLite; nếu cần dữ liệu cũ phải migrate và đối soát riêng. Backup/restore bằng `pg_dump -Fc`/`pg_restore` như mục trên, thay file Compose bằng `deploy/compose/production.yml`, và giữ backup ngoài host. Không dùng công cụ SQLite cho stack này. Nghiệm thu login/logout, cookie/quyền, routing, brief, decision/appeal, restart và restore trên HTTPS thật.

**Rollback code:** dừng API/worker/dispatcher, tạo backup theo loại DB đang dùng, checkout tag release trước và build/deploy lại; không chạy downgrade migration tự động. Sau khi xác nhận code cũ tương thích schema hiện tại, bật dịch vụ rồi chạy `smoke_workflow.py`. Nếu không tương thích, khôi phục backup vào DB mới và chỉ trỏ stack về DB đó sau khi smoke PASS.

**Rollback model:** giữ bundle bất biến theo thư mục/hash; đổi `MODEL_BUNDLE_DIR` về bundle trước đó, restart ML và API cùng lúc, sau đó chạy `parity_check.py` và `smoke_workflow.py`. Không copy đè vào bundle đang chạy.

</details>

## 8. Việc còn lại

Xem [docs/PLAN.md](../docs/PLAN.md): phần ML do người phụ trách khác bàn giao; đội web tập trung account lifecycle, quota/chống lạm dụng, E2E/CI, đánh giá brief bằng người, latency/user study và full recovery trên topology cuối. Mục tiêu phát hành là PostgreSQL + Redis/Celery + API/Web sau Caddy HTTPS, qua staging, public beta rồi đăng ký tự phục vụ. Cần hoàn tất backup ngoài host, cảnh báo, người vận hành và ma trận bằng chứng trước khi coi bản public đã nghiệm thu. Tận dụng các bộ BE tests hiện có và chạy lại phần ảnh hưởng trên release cuối.

Các báo cáo audit/deploy/validation cũ đã được hợp nhất vào hai tài liệu này; lịch sử chi tiết vẫn có trong Git tại `f228a73`.
