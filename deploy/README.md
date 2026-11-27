# Cấu hình triển khai

Chạy các lệnh dưới đây từ **thư mục gốc repo**. File `.env` vẫn nằm ở thư mục gốc; dùng `--env-file .env` cho các stack ứng dụng để chọn cấu hình rõ ràng.

| File trong `deploy/compose/` | Dùng khi nào |
| --- | --- |
| `sqlite.yml` | Chạy local với DB `data/safespace.db`, Redis/Celery, API, web |
| `postgres.yml` | Kiểm thử/vận hành local với PostgreSQL và ba role DB |
| `production.yml` | Triển khai public: PostgreSQL, Redis/Celery, API, web và Caddy HTTPS |
| `test.yml` | Integration test cô lập với SQLite, Redis và AI mock; không dùng DB/API key ứng dụng |
| `pg-races.yml` | Ghép với `test.yml` để chạy race tests trên PostgreSQL cô lập |
| `ml.yml` | Ghép với `postgres.yml` để chọn ML image target `transformer`; chỉ dùng khi runtime/bundle tương thích |
| `demo.yml` | Ghép với `production.yml` và `ml.yml`: PostgreSQL mới, MiniLM, HTTPS tạm qua Cloudflare Quick Tunnel |
| `vercel.yml` | Ghép thêm vào ba file demo: chỉ phục vụ API cho frontend trên Vercel |

## Chạy local

```powershell
docker compose --env-file .env -f deploy/compose/sqlite.yml up --build -d
docker compose --env-file .env -f deploy/compose/sqlite.yml logs --tail 100 api dispatcher
docker compose --env-file .env -f deploy/compose/sqlite.yml down
```

Web: http://localhost:8080. API: http://localhost:8000/docs. Stack PostgreSQL local thay `sqlite.yml` bằng `postgres.yml`, cần bốn mật khẩu DB trong `.env`. Hai stack dùng cùng cổng, nên dừng stack đang chạy trước khi đổi môi trường. Chuyển sang PostgreSQL tạo DB riêng, không tự nhập dữ liệu từ SQLite.

## Kiểm thử

PostgreSQL race override dùng `!override` cho cổng host, cần Docker Compose 2.24.4 trở lên. Nhờ đó stack race không kế thừa cổng của stack SQLite integration khi hai bộ chạy cùng lúc.

```powershell
.\scripts\test-integration.ps1
.\scripts\test-pg-races.ps1
.\.venv\Scripts\python.exe scripts/test_pg_roles.py
```


Hai runner tự chọn đúng file Compose và dọn volumes của project test riêng. Log race mới nằm tại `logs/evaluation/pg-races/<timestamp>.txt`; [bản ngày 14/11](../docs/reports/pg-races/2026-11-14.txt) được lưu riêng cùng báo cáo lịch sử.

Script race thủ công cũ đã được bỏ; dùng `scripts/test-pg-races.ps1` và bộ RACE-01–07 trong `tests/integration/test_pg_races.py`, có setup/cleanup riêng và không phụ thuộc tài khoản demo của ứng dụng.

Runner `test_pg_roles.py` kiểm tra quyền owner/API/worker trên container PostgreSQL tạm ở `127.0.0.1:15440`, tự xóa container sau khi xong. Nó không dùng volume hoặc mật khẩu DB ứng dụng; cần Docker và cổng test đang trống. CI cũng chạy runner này.

Chạy integration thủ công:

```powershell
docker compose -f deploy/compose/test.yml up --build -d
# Sau khi kiểm thử xong, chỉ dọn project test này:
docker compose -f deploy/compose/test.yml down --volumes
```

## Production

Demo tạm từ máy cá nhân dùng `python scripts/demo.py` ở root (Python trong `.venv`). Launcher tự sinh secret vào `.env.demo`, giữ DB ở project `safespace-demo`, tạo admin và cập nhật origin theo URL Quick Tunnel. Xem [README, bước 3–4](../README.md) để nhận bundle MiniLM, cấu hình Gemini và chạy/dừng; cấu hình này không dùng Caddy hoặc cần mua domain.

