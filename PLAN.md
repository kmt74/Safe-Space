# Kế hoạch hoàn thiện SafeSpace

Cập nhật: 30/10/2026. Thư mục làm việc: `D:\Workspace\Safe-Space`.

Mục tiêu trước mắt: chạy đầy đủ kiến trúc trên localhost bằng Docker Compose, thay ML/brief demo bằng model tự huấn luyện và Claude thật, sau đó đo và báo cáo kết quả. Triển khai domain là giai đoạn sau.

Các ô đã đánh dấu bên dưới thể hiện phần mã nguồn đã có. Kết quả kiểm thử trước đây nằm trong [VALIDATION.md](VALIDATION.md); không có nghĩa đã đạt chất lượng ML/LLM hoặc đã kiểm thử production.

## 1. Hiện trạng theo component

| Component | Đã có trong mã nguồn | Cần làm để hoàn thiện |
| --- | --- | --- |
| C1 — Web App | React, TypeScript; author, moderator, admin; comment, report, appeal, review, policy, audit | Kiểm thử đầy đủ với model/Claude thật; rà lại trạng thái loading/error; bổ sung phân trang nếu vượt giới hạn danh sách hiện tại |
| C2 — Backend API | FastAPI; xác thực, phân quyền, routing, quyết định, audit, thông báo trong web, version check | Chốt policy thật; kiểm thử đồng thời và lỗi trên PostgreSQL; đo độ trễ; bổ sung rate limit dùng chung trước khi chạy nhiều API process |
| C3 — ML Inference | HTTP service riêng; hỗ trợ demo, baseline và DistilBERT; 6 điểm nhãn | Nạp bundle đã huấn luyện; kiểm tra version/ngưỡng; đo latency và kiểm tra input ngoài phạm vi |
| C4 — Redis | Broker Celery, volume lưu dữ liệu trong Compose | Kiểm tra mất kết nối, restart và khôi phục việc gửi task |
| C5 — Brief Worker | Celery, outbox/dispatcher, retry giới hạn, validator, phát hiện brief cũ | Kiểm thử với Claude thật; đo retry, lỗi và chi phí; xác minh worker không sửa quyết định |
| C6 — Claude API | Adapter Messages API và structured JSON | Cần tài khoản, ngân sách, API key, model ID hỗ trợ structured outputs; đánh giá chất lượng brief |
| C7 — PostgreSQL | ORM, Alembic, volumes; role riêng cho worker | Kiểm tra backup/restore; tách migration owner và API runtime role trước production |
| C8 — Training | Baseline TF-IDF + Logistic Regression OvR; fine-tune DistilBERT; đánh giá 6 nhãn | Chuẩn bị Jigsaw và protocol chia dữ liệu; train thật; so sánh và lưu bằng chứng thực nghiệm |
| C9 — Model Artifacts | Manifest, model/tokenizer, ngưỡng/version; mount read-only | Chọn bundle đạt tiêu chí; lưu bản cũ và hash; thử thay phiên bản và rollback |

**Hai chế độ chạy:** native dùng SQLite và worker local để phát triển nhanh; Docker dùng PostgreSQL + Redis + Celery để kiểm thử đúng các component của kiến trúc. Dùng Docker cho buổi nghiệm thu tích hợp.

## 2. Những gì nhóm cần chuẩn bị

| Đầu vào | Bắt buộc khi nào? | Đặt ở đâu / xử lý thế nào? |
| --- | --- | --- |
| Docker Desktop đang chạy, Git | Chạy đầy đủ trên localhost | Kiểm tra `docker version`, `docker compose version`, `git --version` |
| Python 3.12, Node.js/npm | Train/test trên máy hoặc chạy native | Tạo `.venv` mới tại thư mục hiện tại; dùng `npm ci` với lockfile |
| Dữ liệu Jigsaw và protocol đánh giá được chốt | Hoàn thành ML thật | CSV trong `data/`; không push dataset lên Git |
| Policy có clause ID, phiên bản và ví dụ áp dụng | Routing và brief có ý nghĩa | Chốt với nhóm, tạo policy bằng tài khoản admin; rà lại policy seed minh họa |
| Claude API key và model ID | Kiểm thử brief thật | Chỉ điền `.env` trên máy; đặt giới hạn chi tiêu ở tài khoản nhà cung cấp |
| Máy có GPU nếu có | Giúp fine-tune DistilBERT | Có thể train trên máy khác rồi tải bundle về; inference vẫn đo trên máy phục vụ thực tế |
| Domain và máy chủ | Giai đoạn triển khai sau | Chưa cần mua để hoàn thành localhost |

