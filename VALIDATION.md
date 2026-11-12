# Kiểm chứng sau hoàn thiện code ngày 12 tháng 11 năm 2026

- **Pytest: 41 passed**, 1 deprecation warning TestClient, 135,89 giây. Gồm strict ML contract/version, nonblank/evidence brief, hơn 100 comment + ownership, appeal snapshot, pin cấu hình khi đổi defaults, legacy/unsupported prompt history, admin workflow/search, unavailable policy, migration/restore và CLI đổi mật khẩu hủy session. API tests dùng SQLite tạm và HTTP/provider mock; baseline training test dùng dữ liệu tổng hợp.
- **Frontend build: PASS. Playwright mới: 3 passed** trên Edge, 11,4 giây, API được mock: retry sau mất response giữ key; phân trang + thông báo mở comment HIDDEN cũ; thiếu policy vẫn manual review và xem brief STALE; có kiểm tra overflow mobile. `workflow.spec.ts` demo tích hợp cũ chưa chạy lại trong đợt này.
- **Baseline/Gemini thật: PASS** qua `scripts/check_ai.py --provider gemini --check-llm`; dùng model tài khoản hiện có `gemini-3-flash-preview`, một request tổng hợp, schema/quote/clause hợp lệ. Đây là kiểm tra kết nối/adapter, không chứng minh tỷ lệ brief phù hợp 90% hay toàn luồng job thật của phiên bản mới.
- Docker SQLite build/up thành công; API/ML/Redis healthy, Celery inspect ping `pong`. Sau rebuild cuối, ML preflight tiếp tục PASS với fingerprint release hiện tại. Web vẫn ở http://localhost:8080.
- **Backup/restore thật: PASS.** Backup trước sửa có revision 002; app upgrade lên 003. Backup sau upgrade và restore ra file mới giữ cùng SHA-256; 10 comments, 6 cases, 2 decisions, 2 appeals, 26 audit events. Không tạo thêm comment/decision/appeal trong DB ứng dụng để chạy test. Snapshot ở `backups/`, bản restore thử ở `logs/handoff/`, đều bị bỏ qua Git.
- **Release/package: PASS.** Bundle baseline hiện có được bổ sung SHA-256 và verify; unit test phát hiện sửa artifact sau cache clear. Script đóng gói chạy được với model, archive không chứa DB, `.env` hoặc configured provider key. Chưa chạy campaign rollback toàn stack; provenance huấn luyện của baseline cũ vẫn giới hạn như snapshot audit.
- **Production config: PASS ở mức cấu hình.** Compose SQLite/production parse thành công; Nginx production `nginx -t` qua; Caddy validate qua với domain placeholder. Redis thật chấp nhận đúng 2/5 request đồng thời ở ngưỡng 2. Chưa có deploy/DNS/TLS certificate hay nghiệm thu HTTPS public.
- Git diff whitespace check qua; staged source được kiểm tra không chứa `.env` hoặc Gemini/Anthropic key đang cấu hình.
- Chưa train DistilBERT vì thiếu dataset/splits chung; chưa thực hiện evaluator/benchmark campaign/human ratings/user study. Những kết quả recall trong manifest cũ không được nâng thành chất lượng đạt chuẩn sau đợt sửa code.

# Snapshot audit trước sửa code ngày 12 tháng 11 năm 2026

- Chạy lại pytest: 27 passed trong 50,19 giây, 1 deprecation warning của TestClient. Frontend TypeScript/Vite build qua; Playwright discovery thấy 1 test, chưa chạy lại E2E trong lần audit này.
- Web/API/ML health HTTP 200; modes live là baseline/Gemini/Celery. ML preflight inference thật qua. Không gọi thêm LLM trả phí hoặc sửa dữ liệu ứng dụng.
- Năm probe trên SQLite tạm tái hiện: ML response sai content_version vẫn publish; boolean scores được chấp nhận; brief rỗng/summary bịa vẫn qua validator; comment HIDDEN cũ không có trong mine khi có thêm 100 comment; snapshot appeal thiếu lý do appeal. Probe và output ở `logs/audit-20261112/`.
- Đọc lại manifest: test recall 83,97%, review rate 11,40%; chưa tái tính vì workspace không có CSV split. Chỉ tìm thấy bundle baseline. Policy hiện tại trùng seed, chưa có hồ sơ xác nhận policy chung.
- Báo cáo mới: [READINESS_REVIEW.md](READINESS_REVIEW.md); kế hoạch đã cập nhật: [PLAN.md](PLAN.md). Các mục tiêu ML/LLM/latency và user value vẫn chưa có đủ bằng chứng nghiệm thu.

# Thiết lập và kiểm tra local ngày 6 tháng 11 năm 2026

## Trạng thái sau khi nhận API key

- Đã chạy stack `compose.sqlite.yml`: Nginx, FastAPI, baseline ML, Redis, Celery worker và dispatcher; giữ SQLite `data/safespace.db`. API/ML/Redis healthy; Celery inspect ping trả `pong`.
- Web `http://localhost:8080`, API docs `http://localhost:8000/docs`, API health qua Nginx đều HTTP 200. Health xác nhận `ml_mode=baseline`, `llm_provider=gemini`, `job_mode=celery`.
- Đã gọi Gemini thật với model người dùng chọn `gemini-3-flash-preview`, xác minh schema/quotes/clause IDs thành công.
- Smoke test toàn luồng qua Nginx: author đăng một comment tổng hợp để kiểm tra, baseline chuyển HELD, moderator mở case, outbox phát task qua Redis/Celery, brief Gemini đạt READY ở attempt 1, worker duration 11732,98 ms. Không gửi quyết định kiểm duyệt cuối cùng tự động. Case tổng hợp này được giữ trong queue để người dùng xem.
- Bằng chứng không chứa key ở `logs/real-ai-smoke.json`. Đã sao lưu SQLite thêm một lần trước chuyển stack; tắt seed mới, giữ dữ liệu và tài khoản cũ.
- Docker Desktop đã khởi động. Hai container API/web của bản SafeSpace cũ ở thư mục khác được dừng để giải phóng cổng 8000/8080; không xóa container hoặc dữ liệu. Bản native cổng 5173 đã dừng.
- Đây là xác minh kết nối và workflow thật, chưa phải đo chất lượng LLM 90%, recall ML hoặc p95 routing theo đề.

