# Triển khai và khôi phục SafeSpace

## Chạy bản local hiện tại

Giữ `.env` hiện có. Baseline được theo dõi trong Git ở `artifacts/current`; dataset và Gemini key không được kèm theo. Trước khi chạy một bundle mới, kiểm tra checksum:

```powershell
.\.venv\Scripts\python.exe scripts/model_release.py verify artifacts/current
docker compose -f compose.sqlite.yml up --build -d
docker compose -f compose.sqlite.yml ps
```

Web: http://localhost:8080. Compose chạy migration tới revision `003`, giữ DB trong `data/safespace.db`. Không chạy native và Docker cùng DB/cổng. Gemini key chỉ cấp cho worker trong cấu hình SQLite và production.

## Phát hành và rollback model

Training mới tự ghi checksum, command/config/seed, dependency và thông tin môi trường vào manifest. `seal` chỉ dùng một lần cho bundle cũ đã tin cậy và đã đối chiếu nguồn; không dùng để bỏ qua lỗi checksum của bundle bị thay đổi.

```powershell
# Chỉ khi tiếp nhận bundle cũ chưa có checksum:
.\.venv\Scripts\python.exe scripts/model_release.py seal artifacts/legacy-version
# Kiểm tra và tạo thư mục phiên bản mới, không ghi đè bản đang chạy:
.\.venv\Scripts\python.exe scripts/model_release.py prepare artifacts/approved-version --output artifacts/releases/release-01
```

Đặt `MODEL_BUNDLE_DIR=./artifacts/releases/release-01` và `ML_MODE` phù hợp trong `.env` cho Docker. Native dùng `MODEL_DIR`. Dừng API/dispatcher/worker/ML trước khi đổi phiên bản; khởi động lại đồng bộ sau khi đổi, không thay file bên trong bundle đang dùng. API và ML đối chiếu fingerprint toàn manifest, model/threshold/mode và content version. ML kiểm tra dependency được khai báo và inference mẫu khi khởi động.

Rollback bằng cách trỏ về thư mục release trước còn nguyên và khởi động lại cùng quy trình. Checksum không chứng minh chất lượng; chỉ phát hành model sau khi có kết quả nghiệm thu phù hợp. Chưa có bundle DistilBERT trong repo; cần CSV train/validation/test theo protocol để chạy `training/train.py --mode distilbert`.

## Backup và restore SQLite

Backup dùng SQLite backup API để lấy cả dữ liệu WAL đã commit, không sao chép riêng file `.db` đang mở. File backup chứa dữ liệu và session, cần lưu trong vùng có quyền phù hợp; `backups/` bị bỏ qua Git.

```powershell
.\.venv\Scripts\python.exe scripts/sqlite_backup.py backup --source data/safespace.db --output backups/snapshot-01.db
.\.venv\Scripts\python.exe scripts/sqlite_backup.py restore --source backups/snapshot-01.db --output data/restored-01.db
```

Hai lệnh từ chối ghi đè file có sẵn, kiểm tra integrity/foreign keys và xuất SHA-256, revision, số bản ghi. Restore vào môi trường riêng, chạy migration/health/workflow trước khi chuyển dịch vụ sang DB khôi phục. Với native đặt `DATABASE_URL`; với Docker cấu hình đường dẫn DB được mount tương ứng. Giữ bản gốc để quay lại.

## Production HTTPS trên một máy chủ

`compose.production.yml` là cấu hình độc lập: Caddy cấp HTTPS, Nginx phục vụ React và proxy `/api`, API/ML/Redis/worker không mở cổng ra ngoài. SQLite dùng **volume production mới**, không mang tài khoản demo từ DB local. Không dùng SQLite để scale nhiều máy; không có phân quyền DB role như PostgreSQL.

Cần máy chủ Docker, hostname trỏ DNS tới máy chủ, cổng 80/443 và thông tin sau trong `.env` riêng trên máy chủ:

