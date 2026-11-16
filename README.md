# SafeSpace

Ứng dụng hỗ trợ kiểm duyệt bình luận tiếng Anh: phân loại nội dung, tạo brief có dẫn chứng và để moderator quyết định. Bài tập lớn **Chủ đề 2 — Nhóm 4**.

## Chạy local

Cần Docker Desktop đang hoạt động. Chạy từ thư mục gốc repo:

```powershell
if (-not (Test-Path .env)) { Copy-Item config/.env.example .env }
# Điền Gemini key/model và ML service token trong .env trước khi chạy.
docker compose --env-file .env -f deploy/compose/sqlite.yml up --build -d
```

Web: **http://localhost:8080**. SQLite lưu tại `data/safespace.db`. Không chạy đồng thời bản native cùng cổng/DB. Native Windows dùng `scripts/start-local.ps1`; xem [hướng dẫn vận hành](docs/OPERATIONS.md).

## Cấu trúc

| Thư mục | Nội dung |
| --- | --- |
| `backend/`, `ml_service/`, `frontend/` | API, dịch vụ inference và giao diện |
| `config/`, `requirements/` | Mẫu môi trường, Alembic và dependencies/lockfiles |
| `deploy/` | Compose, Dockerfile backend, HTTPS và SQL quyền PostgreSQL |
| `migrations/`, `scripts/`, `tests/` | Migration, công cụ vận hành và kiểm thử |
| `docs/` | Kế hoạch, hướng dẫn, quy ước và báo cáo lịch sử |
| `evaluation/`, `training/` | Ma trận nghiệm thu, đánh giá và công cụ ML |
| `artifacts/`, `data/`, `logs/`, `backups/` | Model và dữ liệu vận hành local; không đưa dữ liệu riêng vào Git/image |

## Phát triển và kiểm tra

Python 3.12 và Node.js 22. Windows dùng `requirements/windows.lock`; Linux dùng `requirements/linux.lock`. Cài thêm Ruff 0.14.5 để lint/format. Frontend dùng `npm --prefix frontend ci`.

```powershell
.\.venv\Scripts\python.exe -m ruff check
.\.venv\Scripts\python.exe -m ruff format --check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/check_compose.py
npm.cmd --prefix frontend run format:check
npm.cmd --prefix frontend run build
```

CI kiểm tra mã nguồn, unit tests, browser tests, account E2E và build hai image. Integration PostgreSQL/race/fault tests chạy trên stack cô lập theo [hướng dẫn kiểm thử](docs/OPERATIONS.md#5-cấu-trúc-mã-nguồn-và-kiểm-thử).

## Tài liệu và production

- [Vận hành, tài khoản, kiểm thử và backup](docs/OPERATIONS.md)
- [Cấu hình triển khai](deploy/README.md)
- [Quy ước mã nguồn và release](docs/DEVELOPMENT.md)
- [Kế hoạch hoàn thiện](docs/PLAN.md) và [ma trận nghiệm thu](evaluation/acceptance.csv)
- [Báo cáo lịch sử](docs/reports/)

Production dùng PostgreSQL qua `deploy/compose/production.yml`. Cấu trúc repo và CI không thay thế nghiệm thu triển khai: vẫn cần host/domain/SMTP thật, kiểm thử PostgreSQL, backup ngoài host, monitoring và các gate trong kế hoạch trước khi mở public.