Nếu frontend ở Vercel, dùng `python scripts/deploy_vercel.py --restart-backend` sau khi đăng nhập, tạo project của mình và link thư mục `frontend`. Script cập nhật URL backend khi tunnel đổi và cho phép đúng frontend origin; backend trả 404 ngoài `/api/`. Không đưa `.env.demo`, `.env.local` hoặc `.vercel` vào Git. Xem [README, bước 5](../README.md). Lệnh này deploy vào project đã link, không tự chọn project của nhóm.

### Server với domain riêng

File `/etc/safespace/production.env` do người vận hành tạo, không copy nguyên secret của máy demo. Cần các biến sau; dùng bốn mật khẩu DB khác nhau, chuỗi hex để ghép URL kết nối an toàn:

```dotenv
PUBLIC_DOMAIN=thraeds.example.com
ACME_EMAIL=owner@example.com
POSTGRES_PASSWORD=replace-with-random-hex
OWNER_DB_PASSWORD=replace-with-different-random-hex
API_DB_PASSWORD=replace-with-different-random-hex
WORKER_DB_PASSWORD=replace-with-different-random-hex
ML_SERVICE_TOKEN=replace-with-random-token-at-least-32-characters
GEMINI_API_KEY=replace-with-your-own-key
GEMINI_MODEL=replace-with-your-accessible-model-name
ML_MODE=distilbert
MODEL_BUNDLE_DIR=/opt/safespace/models/minilm-v1
ML_FALLBACK_ENABLED=true
FALLBACK_MODEL_BUNDLE_DIR=/opt/safespace/models/baseline
REGISTRATION_ENABLED=false
```

Đặt đủ hai bundle tại đường dẫn host có `manifest.json`. Mật khẩu/token có thể sinh bằng `python3 -c "import secrets; print(secrets.token_hex(32))"`; sinh riêng từng giá trị. Tạo DNS trỏ domain về server, mở cổng web 80/443, giữ file môi trường chỉ người quản trị đọc được.

Với cấu hình MiniLM trên, ghép thêm `ml.yml` để build image có Transformers:

```bash
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml -f deploy/compose/ml.yml config --quiet
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml -f deploy/compose/ml.yml up --build -d
```

Baseline-only dùng `ML_MODE=baseline`, trỏ `MODEL_BUNDLE_DIR` tới baseline, tắt fallback và bỏ `-f deploy/compose/ml.yml`. Stack `init` tự chạy migration/seed policy. Tạo admin bằng `docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml exec api python -m backend.create_admin`, rồi kiểm tra HTTPS, tài khoản, ML/brief và backup/restore trước khi bật `REGISTRATION_ENABLED=true` và recreate service API. Không cần SMTP cho đăng ký/đăng nhập hiện tại.

Cần host, domain/DNS, HTTPS, secret, DB passwords trước khi mở đăng ký. Xem hướng dẫn vận hành/backup trong [OPERATIONS](../docs/OPERATIONS.md) và điều kiện phát hành trong [PLAN](../docs/PLAN.md). File production dùng volume PostgreSQL riêng; không ghép với cấu hình local hoặc test.

Các đường dẫn build/bind mount mặc định đã tính từ `deploy/compose/` về repo. Nếu đặt `MODEL_BUNDLE_DIR`, dùng **đường dẫn tuyệt đối trên host**, vì đường dẫn tương đối được Compose tính từ thư mục chứa file Compose đầu tiên. Không cần `--project-directory`.

## Thay đổi từ cấu trúc cũ

Toàn bộ Compose đã được chuyển khỏi thư mục gốc. Cấu hình production PostgreSQL được thống nhất thành `production.yml`; bản production SQLite và override mở cổng debug không còn được duy trì. Các project name và tên volumes của cấu hình được giữ nguyên, nên đổi đường dẫn file không tạo lại DB hoặc chuyển dữ liệu. Dịch vụ đang chạy chỉ nhận code/cấu hình mới khi chủ động rebuild/recreate.

Image backend được định nghĩa tại `deploy/docker/backend.Dockerfile`, dùng repo làm build context. `frontend/Dockerfile` nằm cùng frontend để giữ build context riêng. SQL quyền DB nằm ở `deploy/postgres/`, cấu hình HTTPS ở `deploy/Caddyfile`. Dependencies runtime được pin trong `requirements/production.lock`; image không cài pytest/Ruff và không copy bộ test, dữ liệu local, tài liệu hoặc mã huấn luyện.
