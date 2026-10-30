# SafeSpace

Ứng dụng local theo bản chốt kiến trúc Chủ đề 2 / Nhóm 4. React + TypeScript, FastAPI, ML Inference riêng, PostgreSQL, Redis, Celery, worker tạo brief, huấn luyện và lưu model theo phiên bản.

Các bước setup còn thiếu, checklist ML/Claude thật, tiêu chí nghiệm thu localhost và lộ trình domain: xem [PLAN.md](PLAN.md).

## Chạy ngay trên Windows

Yêu cầu Python 3.12 và Node.js 22 trở lên. Từ thư mục này:

```powershell
.\Start-Local.ps1
```

Nếu PowerShell chặn script, chạy trực tiếp các lệnh tương đương, không cần đổi execution policy:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend
npm.cmd ci
cd ..
.\.venv\Scripts\python.exe scripts/local.py
```

Web: **http://localhost:5173**. API và tài liệu tương tác: **http://localhost:8000/docs**. ML: `http://127.0.0.1:8001/health`. Ctrl+C dừng các dịch vụ. Chạy nền bằng `scripts/local.py --detach`; dừng bằng `scripts/local.py --stop`. Log nằm trong `logs/`.

Chế độ này dùng **SQLite + một worker đọc job trong DB**, để chạy ngay trên Windows không cần Docker. Đây là chế độ phát triển, không phải cách triển khai PostgreSQL/Redis/Celery trong bản chốt. ML vẫn là một HTTP service riêng. Để chạy đúng toàn bộ các component, dùng Docker bên dưới.

Nếu chưa có `.env`, launcher tự tạo từ `.env.example` và sinh token nội bộ. `.env` không được đưa vào Git. Các file dữ liệu local ở `data/`; đóng các dịch vụ rồi sao lưu cả thư mục này.

### Tài khoản demo

| Vai trò | Email |
| --- | --- |
| Author | `author@safespace.local` |
| Moderator | `moderator@safespace.local` |
| Admin | `admin@safespace.local` |

Mật khẩu ban đầu: `LocalDemo-ChangeMe42!` (giá trị `DEMO_PASSWORD` trong `.env` khi seed lần đầu). Đổi biến sau khi seed **không** đổi mật khẩu các tài khoản đã tồn tại. Có thể đăng ký thêm author trên web. Không dùng tài khoản demo trên Internet.

### Thử workflow

1. Đăng nhập author, đăng `Thank you for the thoughtful explanation.` → PUBLISHED.
2. Đăng `You are an idiot.` → HELD trong chế độ demo. Xem tại Bình luận của tôi.
3. Đăng nhập moderator → Kiểm duyệt → Mở case. Brief chạy nền; không cần đợi brief để quyết định.
4. Nhập lý do rồi duyệt, ẩn hoặc yêu cầu xem xét thêm.
5. Author có thể khiếu nại bình luận HIDDEN; moderator chọn UPHELD hoặc OVERTURNED ở case appeal.
6. Author khác report bình luận PUBLISHED → HELD, tạo/mở lại case.
7. Admin xem audit, tạo phiên bản policy mới. Case đang mở đổi context/version; brief cũ không dùng làm brief hiện hành.

## Chạy đầy đủ bằng Docker Compose

Mở Docker Desktop và chờ engine sẵn sàng. Dừng bản native trước nếu đang dùng cổng 8000.

```powershell
Copy-Item .env.example .env  # chỉ khi chưa có .env; không ghi đè key hiện có
docker compose up --build -d
docker compose ps
docker compose logs -f api dispatcher worker
```

Web: **http://localhost:8080**. CSDL và Redis chỉ ở mạng Docker nội bộ. Cổng web/API bind vào loopback. PostgreSQL và Redis dùng named volumes; `docker compose down` giữ dữ liệu. **Không thêm `-v` nếu muốn giữ dữ liệu.**

Compose chạy PostgreSQL 16, Redis 7, API, ML, Celery worker, dispatcher/recovery và Nginx phục vụ frontend. Service `init` chạy Alembic, tạo quyền DB worker và seed demo. Worker chỉ có SELECT trên `brief_jobs`/`review_cases` và UPDATE trên `brief_jobs`; không có quyền sửa comments/decisions. Snapshot đầy đủ nằm trong job, nên worker không cần truy cập trực tiếp dữ liệu người dùng.

Mật khẩu DB trong `.env` nên dùng ký tự URL-safe (chữ, số, `_`, `-`) vì được ghép vào connection URL. Đặt `POSTGRES_PASSWORD`, `WORKER_DB_PASSWORD`, `ML_SERVICE_TOKEN` riêng. Quyền chủ DB ở cấu hình local chỉ phục vụ migrations/seed; khi đưa lên cloud cần tách migration owner và runtime role.

## ML thật và pipeline thực nghiệm

**Mặc định `ML_MODE=demo` dùng các quy tắc minh họa; không phải mô hình huấn luyện, không đạt/khẳng định bất kỳ chỉ tiêu REQ-01/REQ-02 nào.** Giao diện luôn ghi rõ demo. Điểm demo không dùng trong báo cáo thực nghiệm.