Không cần cloud PostgreSQL, cloud Redis hoặc dịch vụ ML trả phí cho giai đoạn localhost. Model có thể train ở môi trường khác nhưng C3 vẫn chạy bằng container local.

## 3. P0 — Thiết lập localhost đúng kiến trúc

- [x] Đã có mã nguồn, Dockerfiles, Compose, migration, `.env.example` và hướng dẫn chạy.
- [ ] Mở terminal tại `D:\Workspace\Safe-Space` và bật Docker Desktop.
- [ ] Giữ `.env` hiện có; chỉ tạo từ `.env.example` nếu file chưa tồn tại.
- [ ] Kiểm tra các cấu hình bên dưới; không đưa giá trị secret vào báo cáo/log/Git.

| Biến | Cấu hình local / ý nghĩa |
| --- | --- |
| `APP_ENV` | `development` trong giai đoạn local |
| `POSTGRES_PASSWORD`, `WORKER_DB_PASSWORD` | Hai mật khẩu riêng; dùng ký tự URL-safe vì Compose ghép vào DB URL |
| `ML_SERVICE_TOKEN` | Token nội bộ ngẫu nhiên đủ dài; API và ML dùng cùng giá trị |
| `ML_MODE` | Ban đầu `demo`, sau đó `baseline` hoặc `distilbert` |
| `MODEL_DIR` | Native: thư mục bundle; Docker: Compose đặt `/models`, mount từ `artifacts/current` |
| `LLM_PROVIDER` | Ban đầu `demo`, khi có key chuyển `anthropic` |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Chỉ điền khi dùng Claude thật; model phải hỗ trợ schema đang dùng |
| `ALLOWED_ORIGINS` | Giữ origin localhost cần dùng; web Docker ở `http://localhost:8080` |
| `COOKIE_SECURE` | `false` cho HTTP localhost; `true` khi dùng HTTPS production |
| `DEMO_SEED`, `DEMO_PASSWORD` | Chỉ dùng tài khoản seed cho local; sửa biến không đổi mật khẩu đã lưu trong DB |
| `ML_TIMEOUT_SECONDS` | Hiện là 1.2 giây; đo thực tế trước khi điều chỉnh để vẫn đáp ứng ngân sách độ trễ |
| `LLM_TIMEOUT_SECONDS`, `JOB_MAX_ATTEMPTS` | Hiện 40 giây và 3 lần; kiểm tra thời gian chờ/chi phí khi retry |

`compose.yml` đã đặt `JOB_MODE=celery`, DB URL, Redis URL và ML URL nội bộ. Sửa riêng `DATABASE_URL` trong `.env` **chưa đủ** để chuyển Compose sang managed DB vì `environment` trong Compose có ưu tiên cao hơn `env_file` ([Docker docs](https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/)).

```powershell
Set-Location -LiteralPath 'D:\Workspace\Safe-Space'
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item .env.example .env }
docker compose up --build -d
docker compose ps
docker compose logs --tail 100 api dispatcher worker
```

- [ ] API/ML/PostgreSQL/Redis healthy; worker, dispatcher và web hoạt động; `init` kết thúc với exit code 0.
- [ ] Truy cập `http://localhost:8080`, đăng nhập đủ ba vai trò và chạy workflow trong README.
- [ ] Kiểm tra container được tạo từ thư mục mới. Compose có tên cố định `safespace`, nên thư mục cũ và mới điều khiển cùng project trên cùng Docker engine; không khởi chạy hai bản đồng thời.
- [ ] Nếu đã có PostgreSQL volume: giữ mật khẩu khớp DB hiện có. Đổi `POSTGRES_PASSWORD` trong `.env` không tự đổi mật khẩu DB đã khởi tạo; cần quy trình đổi mật khẩu riêng.

**Hoàn thành P0 khi:** chạy được toàn bộ workflow và task brief thực sự đi qua Redis/Celery. Chưa dùng kết quả demo để đánh giá chất lượng.

## 4. P1 — Dữ liệu và mô hình thật

### 4.1. Chuẩn bị dữ liệu

