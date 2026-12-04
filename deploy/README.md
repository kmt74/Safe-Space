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
LLM_PROVIDER=gemini
GEMINI_API_KEY=replace-with-your-own-key
GEMINI_MODEL=replace-with-your-accessible-model-name
ML_MODE=transformer
MODEL_BUNDLE_DIR=/opt/safespace/models/minilm-v1
ML_FALLBACK_ENABLED=true
FALLBACK_MODEL_BUNDLE_DIR=/opt/safespace/models/baseline
REGISTRATION_ENABLED=false
```

`LLM_PROVIDER` chọn `gemini`, `anthropic` hoặc `openrouter`; model chính tương ứng là `GEMINI_MODEL`, `ANTHROPIC_MODEL` hoặc `LLM_MODEL`, cùng key theo provider. Compose không ép Gemini hoặc chọn tên model thật. Fallback tùy chọn cần `LLM_FALLBACK_PROVIDER`, `LLM_FALLBACK_MODEL` và key tương ứng; cho phép cùng provider khi model khác nhau. Hai model OpenRouter dùng chung key, quota của provider và gateway nên không dự phòng được lỗi toàn bộ OpenRouter hoặc hết quota chung. Giữ hai biến fallback trống nếu chưa có model dự phòng; không đặt model/key mẫu thành cấu hình đang dùng. Provider/model, fallback, timeout, token budget và quota được truyền thống nhất tới API/worker/dispatcher; key chỉ cấp cho worker trong production/SQLite.

OpenRouter mặc định dùng `OPENROUTER_OUTPUT_MODE=json_schema`. Với model hỗ trợ `tools`/`tool_choice` nhưng không hỗ trợ `response_format` (như `nvidia/nemotron-3.5-lightning:free`), đặt `OPENROUTER_OUTPUT_MODE=tool`: adapter yêu cầu một function call chứa brief theo schema, không thực thi công cụ hay hành động kiểm duyệt. Cả hai chế độ đều kiểm tra schema, trích dẫn và an toàn đầu ra trước khi chấp nhận; đầu ra lỗi vẫn kích hoạt fallback. `OPENROUTER_REASONING=default` giữ mặc định của nhà cung cấp; dùng `enabled` hoặc `disabled` khi model hỗ trợ và cần đo riêng ảnh hưởng của reasoning. Các biến này áp dụng cho OpenRouter dù là provider chính hay fallback.

Với Gemini hỗ trợ thinking level, đặt `GEMINI_THINKING_LEVEL=minimal` để hạn chế phần suy luận chiếm hết ngân sách token của brief; `default` không gửi cấu hình thinking. Cấu hình lựa chọn Gemini chính và Nemotron Ultra dự phòng dùng `LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-3-flash-preview`, `GEMINI_THINKING_LEVEL=minimal`, `LLM_FALLBACK_PROVIDER=openrouter`, `LLM_FALLBACK_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free`, `LLM_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free`, `OPENROUTER_OUTPUT_MODE=tool` và `OPENROUTER_REASONING=disabled`. Cần key của cả hai provider. Free endpoint có quota và độ trễ biến động; đánh giá trên bộ mẫu trước khi dùng cho tải thực tế. Gemini qua OpenRouter là một tuyến truy cập khác, vẫn phụ thuộc hạ tầng Google phía sau.

Để so sánh trên cùng bộ mẫu giả lập, dùng `python scripts/evaluate_briefs.py --live --candidate gemini=TEN_MODEL_GEMINI --candidate openrouter=nvidia/nemotron-3-ultra-550b-a55b:free --max-requests 20 --request-gap-seconds 6.1 --output-dir logs/evaluation/llm-comparison --scores-file logs/evaluation/llm-comparison/scores.csv`. Chọn thư mục kết quả mới mỗi lần; cần key của cả hai provider. `--sample-id s01 --sample-id s05` giới hạn ca kiểm tra. Script dùng cùng bước ẩn thông tin riêng tư và kiểm tra đầu ra như runtime, lưu từng kết quả và thông số chạy; JSON hợp lệ không thay thế đánh giá chất lượng nội dung. Free endpoint có quota riêng của OpenRouter; không dùng dữ liệu người dùng thật trong bộ so sánh.

Demo/Vercel lần đầu nhận cấu hình AI từ `.env`. Để cập nhật `.env.demo` sau khi sửa `.env`, chạy `python scripts/demo.py --sync-ai-env`, rồi khởi động lại bằng launcher đã dùng. API key chỉ giữ trong `.env` riêng tư hoặc biến môi trường shell; launcher đọc và truyền trực tiếp cho Docker Compose khi chạy, không chép vào `.env.demo`. Khi tự gọi Docker Compose, cần export các API key vào shell. `.env.demo` vẫn chứa mật khẩu DB/admin và token service, nên không commit hoặc chia sẻ file này. Lệnh sync giữ mật khẩu DB, token service, admin và domain; không khởi động container hoặc deploy. Biến shell ưu tiên hơn file. `ML_MODE=transformer` là tên chế độ nạp bundle Transformers, gồm MiniLM, và cần overlay `ml.yml` trên các topology dùng MiniLM (kể cả SQLite). Không sửa file trong bundle đã seal để đổi tên model.

Đặt đủ hai bundle tại đường dẫn host có `manifest.json`. Mật khẩu/token có thể sinh bằng `python3 -c "import secrets; print(secrets.token_hex(32))"`; sinh riêng từng giá trị. Tạo DNS trỏ domain về server, mở cổng web 80/443, giữ file môi trường chỉ người quản trị đọc được.

Với cấu hình MiniLM trên, ghép thêm `ml.yml` để build image có Transformers:

```bash
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml -f deploy/compose/ml.yml config --quiet
docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml -f deploy/compose/ml.yml up --build -d
```

Baseline-only dùng `ML_MODE=baseline`, trỏ `MODEL_BUNDLE_DIR` tới baseline, tắt fallback và bỏ `-f deploy/compose/ml.yml`. Stack `init` tự chạy migration/seed policy. Tạo admin bằng `docker compose --env-file /etc/safespace/production.env -f deploy/compose/production.yml exec api python -m backend.create_admin`, rồi kiểm tra HTTPS, tài khoản, ML/brief và backup/restore trước khi bật `REGISTRATION_ENABLED=true` và recreate service API. Không cần SMTP cho đăng ký/đăng nhập hiện tại.

Cần host, domain/DNS, HTTPS, secret, DB passwords trước khi mở đăng ký. Xem hướng dẫn vận hành/backup trong [OPERATIONS](../docs/OPERATIONS.md) và điều kiện phát hành trong [PLAN](../docs/PLAN.md). File production dùng volume PostgreSQL riêng; không ghép với cấu hình local hoặc test.

Các đường dẫn build/bind mount mặc định đã tính từ `deploy/compose/` về repo. Nếu đặt `MODEL_BUNDLE_DIR`, dùng **đường dẫn tuyệt đối trên host**, vì đường dẫn tương đối được Compose tính từ thư mục chứa file Compose đầu tiên. Không cần `--project-directory`.

## Giới hạn và log hiệu năng

Production giữ `AUTH_IP_PER_MINUTE=15`; thao tác ghi dùng lớp IP `WRITE_IP_PER_MINUTE=600` và lớp tài khoản `WRITE_ACCOUNT_PER_MINUTE=40` trên mỗi route template. Account được xác thực từ session trong DB; đổi cookie/session không tạo quota mới cho cùng account. Quota đăng bài/comment 10/phút, 20/10 phút, global 300/phút và giới hạn pending vẫn áp dụng riêng. API chỉ dùng client IP từ proxy riêng; Nginx ghi đè forwarded headers bằng địa chỉ Cloudflare cung cấp. Qua Vercel, địa chỉ này có thể là proxy egress, không tương đương một người dùng. Không tự tin `X-Forwarded-For` do client gửi để phân biệt account.

Capacity busy retry sau `ML_CAPACITY_RETRY_SECONDS=0.5`; dispatcher tick theo `DISPATCHER_INTERVAL_SECONDS=0.25`. Retry có timestamp đến hạn được nhận trước grace 30 giây dành cho pending mới chưa có retry marker. Hết ngân sách ML thì chờ thời hạn thực của counter; Redis lỗi thì defer 5 giây, không chạy ML không giới hạn. Lease/CAS và ngân sách retry khi primary/fallback lỗi vẫn giữ nguyên.

`ML_CALLS_PER_MINUTE` mặc định 120. Máy demo đã đo MiniLM 100–1.000 ký tự trước khi thử 240/phút, giữ concurrency 2. Không áp dụng số đo của máy này thành trần bảo đảm cho host khác; xem [báo cáo](../docs/reports/load-vercel-100-2026-11-27.md).

`PERFORMANCE_LOGGING_ENABLED=true` bật các dòng JSON có `event=performance`, request ID do backend sinh và comment ID khi phân tích. Response trả `X-Request-ID` để tra log. Stage gồm request, auth, db_connect, submission_admission, submission_user_lock, submission_commit, ml_lease, ml_budget, ml_http, ml_inference, analysis_retry, routing và dispatcher_batch. `db_query` chỉ ghi SQL chậm từ `SLOW_QUERY_MS=100` hoặc lỗi, không ghi SQL/bind parameters. Không log token/cookie/password/text/IP trong các dòng performance. Access log của web/server có chính sách riêng.

`db_connect` đo checkout + pre-ping + transaction start của dependency HTTP, không phải pool wait thuần hoặc toàn bộ connection acquisition trong worker. `ml_http` gồm tạo HTTP client và gọi service; `ml_inference` do model trả về. `routing_ms` từ thời điểm lưu comment tới commit routing, gồm chờ recovery. Dòng `analysis_retry` phân biệt lease busy, budget exhausted và guard unavailable. `submission_admission` phân biệt pending/account/global quota. Các span có thể lồng nhau; không cộng chúng thành latency tổng.

Tra log đúng `request_id` hoặc `comment_id`, đối chiếu `retry_due_at`, queue age, budget/lease và stage chậm trước khi thay đổi tài nguyên. Log container xoay 10 MiB × 3 file; lưu evidence riêng trong lượt tải nếu cần phân tích toàn kỳ.

## An toàn context gửi LLM

Prompt `moderator-brief-v3-safety` dùng lớp `backend/llm_safety.py` tại adapter cho cả Gemini, Anthropic và bản preview demo. Context được dựng lại theo allowlist; trường hồ sơ, session, metadata lạ và ID quyết định không cần thiết bị loại. Comment, report, appeal, lý do quyết định và policy được kiểm tra; email, chuỗi số liên hệ/định danh nhận diện được, IPv4/IPv6, URL, token/credential theo mẫu và secret đã cấu hình được thay bằng placeholder. Chuỗi số từ 7 chữ số được che theo hướng thận trọng; có thể che cả ngày tháng hoặc số không nhạy cảm. Không có công tắc bỏ qua lớp an toàn cho provider thật.

Comment/ML/snapshot gốc trong DB không bị sửa bởi bước gửi LLM. Mapping placeholder chỉ tồn tại trong memory của lần gọi, không gửi provider hoặc lưu thêm. Quote từ model phải khớp nguyên đoạn trong comment đã che và không cắt giữa placeholder; server mới ánh xạ về đúng đoạn comment gốc. Prose do AI tạo không được khôi phục PII. Brief trả cho moderator có thể chứa quote gốc, phù hợp quyền xem comment hiện có; đây không phải cơ chế ẩn PII trong toàn bộ database/UI. Retention hiện hành vẫn xử lý bản gốc/snapshot/brief theo chính sách riêng.

Các mẫu injection trực tiếp/giả role/chỉ dẫn lấy secret được chặn trước quota và HTTP. JSON được giữ ở data role riêng; system instruction không chứa nội dung người dùng. Đầu ra được kiểm schema/quote/clause/action, kiểm tra tiết lộ dữ liệu nhận diện được, placeholder giả, chỉ dẫn tấn công và một số khẳng định danh tính/lịch sử/ý định ngoài phạm vi bằng rule. Không gọi tool, fetch URL hoặc tự thực thi gợi ý của LLM.

`LLM_INPUT_BLOCKED` và `LLM_OUTPUT_REJECTED` là lỗi terminal của job attempt, không tự retry. UI giải thích moderator vẫn được xử lý thủ công. Retry do moderator yêu cầu vẫn phải qua cùng gate. Lỗi mạng/503/JSON không hoàn tất tiếp tục dùng retry hữu hạn hiện có; không tăng timeout hoặc token budget để che lỗi trong đợt thay đổi này.

Job có prompt cũ được giữ nguyên lịch sử và không tự đổi prompt. Nếu nhận `PROMPT_VERSION_UNSUPPORTED`, moderator yêu cầu tạo lại brief để tạo context mới với prompt hiện hành. Snapshot đã có PII nhưng dùng prompt hiện hành vẫn được lọc tại thời điểm thực thi. Deploy cùng source cho API/dispatcher/worker để context builder và worker dùng chung prompt version; cập nhật frontend để có thông báo hai mã safety mới. Không cần migration DB.

Performance event `llm_safety` chỉ ghi outcome, số lượng redaction theo loại hoặc mã lỗi/job ID, không ghi match/prompt/response/mapping. Các artifact test được giữ trong `logs/evaluation/requirements-review-20261128/` và Git ignore. Kế hoạch/kết quả ở [review plan](../docs/REVIEW_PLAN_2026-11-27.md).

Giới hạn: bộ rule không nhận diện mọi tên người/địa chỉ tự do, mọi cách viết né/encoding, hay mọi kết luận sai ngữ nghĩa. Chặn nhầm chỉ làm mất brief, không ẩn/ban nội dung. Schema hợp lệ và quote đúng không chứng minh nhận định đúng; moderator phải đối chiếu nguồn. Tham khảo nguyên tắc phòng vệ nhiều lớp của [OWASP Prompt Injection Prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html); không diễn giải bộ test hữu hạn thành bảo đảm chống jailbreak tuyệt đối.

## Thay đổi từ cấu trúc cũ

Toàn bộ Compose đã được chuyển khỏi thư mục gốc. Cấu hình production PostgreSQL được thống nhất thành `production.yml`; bản production SQLite và override mở cổng debug không còn được duy trì. Các project name và tên volumes của cấu hình được giữ nguyên, nên đổi đường dẫn file không tạo lại DB hoặc chuyển dữ liệu. Dịch vụ đang chạy chỉ nhận code/cấu hình mới khi chủ động rebuild/recreate.

Image backend được định nghĩa tại `deploy/docker/backend.Dockerfile`, dùng repo làm build context. `frontend/Dockerfile` nằm cùng frontend để giữ build context riêng. SQL quyền DB nằm ở `deploy/postgres/`, cấu hình HTTPS ở `deploy/Caddyfile`. Dependencies runtime được pin trong `requirements/production.lock`; image không cài pytest/Ruff và không copy bộ test, dữ liệu local, tài liệu hoặc mã huấn luyện.