Chưa kèm Jigsaw hoặc checkpoint fine-tuned vì người dùng chưa cung cấp. Pipeline hỗ trợ baseline TF-IDF word+char / Logistic Regression OvR và fine-tune DistilBERT 6 sigmoid. Mô hình toxicity có sẵn không được dùng để thay phần tự huấn luyện.

CSV cần `comment_text` và sáu cột `toxic,severe_toxic,obscene,threat,insult,identity_hate` (0/1). Dùng train/validation/test riêng do giảng viên chốt. Script từ chối overlap nội dung giữa các split và nhãn test chưa gán (-1).

```powershell
.\.venv\Scripts\python.exe training/train.py --mode baseline --train data/train.csv --validation data/validation.csv --test data/test.csv --output artifacts/baseline-v1
```

Để fine-tune DistilBERT (CPU chạy được nhưng chậm, GPU phù hợp hơn):

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe training/train.py --mode distilbert --train data/train.csv --validation data/validation.csv --test data/test.csv --output artifacts/distilbert-v1 --epochs 3 --batch-size 8
```

Script không âm thầm cắt text dài ở training/inference. Với DistilBERT, các dòng quá giới hạn tokenizer sẽ báo lỗi: phải lọc/chia đoạn theo quy trình được giảng viên duyệt và ghi rõ số dòng bị loại. API giới hạn 1000 ký tự; tokenizer vẫn kiểm tra số token. Phát hiện ngôn ngữ dùng heuristic và langdetect, có thể sai với text ngắn hoặc trộn ngôn ngữ.

`manifest.json` chứa label map, model/threshold version, ngưỡng, kết quả validation/test, kích thước và hash các split. Thresholds chỉ chọn trên validation; quá trình tìm ngưỡng thử đáp ứng đồng thời Recall any-toxic ≥85% và review ≤30%, ghi `validation_targets_met=false` nếu không tìm được. Không sửa kết quả để giả đạt mục tiêu. Rare labels có Recall/FN riêng. Không có tự động phát hành model sau huấn luyện.

Sau khi đánh giá, chọn bundle bằng `.env`:

```dotenv
ML_MODE=baseline
MODEL_DIR=./artifacts/baseline-v1
```

Khởi động lại ML và API cùng cấu hình. Backend đọc cùng manifest và từ chối model_version không khớp. Docker mount `artifacts/current`: sao chép bundle được chọn vào thư mục này trước khi chạy. Với DistilBERT, đặt `ML_MODE=distilbert` và:

```powershell
docker compose -f compose.yml -f compose.ml.yml up --build -d
```

Có `training/split.py` để chia ngẫu nhiên 80/10/10 cho thử nghiệm phát triển. **Không dùng thay protocol giảng viên** và cần kiểm tra support nhãn hiếm. Chỉ tải model artifact từ nguồn tin cậy vì joblib chứa dữ liệu có thể thực thi khi nạp.

## Kết nối Claude

Điền trên máy trong `.env`, không gửi key vào chat hoặc frontend:

```dotenv
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your-key
ANTHROPIC_MODEL=your-supported-model-id
```

Khởi động lại API/dispatcher/worker. Adapter dùng Messages API với `output_config.format` JSON schema; phải chọn model hỗ trợ structured outputs. Không hard-code model ID vì quyền truy cập/model khả dụng thay đổi theo tài khoản. Schema, clause_id và trích dẫn được kiểm tra trước khi ghi kết quả. Kiểm tra này **không** chứng minh ý nghĩa brief đúng; cần moderator đánh giá rubric. Timeout/retry có giới hạn; brief lỗi không chặn quyết định. Dữ liệu được gửi tới Claude chỉ gồm comment, scores, policy và version/reason cần thiết, không gồm email hay tên author.

Mặc định `LLM_PROVIDER=demo` tạo bản template minh họa, có nhãn DEMO TEMPLATE; không gửi dữ liệu ra ngoài hoặc gọi API trả phí. Không âm thầm chuyển từ Claude lỗi về demo.

## Cấu trúc và ánh xạ component

| Component | Mã nguồn |
| --- | --- |
| C1 Web App | `frontend/src/` |
| C2 Backend | `backend/api.py`, `auth.py`, `services.py`, `models.py` |
| C3 ML Inference | `ml_service/app.py` |
| C4 Redis | `compose.yml`, `backend/tasks.py` |
| C5 Brief Worker | `backend/jobs.py`, `dispatcher.py` |
| C6 LLM API | `backend/jobs.py::generate` |
| C7 PostgreSQL | `backend/models.py`, `migrations/`, Docker volume |
| C8 Training | `training/train.py`, `split.py` |
| C9 Model Artifacts | `artifacts/<version>/manifest.json`, model/tokenizer |

Review Queue là dữ liệu PostgreSQL/SQLite, **không phải** Redis queue. Comment luôn commit PENDING_ANALYSIS trước khi gọi ML; HTTP ML không nằm trong transaction ghi. `case.version` kiểm tra quyết định cũ; comment status, decision, audit, notification commit cùng nhau. Brief snapshot và outbox commit trước publish; task trùng được claim bằng CAS và job_id. Recovery kiểm tra pending sau 30 giây, lease job sau 120 giây, tối đa 3 lần gọi. Hệ thống không tuyên bố exactly-once delivery.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm.cmd run build
npm.cmd exec playwright -- install chromium
npm.cmd exec playwright -- test
```

