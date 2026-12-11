# thraeds · SafeSpace

Mạng xã hội thử nghiệm với quy trình kiểm duyệt nội dung tiếng Anh có sự hỗ trợ của AI. Giao diện dùng tên **thraeds**; backend, database và model release dùng tên **SafeSpace**. Dự án thuộc Chủ đề 2 — Nhóm 4.

ML phân loại sáu nhãn độc hại để định tuyến nội dung. LLM soạn brief có trích dẫn và quy tắc liên quan; moderator kiểm tra bằng chứng và quyết định. Ứng dụng hỗ trợ bài viết, hội thoại nhiều cấp, báo cáo và khiếu nại.

[Cài đặt](docs/SETUP.md) · [Kiến trúc](docs/ARCHITECTURE.md) · [Kiểm thử](docs/TESTING.md) · [Vận hành](docs/OPERATIONS.md) · [Tài liệu](docs/README.md)

## Chức năng

- Đăng ký, đăng nhập và phiên đăng nhập; phân quyền tác giả, moderator và admin. Đăng ký hiện không yêu cầu xác minh email.
- Bài viết và phản hồi nhiều cấp; thích, lưu riêng, repost, tìm kiếm, liên kết trực tiếp và xóa nội dung của mình.
- Hàng đợi kiểm duyệt, brief và lịch sử quyết định; xử lý trực tiếp nội dung đã đăng, thông báo và khiếu nại.
- Cảnh báo spam theo tài khoản, bằng chứng, cảnh cáo và cấm đăng có thời hạn do moderator quyết định.
- Retry, outbox, lease, circuit breaker và giới hạn tài nguyên cho tác vụ ML/LLM; cảnh báo vận hành cho admin.
- Phiên bản policy, prompt, model, thresholds và audit để truy vết quyết định.

Nội dung hỗ trợ: **tiếng Anh, tối đa 1.000 ký tự** theo cấu hình mẫu. Giao diện và brief hướng đến người kiểm duyệt dùng tiếng Việt.

## Kiến trúc

```mermaid
flowchart LR
    Browser[React / TypeScript] --> API[FastAPI]
    API --> ML[ML inference]
    API --> DB[(SQLite / PostgreSQL)]
    DB --> Dispatcher[Outbox dispatcher]
    Dispatcher --> Worker[Local job / Celery worker]
    Worker --> LLM[Gemini / Anthropic / OpenRouter]
    Worker --> DB
    Redis[(Redis)] --- API
    Redis --- Worker
```

ML dùng baseline TF-IDF + Logistic Regression hoặc bundle Transformers như MiniLM. LLM có thể dùng model dự phòng cùng provider hoặc provider khác. Nếu AI không khả dụng, moderator vẫn xử lý thủ công; nội dung chờ phân tích không tự xuất bản do lỗi dịch vụ.

Khi bật dự phòng cho chế độ transformer, bình luận được TF-IDF cho đăng sẽ có tác vụ chấm lại bằng ML chính. Dispatcher xử lý tối đa `ML_REANALYSIS_BATCH_SIZE` tác vụ mỗi lượt (mặc định 2), sau công việc mới. Bình luận vẫn hiển thị khi chờ; nếu ML chính phát hiện vượt ngưỡng thì chuyển `HELD` để moderator duyệt. Quyết định đã có của moderator không bị tự đảo. Kết quả ban đầu và kết quả chấm lại được lưu riêng, hiển thị trong hồ sơ kiểm duyệt và dùng đúng phiên bản khi tạo brief/quyết định.

Chạy `python -m alembic -c config/alembic.ini upgrade head` trước khi khởi động phiên bản này; migration `013` cũng tạo tác vụ cho bình luận cũ còn hiển thị có audit xác nhận đã dùng dự phòng. Cần chạy `python -m backend.dispatcher` để xử lý hàng đợi. Có thể tạm dừng xử lý bằng `ML_REANALYSIS_ENABLED=false` mà vẫn giữ tác vụ đã ghi. Chấm lại dùng phiên bản transformer đang được cấu hình, kiểm tra release/ngưỡng và không gọi lại TF-IDF. Lỗi ML được thử lại tối đa 8 lần, chờ tăng dần từ 30 giây đến tối đa 1 giờ; thời gian chờ circuit/công suất không tính vào số lần lỗi. Hết lượt sẽ có cảnh báo admin; moderator có thể thử lại qua `POST /api/comments/{id}/reanalysis/retry`. `/api/ops` trả thống kê `reanalysis_jobs` theo trạng thái.

## Chạy local

Yêu cầu **Python 3.12** và **Node.js 22**. Chạy PowerShell từ thư mục gốc repository:

```powershell
git clone https://github.com/kmt74/Safe-Space.git
cd Safe-Space
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/windows.lock ruff==0.14.5
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe scripts/model_release.py verify artifacts/current
.\.venv\Scripts\python.exe scripts/local.py
```