- [ ] Lấy Jigsaw đúng nguồn/quyền sử dụng và chốt train/validation/test theo yêu cầu BTL.
- [ ] Chuẩn hóa CSV gồm `comment_text` và `toxic,severe_toxic,obscene,threat,insult,identity_hate`, nhãn 0/1. Nếu dùng official test, ghép nhãn theo ID và loại các hàng chưa gán nhãn theo protocol đã ghi lại.
- [ ] Kiểm tra text rỗng, trùng trong/giữa split, phân bố và số mẫu dương của từng nhãn, nhất là threat/identity_hate/severe_toxic.
- [ ] Chốt cách xử lý comment quá dài và ngôn ngữ khác tiếng Anh. Ghi số mẫu loại/chia đoạn; không cắt text âm thầm. Web hiện giới hạn 1000 ký tự, DistilBERT còn có giới hạn token riêng.
- [ ] Lưu hash, nguồn, seed, cách chia và số dòng trong báo cáo thực nghiệm. Không dùng test để chọn ngưỡng hoặc chọn cấu hình qua nhiều vòng thử.

### 4.2. Huấn luyện và so sánh

Chạy ở thư mục gốc; nếu chưa có môi trường Python:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe training/train.py --mode baseline --train data/train.csv --validation data/validation.csv --test data/test.csv --output artifacts/baseline-v1
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe training/train.py --mode distilbert --train data/train.csv --validation data/validation.csv --test data/test.csv --output artifacts/distilbert-v1 --epochs 3 --batch-size 8
```

- [ ] Train baseline trước để kiểm tra dữ liệu và pipeline, rồi fine-tune DistilBERT.
- [ ] Ghi phiên bản thư viện, phần cứng, seed, hyperparameter, thời gian train và bộ nhớ sử dụng. Các lần chạy sau dùng thư mục output phiên bản mới.
- [ ] Dùng validation để chốt cấu hình và ngưỡng từng nhãn; giữ test riêng cho kết luận cuối. Script hiện tạo metrics test mỗi lần chạy, nên không dùng các số đó để tiếp tục chọn mô hình.
- [ ] Báo cáo macro/micro F1, precision/recall/F1/FN/support theo nhãn, any-toxic recall, tỷ lệ được routing sang review và false positive trên non-toxic.
- [ ] Đối chiếu mục tiêu recall any-toxic ≥85% và review ≤30%. Nếu không đạt đồng thời, ghi rõ mức đạt, nguyên nhân và trade-off; không coi `validation_targets_met` là bảo đảm trên test.
- [ ] Tách tỷ lệ review do ngưỡng ML trong dataset khỏi tổng workload vận hành, vốn còn có fallback, report và appeal.

Pipeline dùng DistilBERT cho **multi-label**, 6 sigmoid độc lập; không dùng softmax chọn duy nhất một nhãn. [Tài liệu Hugging Face](https://huggingface.co/docs/transformers/tasks/sequence_classification) là tài liệu tham khảo cho fine-tuning/inference; ví dụ phân loại cảm xúc trên trang đó không thay protocol Jigsaw của nhóm.

### 4.3. Đưa model vào C3

- [ ] Kiểm tra `manifest.json`, label order, model/threshold version, metrics và checksum bundle.
- [ ] Lưu nguyên bundle phiên bản đã chọn; sao chép model/tokenizer/manifest vào `artifacts/current`. Chỉ một bundle được chọn ở thư mục này, không trộn file hai phiên bản.
- [ ] Đặt `ML_MODE=baseline` hoặc `distilbert` trong `.env`. Với DistilBERT dùng lệnh dưới; baseline dùng Compose thông thường.

```powershell
docker compose -f compose.yml -f compose.ml.yml up --build -d
```

- [ ] API và ML đọc cùng manifest; kiểm tra kết quả chứa đúng version, đủ sáu điểm và routing theo ngưỡng đã chọn.
- [ ] Thử mismatch version, missing artifact, quá token và ML timeout: kết quả phải vào manual review theo fallback, không tự publish khi chưa phân tích.
- [ ] Thử rollback bằng bundle phiên bản trước và khởi động lại các service đọc manifest.

**Hoàn thành P1 khi:** model tự train chạy trong C3, có báo cáo so sánh và kết quả test có thể kiểm tra lại; đã bỏ chế độ demo ML.

## 5. P2 — Claude và Moderator Brief thật

- [ ] Điền `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` trong `.env`; chọn model khả dụng có hỗ trợ structured outputs theo [Claude docs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs).
- [ ] Chốt policy thật trước khi đánh giá brief; mỗi điều khoản có ID ổn định và phiên bản.
- [ ] Tạo lại container để cập nhật environment; chỉ `docker compose restart` không nạp biến môi trường container mới.

```powershell
docker compose up -d --force-recreate api dispatcher worker
```

Nếu dùng DistilBERT, thêm cùng `-f compose.yml -f compose.ml.yml` vào lệnh Compose.

- [ ] Mở case và kiểm tra worker gọi Claude, lưu JSON, hiển thị nhãn AI-generated cạnh comment gốc. Brief chạy nền; moderator không phải chờ brief để quyết định.
- [ ] Xác minh schema, clause ID tồn tại và quote là đoạn nguyên văn; thử output sai, từ chối trả lời, hết token, timeout, 429 và API key sai.
- [ ] Thử comment chứa hướng dẫn đánh lừa LLM; kết quả không được biến thành lệnh điều khiển hệ thống.
- [ ] Thử case đã đóng/đổi policy khi brief còn chạy: brief cũ không được dùng làm kết quả hiện hành.
- [ ] Hai người trong nhóm chấm một tập case được chọn trước: đúng bằng chứng, đúng policy, không suy diễn, dễ đọc, có ích cho moderator. Ghi cả trường hợp sai và bất đồng.
- [ ] Bổ sung thống kê token/chi phí theo model và tỷ lệ lỗi nếu cần báo cáo; mã hiện có duration nhưng chưa có hệ thống theo dõi chi phí đầy đủ.

**Hoàn thành P2 khi:** có brief thật đã qua validator và đánh giá của người; brief thất bại không chặn quyết định; LLM không có quyền thay trạng thái comment.

## 6. P3 — Kiểm thử đáp ứng yêu cầu và assumption

| Nội dung cần chứng minh | Cách kiểm tra | Kết quả mong đợi |
| --- | --- | --- |
| ML 6 nhãn, phù hợp phạm vi tiếng Anh | Dataset riêng và mẫu input biên | Có metrics theo nhãn; input ngoài phạm vi được xử lý rõ ràng |
| Routing theo policy/ngưỡng | Mẫu dưới/trên ngưỡng; đổi policy | Risk/status đúng; lưu model, threshold và policy version |
| Fallback khi C3 lỗi | Dừng ML hoặc giả lập timeout sau khi comment được lưu | `UNANALYZED` và case manual review; không mất comment |
| Human review | APPROVE/HIDE/REQUEST_MORE_REVIEW | Status, reason, audit và thông báo nhất quán |
| Report và appeal | Published → report; hidden → appeal → re-review | HELD/queue và UPHELD/OVERTURNED đúng quyền, đúng lịch sử |
| Hai moderator cùng thao tác | Gửi hai quyết định từ cùng case version | Một quyết định hợp lệ; quyết định cũ bị từ chối |
| Async brief và retry | Dừng Redis/worker, gửi task trùng, khôi phục | Job được khôi phục; không có quyền ghi quyết định; retry hữu hạn |
| Phân quyền | Author gọi API admin; worker thử UPDATE comments | Bị từ chối ở API/DB; không lộ dữ liệu không được phép xem |
| Lưu trữ và phục hồi | Restart container; backup rồi restore vào DB riêng | Khôi phục được comment, case, decision, policy và audit |
| Độ trễ | Benchmark với model thật, tải và phần cứng được công bố | Đối chiếu p95 ≤3 giây cho submit/routing; đo brief riêng |

Các kiểm thử đã có chưa thay thế các tình huống tích hợp PostgreSQL/Redis thật. Bổ sung test có ý nghĩa cho các dòng còn thiếu thay vì chỉ đánh dấu đã chạy unit test.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Push-Location frontend
npm.cmd ci
npm.cmd run build
$env:PLAYWRIGHT_CHANNEL='msedge'
$env:TEST_BASE_URL='http://localhost:8080'
npm.cmd exec playwright -- test
Pop-Location
```