```dotenv
PUBLIC_DOMAIN=community.example.com
ACME_EMAIL=admin@example.com
ML_MODE=baseline
MODEL_BUNDLE_DIR=./artifacts/current
ML_SERVICE_TOKEN=replace-with-a-new-random-token-at-least-32-characters
GEMINI_API_KEY=replace-on-server
GEMINI_MODEL=replace-with-your-accessible-model
```

Đây là placeholder; không dùng token mẫu làm secret. File Compose đặt production, cookie Secure, origins HTTPS, không seed demo, đăng ký công khai tắt và rate limit Redis dùng chung giữa các API process. Chỉ worker nhận Gemini key. Với DistilBERT, cần dùng build target `transformer` cho service ML, đồng thời dùng dependency đúng manifest.

```powershell
docker compose -f compose.production.yml config --quiet
docker compose -f compose.production.yml up --build -d
docker compose -f compose.production.yml exec api python -m backend.create_admin
```

Tạo tài khoản thật qua CLI; không mở đăng ký công khai trước khi hoàn thiện quy trình reset password/email verification và chống lạm dụng. Bản này phục vụ nhóm moderator/admin được cấp tài khoản. Chưa triển khai domain thật trong lần thay đổi code vì chưa có hostname/máy chủ được chọn.

Tạo thêm author/moderator và đổi mật khẩu bằng CLI; mật khẩu nhập ẩn, không truyền trên command line. Đổi mật khẩu sẽ hủy các session cũ:

```powershell
docker compose -f compose.production.yml exec api python -m backend.manage_user create --email moderator@example.com --name Moderator --role moderator
docker compose -f compose.production.yml exec api python -m backend.manage_user create --email author@example.com --name Author --role author
docker compose -f compose.production.yml exec api python -m backend.manage_user password --email author@example.com
```

Vercel có thể host frontend nếu bổ sung proxy `/api` tới backend phù hợp; FastAPI, ML, Celery, Redis và ổ SQLite bền vững vẫn cần hosting tương ứng. Cấu hình production được cung cấp ở đây dùng cùng origin trên một host.

## Vận hành

- Theo dõi health API/ML và `GET /api/ops` bằng tài khoản admin: số job theo trạng thái, tuổi job cũ nhất, pending analysis và lease hết hạn. Endpoint không gọi LLM.
- Đặt quota/ngân sách tại tài khoản Gemini; `JOB_MAX_ATTEMPTS` giới hạn retry mỗi lượt và `LLM_TIMEOUT_SECONDS` giới hạn chờ. Chưa có bộ đếm USD tự chặn trong ứng dụng.
- Cấu hình log rotation đã có trong Compose production; không log key/raw provider response. Không publish Redis hoặc API private để giữ chuỗi proxy/IP đúng.
- Lên lịch backup và chép bản sao ra máy khác theo chính sách lưu trữ của nhóm. Với volume production: chạy script trong container API, ví dụ `exec api python scripts/sqlite_backup.py backup --source /app/data/safespace.db --output /app/data/backup-01.db`, rồi `docker compose ... cp` file ra kho backup. Không dùng `down -v`.
- Trước upgrade: backup, giữ source/image/model version trước; dừng thành phần ghi dữ liệu, chạy init/migrations, rồi khởi động lại đồng bộ. Rollback code/model không tự rollback schema; cần kiểm tra tương thích hoặc restore DB riêng.
- Nghiệm thu HTTPS sau triển khai: login/logout, cookie Secure, submit/routing, brief thật, decision/appeal, quyền truy cập, restart và restore. Compose hợp lệ không thay thế các phép thử này.

## Đóng gói bàn giao

```powershell
.\.venv\Scripts\python.exe scripts/package_source.py --output ../outputs/SafeSpace-release-01.zip --model artifacts/current
```

Gói gồm source Git-visible và bundle đã kiểm tra, có manifest release; không gồm `.env`, DB, logs hay private key. Script từ chối ghi đè archive. Dataset/protocol và kết quả đánh giá bàn giao riêng có hash. Dùng lockfile đúng hệ điều hành để cài mới.