Pytest dùng DB tạm riêng, bao phủ quyền, idempotency, ML lỗi, report/appeal, optimistic concurrency, rollback khi ghi notification lỗi, late brief, validator và retry; thêm kiểm thử train/load baseline với dữ liệu tổng hợp chỉ để kiểm tra mã. Browser tests cần bản native đang chạy trên 5173 và demo accounts. Có thể dùng Edge đã cài bằng `$env:PLAYWRIGHT_CHANNEL='msedge'`; kiểm thử Docker bằng `$env:TEST_BASE_URL='http://localhost:8080'`. Hai file `requirements-lock-windows.txt` và `requirements-lock-linux.txt` ghi lại phiên bản dependency đã chạy kiểm thử trên từng môi trường; `package-lock.json` khóa dependency frontend. Lệnh benchmark dùng một workspace đánh giá riêng vì sẽ tạo comment thật:

```powershell
.\.venv\Scripts\python.exe scripts/benchmark.py --csv data/test.csv --email author@safespace.local --count 30 --concurrency 1
```

p95 được đo từ HTTP submit đến phản hồi cuối, riêng thời gian brief. Báo cáo phần cứng, concurrency, model, length và tỷ lệ lỗi cùng số đo. Rate limit demo là 40 POST/phút/IP/endpoint; điều chỉnh có kiểm soát khi benchmark tải lớn.

## Chuyển lên domain/cloud sau này

Giữ frontend và API cùng origin, ví dụ `https://community.example.com` và `/api`, để session cookie hoạt động đơn giản. Nginx/Caddy ở ngoài cung cấp HTTPS. Cấu hình `ALLOWED_ORIGINS` đúng domain, `COOKIE_SECURE=true`, `APP_ENV=production`, `DEMO_SEED=false`, ML và LLM thật. Production từ chối khởi động nếu còn demo AI/seed hoặc token ML quá ngắn.

- PostgreSQL: chuyển `DATABASE_URL` và `WORKER_DATABASE_URL` sang DB riêng/managed, dùng TLS theo nhà cung cấp, sao lưu định kỳ; chạy migrations trước khi triển khai.
- Redis: chuyển `REDIS_URL` sang endpoint riêng; không public Redis. Dùng `rediss://` và xác minh TLS khi nhà cung cấp yêu cầu.
- ML: chạy container CPU trước, đo tải rồi mới cấp GPU. `ML_URL` trỏ service private; token nội bộ riêng. Model artifacts mount read-only. Có thể lưu bundle trên object storage rồi tải về volume trước khi khởi động, không cần registry cho MVP.
- Secrets: lấy từ secret manager hoặc biến môi trường server, không đưa `.env` vào image/Git. Session không nằm trong localStorage; cookie HttpOnly có thời hạn 24 giờ.
- LLM: chỉ worker được phép gọi outbound; API key không xuất hiện trong React. Không cung cấp quyền sửa nội dung cho LLM.
- Tạo admin thật bằng `python -m backend.create_admin`; tài khoản demo chỉ phục vụ local. Cần thêm quy trình reset mật khẩu/email verification trước khi mở đăng ký công khai.

## Giới hạn hiện tại

- Demo không chứng minh chất lượng ML/LLM; cần dữ liệu, model, API key và đánh giá thực tế để hoàn thành phần thực nghiệm.
- Chế độ native SQLite + DB worker dành cho phát triển, không thay kiểm thử PostgreSQL/Celery thực tế.
- Rate limiting hiện ở bộ nhớ từng API process; cần shared store/reverse-proxy khi scale nhiều replica.
- Một report hợp lệ tạm giữ nội dung theo workflow chốt; có dedupe và rate limit nhưng vẫn cần cơ chế chống lạm dụng khi mở cho nhiều người thật.
- Dashboard/queue có giới hạn 50/100/200 bản ghi; chưa có tìm kiếm toàn văn hoặc phân trang lớn.
- Chưa có email, push notification, upload media, full social network, tài khoản tổ chức, reset password, tự retrain hoặc phạt khóa tài khoản.
- Bộ migration đầu tiên tạo schema từ ORM hiện tại; các thay đổi schema tiếp theo phải dùng Alembic revision mới, không sửa revision 001 đã áp dụng.

## Tài liệu kỹ thuật đã đối chiếu

- Claude structured outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- Celery tasks và idempotency: https://docs.celeryq.dev/en/stable/userguide/tasks.html
- Hugging Face Transformers: https://huggingface.co/docs/transformers/tasks/sequence_classification
- Bản PDF chốt của nhóm là nguồn yêu cầu chức năng; mã nguồn không tự công nhận đã đạt chỉ tiêu định lượng.