Lệnh trình duyệt trên cần Edge và Docker demo accounts. Nếu không có Edge, cài Chromium qua Playwright và bỏ biến channel. Test tạo dữ liệu: dùng môi trường kiểm thử riêng.

```powershell
.\.venv\Scripts\python.exe scripts/benchmark.py --base http://localhost:8000 --csv data/test.csv --email author@safespace.local --count 30 --concurrency 1
```

- [ ] Chạy benchmark trên DB đánh giá riêng; tăng tải từng bước. Tránh kết luận từ 30 mẫu hoặc chỉ một concurrency; đây là lệnh smoke test ban đầu.
- [ ] Báo cáo p50/p95, số mẫu, cold/warm, tải, CPU/RAM, độ dài text, tỷ lệ HTTP lỗi và fallback. Script hiện xuất p95 trên HTTP 201, nên phải phân tích thêm các response lỗi và status UNANALYZED, không dùng p95 thấp do fallback để kết luận ML nhanh.
- [ ] Tính đến rate limit hiện tại khi đo; tách 429 do giới hạn request khỏi lỗi hệ thống.
- [ ] Thêm CI chạy pytest và frontend build trên push/PR; dùng DB tạm và mock, không dùng secret Claude hay dữ liệu người dùng.
- [ ] Cập nhật `VALIDATION.md` với kết quả đo thật và các mục chưa đạt.