Chuẩn bị AI và worker thật sau setup:

- Adapter Gemini dùng key qua header, không đặt key trong URL; một provider call mỗi job attempt, kiểm tra finish reason và bỏ qua thought parts. Đã bổ sung 11 test; toàn bộ 27/27 pytest qua trong 79,73 giây với provider mock.
- Có mẫu cấu hình Gemini trong `.env.example`, truyền Gemini config cho worker Compose và lệnh `scripts/check_ai.py` kiểm tra ML/LLM mà không sửa DB.
- `compose.sqlite.yml` giữ SQLite, dùng baseline + Gemini + Redis/Celery thật, tắt seed và chỉ cấp Gemini key cho worker. Docker image dùng lockfile Linux. `docker compose -f compose.sqlite.yml config --quiet` đã qua với key placeholder chỉ dành cho kiểm tra cấu hình.
- Trước khi nhận key và mở Docker: preflight xác nhận ML hoạt động và báo `NOT_CONFIGURED` cho Gemini, không gửi API request ra ngoài. Kết quả sau khi nhận key được ghi ở mục trên.

- Đã tạo `.venv` bằng Python 3.12.7 và cài `requirements-lock-windows.txt`; `pip check` không phát hiện dependency hỏng.
- `.env` dùng `ML_MODE=baseline`, bundle `artifacts/current` phiên bản `baseline-20261103-185321`; LLM vẫn là demo, worker local, DB SQLite.
- ML health và predict đều HTTP 200, prediction có đủ sáu nhãn. Artifact chạy được với scikit-learn 1.9.1 trong `.venv`; Python ngoài `.venv` chưa được thay đổi.
- 16/16 kiểm thử pytest qua trong 63,55 giây. Đây là test workflow/mock và synthetic training, không phải tái đánh giá chất lượng Jigsaw.
- Playwright trên Microsoft Edge: 1/1 test qua với baseline thật và brief demo, kiểm tra đăng bình luận, moderator mở case, nhận brief nền, HIDE, author appeal và mobile. Đã sửa assertion tiêu đề cũ để khớp UI hiện tại.
- Browser workflow chạy trên DB riêng `data/setup-e2e.db`; sau kiểm tra đã dừng stack thử nghiệm và chạy lại bằng `data/safespace.db` hiện có.
- Đã sao lưu SQLite trước setup tại `data/backups/pre-setup-20261106.sqlite3`.
- Web `http://localhost:5173`, API docs `http://localhost:8000/docs`, API health và ML health đều HTTP 200; đăng nhập author/moderator/admin demo thành công trên DB hiện tại.
- Launcher hỗ trợ `Start-Local.ps1 -Detach` và `Start-Local.ps1 -Stop`, dùng lockfile Windows. Đã thử dừng và khởi chạy nền bằng launcher.

Ở bước setup native ban đầu, LLM vẫn là demo. Sau đó đã chuyển sang Gemini/Redis/Celery thật như kết quả đầu tài liệu; PostgreSQL không được dùng trong stack SQLite. Các chỉ tiêu ML/LLM/latency trong đề vẫn cần đánh giá theo `EVALUATION_PLAN.md`.

# Kiểm tra triển khai local ngày 30 tháng 10 năm 2026

- Backend: 15 kiểm thử pytest đã qua. DB kiểm thử tạm riêng; không dùng dữ liệu người dùng.
- Baseline: train/export/load được pipeline TF-IDF + Logistic Regression OvR trên dữ liệu tổng hợp kiểm thử; sáu đầu ra và manifest hợp lệ. Đây không phải đánh giá Jigsaw.
- Frontend: TypeScript typecheck và Vite production build thành công.
- Trình duyệt: Playwright trên Microsoft Edge chạy qua đăng nhập, tạo comment HELD, moderator mở case, nhận brief nền, HIDE và author appeal. Đã chạy với cả native mode và Docker mode.
- Đã xem ảnh desktop dashboard, review và màn hình mobile; mobile không tràn ngang ở chiều rộng 390px.
- Docker: PostgreSQL, Redis, ML, API báo healthy; Nginx, dispatcher và Celery worker hoạt động. Log worker xác nhận nhận và hoàn thành task tạo brief qua Redis.
- Quyền DB worker: `current_user = safespace_worker`; không có UPDATE trên comments, decisions, review_cases; có UPDATE trên brief_jobs.
- Đã chuẩn bị `.env.example`, launcher native, Alembic, Docker Compose, model mount và hướng dẫn domain/cloud.

Chưa xác minh: fine-tune/evaluate DistilBERT trên bộ Jigsaw thật, recall/review rate/F1 theo protocol BTL, chất lượng brief của Claude và chi phí/độ trễ API thật. Cần dataset/checkpoint và API key/model ID để kiểm tra các phần này. Điểm demo và template brief không dùng để kết luận đạt chỉ tiêu.

Các URL đang chạy local không phải triển khai public. Không có cloud resource nào được tạo, không dùng API trả phí trong lần triển khai này.
