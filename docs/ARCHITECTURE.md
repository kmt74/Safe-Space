# Kiến trúc và hợp đồng hệ thống

## Các thành phần

| Thành phần | Source chính | Trách nhiệm |
| --- | --- | --- |
| Web | `frontend/src/App.tsx` | Điều phối các workspace và trạng thái UI |
| Bài viết/hội thoại | `frontend/src/posts.tsx` | Hiển thị bài viết, tương tác, phản hồi và điều hướng hội thoại |
| UI dùng chung | `frontend/src/api.ts`, `ui.tsx`, `useDialog.ts` | HTTP client, kiểu callback chung, trạng thái/phân trang và bàn phím dialog |
| API | `backend/api.py`, `accounts.py`, `social.py`, `abuse.py` | HTTP contract, phân quyền, nội dung và kiểm duyệt tài khoản |
| Nghiệp vụ | `backend/services.py`, `schemas.py`, `responses.py` | Định tuyến, policy, case, version và response contract |
| ML | `ml_service/app.py`, `backend/fallback.py`, `circuit.py` | Inference, xác minh release, baseline dự phòng và circuit breaker |
| Jobs | `backend/jobs.py`, `dispatcher.py`, `tasks.py` | Outbox, lease, retry, Celery/local execution và ghi kết quả |
| LLM | `backend/llm_config.py`, `brief_config.py`, `llm_safety.py` | Chọn provider/model, prompt version, redaction và kiểm tra brief |
| Dữ liệu | `backend/models.py`, `db.py`, `migrations/` | SQLite/PostgreSQL, transaction, index và schema history |
| Tài nguyên/vận hành | `guardrails.py`, `alerts.py`, `telemetry.py`, `retention.py` | Quota, lease, cache, cảnh báo và vòng đời dữ liệu |

## Luồng nội dung

1. API xác thực phiên, kiểm tra quyền sở hữu, giới hạn gửi và `Idempotency-Key`; lưu nội dung đang chờ phân tích.
2. ML trả sáu điểm `toxic`, `severe_toxic`, `obscene`, `threat`, `insult`, `identity_hate`, cùng phiên bản model/threshold. Policy quyết định publish/hold; rule shadow chỉ ghi nhận để đánh giá.
3. ML quá tải hoặc không khả dụng giữ nội dung ở trạng thái chờ, có thời điểm thử lại. Dispatcher phục hồi pending/lease hết hạn; baseline dự phòng chỉ dùng theo cấu hình đã xác minh.
4. Moderator mở ca; backend chốt snapshot của comment, policy, scores và review context, kèm provider/model/prompt. Outbox chuyển job cho local executor hoặc Celery worker.
5. Worker lọc dữ liệu riêng tư/chỉ dẫn bất hợp lệ trước khi gọi LLM; đầu ra phải qua schema, quote, clause/action và safety validation. Model dự phòng cũng qua cùng pipeline.
6. Moderator xem nguồn, brief và lịch sử rồi quyết định bằng version/CAS. Backend lưu decision, audit, notification và trạng thái nội dung; tác giả có thể khiếu nại.

Brief là dữ liệu hỗ trợ; AI không trực tiếp ẩn bài hoặc cấm tài khoản. Trạng thái `PENDING_ANALYSIS` và nội dung chưa được công bố không đi vào public feed. Xóa bài không làm phản hồi bên dưới xuất hiện ngoài luồng hiển thị được phép.

## Hợp đồng cấu hình

`backend/config.py` đọc `.env` và process environment qua Pydantic. [Environment mẫu](../config/.env.example) là nơi liệt kê các biến; [SETUP](SETUP.md) giải thích native/demo, đường dẫn host/container và thứ tự ưu tiên.

- `backend/labels.py` giữ thứ tự sáu nhãn dùng chung cho schema, chuẩn bị dữ liệu, training và inference; các tên mode/release cũ được đọc qua lớp tương thích.
- `backend/llm_config.py` là nguồn chung cho ánh xạ model/key và tính hợp lệ của fallback. Snapshot không chứa key. API kiểm tra lựa chọn mà không cần credential của worker.
- `brief_config.py` đóng dấu prompt version. Job cũ không tự đổi prompt/model; prompt không hỗ trợ phải tạo brief mới để có context hiện hành.
- Worker soft/hard timeout, recovery lease và broker visibility được tính từ chuỗi primary/fallback. Cùng provider với cùng model sau trim bị loại; khác model có thể dùng nhưng vẫn chia sẻ quota provider.
- `ML_MODE=transformer` là tên chuẩn. Alias `distilbert` giữ khả năng đọc bundle/cấu hình cũ; release đã seal không bị đổi checksum để chuẩn hóa tên.
- Native mặc định SQLite + local jobs + memory guardrails. Production dùng PostgreSQL + Redis/Celery, secure cookie, HTTPS origins và không demo seed.

## Cô lập dữ liệu và quyền

PostgreSQL dùng `ss_owner` cho migration/grants, `ss_api` cho API/dispatcher và `ss_worker` cho worker. Các topology ứng dụng và test dùng project/volume riêng; [test quyền](TESTING.md) chạy trên container tạm. Lịch sử migration có nhánh merge được giữ để nâng DB cũ đúng đường đi.

LLM chỉ nhận context theo allowlist. PII/credential nhận diện được thay bằng placeholder; mapping chỉ ở memory của lần gọi. Quote được kiểm tra trên bản đã che rồi server ánh xạ về đoạn gốc cho moderator có quyền xem. Brief/snapshot trong DB vẫn thuộc retention của ứng dụng; redaction khi gửi LLM không có nghĩa toàn bộ database đã ẩn danh.

Guardrails chia sẻ qua Redis cho deployment nhiều tiến trình: quota, concurrency lease và exact-input cache theo release. Memory chỉ dành cho development. Khi guardrails lỗi, hệ thống trì hoãn tác vụ thay vì bỏ qua ngân sách. Hiệu lực giới hạn USD, chất lượng ngữ nghĩa và capacity production vẫn cần kiểm chứng riêng.

## Giao diện và triển khai

Frontend chỉ gọi `/api`, dùng cookie phiên cùng origin. Native dùng Vite proxy; Docker dùng Nginx; Vercel proxy đến backend tunnel. API key không nằm trong `VITE_*` hoặc static bundle. Caddy/Tunnel cung cấp HTTPS theo topology; database, Redis và ML không được mở public trong production.

[Kiểm thử](TESTING.md) xác nhận hợp đồng trên các stack cô lập. [Vận hành](OPERATIONS.md) mô tả cách cập nhật/khôi phục; [báo cáo lịch sử](reports/README.md) lưu bằng chứng theo môi trường, không xác định cấu hình runtime đang chạy.