**Hoàn thành localhost khi:** P0–P3 có bằng chứng, mô hình/LLM thật hoạt động, các workflow và fallback qua kiểm thử; mọi chỉ tiêu chưa đạt được ghi minh bạch.

## 7. P4 — Domain/cloud sau khi localhost ổn định

Phương án ban đầu: một máy chủ chạy Docker Compose, reverse proxy HTTPS, frontend và `/api` cùng origin; PostgreSQL/Redis/ML chỉ ở mạng nội bộ. Chỉ tách ML sang máy khác hoặc dùng managed DB khi đo tải/khả năng vận hành cho thấy cần thiết. Không cần thêm Kubernetes cho phạm vi hiện tại.

- [ ] Tạo cấu hình production riêng: secrets riêng, `APP_ENV=production`, `DEMO_SEED=false`, `COOKIE_SECURE=true`, origin chính xác, ML/LLM thật.
- [ ] Rà lại environment theo từng service. Compose local chưa phải cấu hình production: cần bỏ quyền/secret DB owner khỏi runtime, chỉ chuyển Claude key cho worker, chuyển rõ biến production tới service cần kiểm tra.
- [ ] Nếu dùng managed DB/Redis, sửa các `environment` trong Compose; không chỉ sửa `.env`. Cấu hình TLS theo nhà cung cấp và giữ quyền riêng cho migrations/API/worker.
- [ ] Tạo DB production sạch và admin thật bằng `python -m backend.create_admin`; không đưa database có tài khoản demo lên Internet. Tắt seed không xóa tài khoản đã tạo.
- [ ] Thiết lập DNS, HTTPS, reverse proxy, cookie và trusted proxy; thử login/CSRF/origin từ domain thật.
- [ ] Giới hạn outbound theo component nếu muốn bảo đảm chỉ worker gọi LLM. Compose hiện chưa tự áp đặt chính sách egress này.
- [ ] Trước khi mở đăng ký công khai: bổ sung xác minh email, reset mật khẩu, rate limit dùng chung và chống report lạm dụng.
- [ ] Backup PostgreSQL, thử restore; lưu artifacts theo version ở nơi riêng, kiểm tra hash trước khi load; giữ bản trước để rollback.
- [ ] Theo dõi latency, ML timeout, số case tồn, job retry/failed, lỗi API và dung lượng DB. Hạn chế log nguyên văn comment và không log secrets.
- [ ] Viết quy trình deploy: backup → migration → cập nhật image/model → health check → smoke test; chốt cách rollback khi migration không tương thích.

**Hoàn thành P4 khi:** domain HTTPS hoạt động, runtime không dùng quyền owner/demo account, restore và rollback được thử, có theo dõi lỗi và tài liệu vận hành.

## 8. Thứ tự thực hiện và sản phẩm bàn giao

| Thứ tự | Công việc | Sản phẩm |
| --- | --- | --- |
| 1 | P0: Docker local + policy | Toàn bộ service và workflow chạy ở thư mục hiện tại |
| 2 | P1: dữ liệu → baseline → DistilBERT → chọn bundle | Protocol, metrics, manifest và model được chọn |
| 3 | P2: Claude + đánh giá brief | Cấu hình thật, rubric và kết quả chấm |
| 4 | P3: tích hợp, lỗi, concurrency, hiệu năng, CI | Báo cáo kiểm thử và danh sách hạn chế còn lại |
| 5 | P4: domain và vận hành | Cấu hình production, hướng dẫn deploy/backup/rollback |

Nhóm có thể chuẩn bị dataset và Claude key song song. Chưa cần triển khai cloud để hoàn thành bốn bước đầu.

Repository lưu source, lockfiles, migration, test và tài liệu. `.env`, dữ liệu, checkpoint, database, log và cache được giữ ngoài Git; `.env.example` chỉ chứa cấu hình mẫu. Dùng [README.md](README.md) cho thao tác chạy hằng ngày và file này để theo dõi phần còn thiếu.