Mở **http://localhost:5173**; API docs tại **http://localhost:8000/docs**. Khi chưa có `.env`, launcher tạo từ mẫu và sinh service token riêng. Cấu hình mẫu chạy baseline và brief demo, không cần Docker hoặc API key. Launcher giữ nguyên `.env` đã có; máy đã cấu hình provider thật sẽ tiếp tục dùng provider đó.

Linux dùng `python3.12 -m venv .venv`, `requirements/linux.lock`, `.venv/bin/python` và `npm`. Các bước còn lại giống nhau.

Nhấn **Ctrl+C** để dừng, hoặc dùng `python scripts/local.py --detach` và `python scripts/local.py --stop` với Python trong virtual environment. Xem [cài đặt và tài khoản](docs/SETUP.md) trước khi dùng dữ liệu hoặc cấu hình public.

## Chọn môi trường

| Mục đích | Cách chạy | Dữ liệu và cấu hình |
| --- | --- | --- |
| Phát triển trên máy | `scripts/local.py` | SQLite, `.env`, baseline hoặc bundle đã cấu hình |
| Docker local | `deploy/compose/sqlite.yml` hoặc `postgres.yml` | Redis/Celery, DB riêng theo stack |
| Chia sẻ demo HTTPS | `scripts/demo.py` | PostgreSQL, `.env.demo`, Cloudflare Quick Tunnel |
| Frontend trên Vercel | `scripts/deploy_vercel.py` | Vercel phục vụ web; backend vẫn chạy trên máy Docker |
| Server với domain riêng | `deploy/compose/production.yml` | PostgreSQL, Redis, Caddy HTTPS; [hướng dẫn triển khai](deploy/README.md) |

Demo public cần model thật, provider/key/model LLM của người vận hành. Máy chạy backend và Docker phải bật để bản Vercel hoạt động. Push Git không tự cập nhật tunnel, database hoặc bundle model.

## Kiểm tra chất lượng

```powershell
.\.venv\Scripts\python.exe -m ruff check
.\.venv\Scripts\python.exe -m ruff format --check
.\.venv\Scripts\python.exe scripts/check_docs.py
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run format:check
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe scripts/check_compose.py
```

[Hướng dẫn kiểm thử](docs/TESTING.md) mô tả PostgreSQL roles, integration/race, Playwright và test tài khoản với API thật. Pytest mặc định loại integration và live; test bị skip không được tính là đã kiểm chứng. CI chạy kiểm tra mã, tài liệu, cấu hình, unit/API tests, browser tests và build image; không tự deploy.

## Cấu trúc repository

| Thư mục | Trách nhiệm |
| --- | --- |
| [`backend/`](backend/) | API, xác thực, kiểm duyệt, jobs, bảo vệ LLM và vận hành |
| [`frontend/`](frontend/) | React/TypeScript, UI, proxy cấu hình triển khai và Playwright |
| [`ml_service/`](ml_service/) | HTTP inference và kiểm tra bundle ML |
| [`migrations/`](migrations/) | Lịch sử Alembic; giữ nguyên các migration đã phát hành |
| [`config/`](config/), [`requirements/`](requirements/) | Environment mẫu, cấu hình và dependencies theo hệ điều hành |
| [`deploy/`](deploy/README.md) | Compose, image, HTTPS, quyền DB và scheduler mẫu |
| [`scripts/`](scripts/), [`tests/`](tests/) | Công cụ phát triển, release/backup, đánh giá và hồi quy |
| [`artifacts/current/`](artifacts/current/) | Baseline đã bàn giao; MiniLM và dataset nhận riêng |
| [`training/`](training/), [`evaluation/`](evaluation/) | Huấn luyện, protocol và bằng chứng đánh giá |
| [`docs/`](docs/README.md) | Hướng dẫn hiện hành, báo cáo và nguồn LaTeX |

`data/`, `logs/`, `backups/`, `output/`, `tmp/` và `.cache/` chứa dữ liệu sinh ra hoặc dữ liệu máy; không đưa vào Git hay source package. Giữ API key ở `.env` riêng tư hoặc secret environment, không dùng `VITE_*` cho secret. `.env.demo` giữ mật khẩu/token của stack và không được chia sẻ.

## Phạm vi và bàn giao

Test xanh xác nhận hành vi đã kiểm tra trên cấu hình đó. Chất lượng ML, độ phù hợp của brief, tải tối đa và khôi phục production cần evidence riêng trên release/môi trường tương ứng; xem [điều kiện phát hành](docs/PLAN.md).

Tuân thủ [quy ước phát triển](docs/DEVELOPMENT.md). [Báo cáo lịch sử](docs/reports/README.md) được giữ theo ngày và phạm vi; không dùng số đo cũ làm trạng thái hiện tại. Repository chưa có giấy phép chung; font đi kèm nguồn báo cáo có [giấy phép riêng](docs/report/fonts/OFL.txt).
