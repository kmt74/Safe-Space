# Cấu hình triển khai

Chạy các lệnh dưới đây từ **thư mục gốc repo**. File `.env` vẫn nằm ở thư mục gốc; dùng `--env-file .env` cho các stack ứng dụng để chọn cấu hình rõ ràng.

| File trong `deploy/compose/` | Dùng khi nào |
| --- | --- |
| `sqlite.yml` | Chạy local với DB `data/safespace.db`, Redis/Celery, API, web và mailer |
| `postgres.yml` | Kiểm thử/vận hành local với PostgreSQL và ba role DB |
| `production.yml` | Triển khai public: PostgreSQL, Redis/Celery, API, web, mailer và Caddy HTTPS |
| `test.yml` | Integration test cô lập với SQLite, Redis và AI mock; không dùng DB/API key ứng dụng |
| `pg-races.yml` | Ghép với `test.yml` để chạy race tests trên PostgreSQL cô lập |
| `mail.yml` | Hộp thư Mailpit local để thử xác minh email/reset password |
| `ml.yml` | Ghép với `postgres.yml` để chọn ML image target `transformer`; chỉ dùng khi runtime/bundle tương thích |

## Chạy local

```powershell
docker compose --env-file .env -f deploy/compose/sqlite.yml up --build -d
docker compose --env-file .env -f deploy/compose/sqlite.yml logs --tail 100 api account-mailer
docker compose --env-file .env -f deploy/compose/sqlite.yml down
```

Web: http://localhost:8080. API: http://localhost:8000/docs. Stack PostgreSQL local thay `sqlite.yml` bằng `postgres.yml`, cần bốn mật khẩu DB trong `.env`. Hai stack dùng cùng cổng, nên dừng stack đang chạy trước khi đổi môi trường. Chuyển sang PostgreSQL tạo DB riêng, không tự nhập dữ liệu từ SQLite.

## Email thử và kiểm thử

```powershell
docker compose -f deploy/compose/mail.yml up -d
.\scripts\test-integration.ps1
.\scripts\test-pg-races.ps1
.\.venv\Scripts\python.exe scripts/test_pg_roles.py
```

Mailpit nhận mail local, xem tại http://localhost:8025; không gửi email ra Internet. Cấu hình SMTP local trong [hướng dẫn tài khoản](../docs/OPERATIONS.md#4-tài-khoản-và-kiểm-tra-workflow).

Hai runner tự chọn đúng file Compose và dọn volumes của project test riêng. Log race mới nằm tại `logs/evaluation/pg-races/<timestamp>.txt`; [bản ngày 14/11](../docs/reports/pg-races/2026-11-14.txt) được lưu riêng cùng báo cáo lịch sử.

Script race thủ công cũ đã được bỏ; dùng `scripts/test-pg-races.ps1` và bộ RACE-01–07 trong `tests/integration/test_pg_races.py`, có setup/cleanup riêng và không phụ thuộc tài khoản demo của ứng dụng.

Runner `test_pg_roles.py` kiểm tra 8 quyền owner/API/worker trên container PostgreSQL tạm ở `127.0.0.1:15440`, tự xóa container sau khi xong. Nó không dùng volume hoặc mật khẩu DB ứng dụng; cần Docker và cổng test đang trống. CI cũng chạy runner này.

Chạy integration thủ công:

```powershell
docker compose -f deploy/compose/test.yml up --build -d
# Sau khi kiểm thử xong, chỉ dọn project test này:
docker compose -f deploy/compose/test.yml down --volumes
```

## Production

```bash
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml config --quiet
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml up --build -d
```

Cần host, domain/DNS, HTTPS, secret, DB passwords và SMTP thật trước khi mở đăng ký. Xem hướng dẫn vận hành/backup trong [OPERATIONS](../docs/OPERATIONS.md) và điều kiện phát hành trong [PLAN](../docs/PLAN.md). File production dùng volume PostgreSQL riêng; không ghép với cấu hình local hoặc test.

Các đường dẫn build/bind mount mặc định đã tính từ `deploy/compose/` về repo. Nếu đặt `MODEL_BUNDLE_DIR`, dùng **đường dẫn tuyệt đối trên host**, vì đường dẫn tương đối được Compose tính từ thư mục chứa file Compose đầu tiên. Không cần `--project-directory`.

## Thay đổi từ cấu trúc cũ

Toàn bộ Compose đã được chuyển khỏi thư mục gốc. Cấu hình production PostgreSQL được thống nhất thành `production.yml`; bản production SQLite và override mở cổng debug không còn được duy trì. Các project name và tên volumes của cấu hình được giữ nguyên, nên đổi đường dẫn file không tạo lại DB hoặc chuyển dữ liệu. Dịch vụ đang chạy chỉ nhận code/cấu hình mới khi chủ động rebuild/recreate.

Image backend được định nghĩa tại `deploy/docker/backend.Dockerfile`, dùng repo làm build context. `frontend/Dockerfile` nằm cùng frontend để giữ build context riêng. SQL quyền DB nằm ở `deploy/postgres/`, cấu hình HTTPS ở `deploy/Caddyfile`. Dependencies runtime được pin trong `requirements/production.lock`; image không cài pytest/Ruff và không copy bộ test, dữ liệu local, tài liệu hoặc mã huấn luyện.
