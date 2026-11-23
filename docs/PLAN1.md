# Kế hoạch rà soát và cải tiến database Safe-Space

Checklist này được sắp theo thứ tự thực hiện. Không nâng cấp hay thay đổi DB thật trước khi hoàn thành các bước kiểm tra và sao lưu tương ứng.

## Trạng thái ban đầu

- [x] **Task 1 — Xác định DB đang được ứng dụng sử dụng** — Kiểm tra trực tiếp container Docker ngày `2026-11-22`; kết quả dưới đây là snapshot tại thời điểm kiểm tra.
  - Có ba project Compose đang chạy: `safespace-personal`, `safespace-demo` và `safespace-sqlite`. Metadata container xác nhận file Compose và env-file đã dùng: personal dùng `.env.demo-personal` với `production.yml`, `ml.yml`, `demo.yml`, `vercel.yml`; demo dùng `.env.demo` với ba file đầu; SQLite dùng `.env` và `sqlite.yml`.
  - **Personal:** API, PostgreSQL, Redis, ML, worker, dispatcher, web và tunnel đang chạy; API/PostgreSQL/Redis/ML báo healthy. API và dispatcher đang dùng PostgreSQL `safespace` qua role `ss_api`; worker dùng cùng DB qua `ss_worker`. Schema revision `007`; PostgreSQL lưu trong volume `safespace-personal_production_postgres`, Redis trong `safespace-personal_production_redis`.
  - **Demo:** API, PostgreSQL, Redis, ML, worker, dispatcher, web và tunnel đang chạy; API/PostgreSQL/Redis/ML báo healthy. API và dispatcher dùng PostgreSQL `safespace` qua role `ss_api`; worker dùng cùng DB qua `ss_worker`. Schema revision `007`; PostgreSQL lưu trong volume `safespace-demo_production_postgres`, Redis trong `safespace-demo_production_redis`.
  - **SQLite local:** API, worker, dispatcher, account-mailer, web, ML và Redis đang chạy; API/ML/Redis báo healthy. API, worker và dispatcher dùng `sqlite:////app/data/safespace.db`, được bind mount từ `E:\Safe-Space\Safe-Space\data`; revision `004`, integrity `ok`, không có lỗi khóa ngoại. Redis dùng volume riêng `safespace-sqlite_redis_data`.
  - Các URL trên được đọc từ môi trường bên trong container nhưng chỉ ghi backend/host/database/role; không ghi credential. PostgreSQL revision được truy vấn read-only qua API container; SQLite chỉ chạy integrity/FK/revision checks, không sửa DB.
  - ML không dùng DB nghiệp vụ. Redis là broker/hạ tầng job cho Celery, không phải DB nghiệp vụ chính.
  - Lần kiểm tra này, `https://thraeds.vercel.app/api/health` không kết nối được từ môi trường kiểm tra; vì vậy chưa xác nhận đường đi Vercel → tunnel → API trong snapshot này. Điều đó không làm thay đổi kết quả DB của các container đang chạy.
  - Không đưa mật khẩu, token hoặc URL tunnel vào báo cáo/chia sẻ.

### Bằng chứng kiểm tra tiến trình Task 1

| Thành phần | DB / vị trí | Bằng chứng và trạng thái |
| --- | --- | --- |
| Personal API/dispatcher | PostgreSQL `safespace`, role `ss_api` | Container healthy/running; URL runtime đã lọc credential; revision DB `007` |
| Personal worker | PostgreSQL `safespace`, role `ss_worker` | Container running; `DATABASE_URL` và `WORKER_DATABASE_URL` cùng trỏ tới DB này; chưa xác nhận xử lý job end-to-end |
| Personal PostgreSQL/Redis | Volume `safespace-personal_production_postgres` / `safespace-personal_production_redis` | PostgreSQL và Redis healthy |
| Demo API/dispatcher | PostgreSQL `safespace`, role `ss_api` | Container healthy/running; URL runtime đã lọc credential; revision DB `007` |
| Demo worker | PostgreSQL `safespace`, role `ss_worker` | Container running; `DATABASE_URL` và `WORKER_DATABASE_URL` cùng trỏ tới DB này; chưa xác nhận xử lý job end-to-end |
| Demo PostgreSQL/Redis | Volume `safespace-demo_production_postgres` / `safespace-demo_production_redis` | PostgreSQL và Redis healthy |
| SQLite API/worker/dispatcher/account-mailer | File `data/safespace.db`, bind vào `/app/data/safespace.db` | Container running; API healthy; revision `004`, integrity `ok`, 0 lỗi FK |
| SQLite Redis/ML | Redis volume `safespace-sqlite_redis_data`; ML không dùng DB nghiệp vụ | Redis và ML healthy |
| Vercel frontend/proxy | Không kết nối DB trực tiếp | Kiểm tra HTTP health lần này không kết nối được; cần xác minh lại từ mạng có thể truy cập Vercel |

## Bản đồ nơi lưu dữ liệu (Task 2)

- [x] **Task 2 — Lập bản đồ nơi lưu dữ liệu** — Đã đối chiếu cấu hình, Compose, test runners, hướng dẫn deploy và trạng thái Docker.

| Môi trường / trạng thái | DB nghiệp vụ và nơi lưu | Redis / dữ liệu phụ | Service truy cập và ghi chú |
| --- | --- | --- | --- |
| Native local (cấu hình mặc định; không phải container riêng trong snapshot) | SQLite `data/safespace.db`; mặc định `sqlite:///./data/safespace.db` trong `backend/config.py` | Native mặc định dùng `JOB_MODE=local`, không cần Redis; log ở `logs/`, model ở `artifacts/` | API truy cập qua SQLAlchemy; launcher native chạy các tiến trình local. `.env` có thể ghi đè mặc định, cần kiểm tra trước khi chạy. |
| SQLite Docker local (đang chạy: `safespace-sqlite`) | `/app/data/safespace.db` trong container, bind mount từ `E:\Safe-Space\Safe-Space\data\safespace.db` trên host; revision `004` ở lần kiểm tra Task 1 | Redis 7 trong volume `safespace-sqlite_redis_data`, mount `/data`; Celery broker | API, worker, dispatcher và account-mailer dùng cùng file. ML không dùng DB nghiệp vụ. Đây là DB local, không phải DB test. Thư mục host hiện có file `.db`, `-wal` và `-shm`; không backup bằng cách chỉ copy `.db` đang mở. |
| PostgreSQL local (`postgres.yml`; hiện không chạy) | DB `safespace` trong named volume `postgres_data` (Compose thêm prefix project); API/dispatcher role `ss_api`, worker `ss_worker`, init role `ss_owner` | Redis 7 trong `redis_data`; Celery broker | API, worker, dispatcher và init/migration truy cập PostgreSQL. Cần các biến DB trong `.env`; lần `ps` trước lỗi interpolation do thiếu biến bắt buộc. Không có bằng chứng tự động chuyển dữ liệu SQLite sang đây. |
| Demo HTTPS / instance cá nhân (đang chạy: `safespace-demo`, `safespace-personal`) | Mỗi project có PostgreSQL `safespace` riêng. Volume `safespace-demo_production_postgres` và `safespace-personal_production_postgres`; revision `007` ở lần kiểm tra Task 1 | Redis riêng trong `safespace-demo_production_redis` và `safespace-personal_production_redis`; Celery broker | API/dispatcher dùng `ss_api`; worker `ss_worker`; init/migration `ss_owner`. Web/tunnel/Vercel gọi API, không kết nối DB trực tiếp. Đây là các instance demo trên Docker host, không phải bằng chứng về server production độc lập. Env files: `.env.demo` và `.env.demo-personal`; không ghi giá trị secrets. |
| Production độc lập (`production.yml`; hiện không chạy) | PostgreSQL `safespace` trong volume `production_postgres` (sau prefix project: `<project>_production_postgres`) | Redis trong `production_redis`; Caddy dùng `caddy_data` và `caddy_config` | API/dispatcher, worker, init dùng các role riêng như trên; web/Caddy proxy request. Cần env production riêng; không dùng `.env.demo*`. Không có project `safespace-production` chạy ở snapshot này. |
| Pytest mặc định/unit | Mỗi lần tạo SQLite `test.db` trong thư mục Windows temp có prefix `safespace-test-` (`tests/conftest.py`) | ML/LLM mock; không dùng Redis ứng dụng | Fixture reset schema/seed dữ liệu test; DB dùng tạm, tách khỏi `data/safespace.db`. |
| Docker integration (`test.yml`; hiện không chạy) | SQLite `/app/data/safespace-test.db` trong named volume `test_data` của project `safespace-test` | Redis 7 trong volume `test_redis_data`; ML/LLM mock riêng | `api`, `worker`, `dispatcher`, `init` mount DB test. `scripts/test-integration.ps1` dọn project và volumes trước/sau khi chạy. |
| PostgreSQL race tests (`test.yml` + `pg-races.yml`; hiện không chạy) | PostgreSQL `safespace_pg_races` trong volume `pg_race_data` của project `safespace-pg-races` | Redis test dùng volume `test_redis_data` riêng của project race | API/worker/dispatcher/init dùng DB test này. `scripts/test-pg-races.ps1` dọn project/volumes trước/sau run; không dùng DB ứng dụng. |
| PostgreSQL role tests (chỉ khi chạy runner) | PostgreSQL container kiểm thử tạm, không dùng volume/DB ứng dụng | Không dùng Redis ứng dụng | `scripts/test_pg_roles.py` tự xóa container; deploy README mô tả cổng kiểm thử `15440`. |
| Frontend Vercel | Không có DB riêng | Không có Redis riêng | Gọi backend qua `/api`; lần kiểm tra hiện tại không kết nối được nên tuyến mạng chưa được xác minh lại. |

**Kết luận Task 2:** dữ liệu đang hoạt động nằm trong hai PostgreSQL demo/personal với volume tách biệt, và một file SQLite local bind mount từ `data/`. Test dùng SQLite temp, volume SQLite cô lập hoặc PostgreSQL/container tạm; runner integration/race tự dọn volumes. Redis từng stack là broker/hạ tầng job (và hỗ trợ rate-limit trong production config), không phải DB nghiệp vụ. PostgreSQL local và production standalone chỉ có cấu hình trong repo, không có container chạy tại snapshot này.

## Ma trận yêu cầu, dữ liệu và kiểm thử (Task 3)

- [x] **Task 3 — Lập ma trận yêu cầu, dữ liệu và kiểm thử** — Đã đối chiếu đề bài, mô hình dữ liệu, API/service, quyền PostgreSQL và test hiện có; bằng chứng chưa có được ghi rõ dưới đây.

**Cách đánh ID:** DOCX đề bài, mục 3, mô tả luồng bình luận, phân loại/risk, review, brief, quyết định, appeal và lỗi; tài liệu đó không liệt kê các mã `FR-01`…`FR-09`. Ma trận dưới dùng cách phân rã đã được repo đặt tên trong `docs/PLAN.md` và `evaluation/acceptance.csv` để giữ nhất quán, không coi các mã này là trích dẫn nguyên văn từ DOCX.

| Requirement | Dữ liệu và thao tác đọc/ghi | Ai được truy cập | Kiểm thử/evidence và phần chưa được chứng minh | Lưu giữ |
| --- | --- | --- | --- | --- |
| **FR-01 Tiếp nhận comment** (catalog: `IMPLEMENTED_TESTED`) | `comments`: `author_id`, `parent_id`, `text`, `status`, `content_version`, `idempotency_key`, `created`; `audit` ghi `COMMENT_SUBMITTED`. API tạo comment ở `PENDING_ANALYSIS`, sau đó gọi phân tích; feed đọc comment đã publish. | Người đăng tạo/xem nội dung của mình; API kiểm tra session/ownership. Moderator/admin xem nội dung trong queue. PostgreSQL API role có quyền insert comment và chỉ update các cột trạng thái/retry. | PLAN yêu cầu submit hợp lệ/sai, double-click/lost response, lỗi DB trước/sau commit, sống sót sau restart và trace UI/DB. Có test idempotency, input validation, fault trước/sau commit; **chưa có bằng chứng E2E UI + restart trên release cuối**. | Không thấy chính sách retention tổng thể. Xóa nội dung là soft delete qua `comments.status=DELETED`; không chứng minh xóa vật lý nội dung/audit liên quan. |
| **FR-02 Scores sáu nhãn đúng schema/model** (catalog: `PARTIAL`) | `predictions`: `scores`, `model_version`, `threshold_version`, `thresholds`, `policy_version`, `content_version`, `duration_ms`, `error`, `mode`; một prediction cho một comment. Dữ liệu chất lượng train/test và metrics ở `artifacts/`, `evaluation/`, không phải DB ứng dụng. | API ghi/đọc prediction; moderator xem scores qua case. PostgreSQL worker role không được đọc bảng `predictions`; ML service nhận request suy luận, không truy cập DB nghiệp vụ. | PLAN yêu cầu đủ sáu nhãn, score hữu hạn, version/release đúng và fail-closed khi response thiếu/sai. Có contract/schema/parity/fallback tests, gồm `test_bad_ml_contract_never_publishes`; **catalog vẫn PARTIAL** vì cần runtime smoke với bundle bàn giao. Chất lượng dự đoán do ML owner cung cấp, không được coi test contract là chất lượng model. | Không có retention riêng cho prediction; gắn với comment và lưu lâu dài theo cấu hình hiện tại. |
| **FR-03 Routing publish/hold/risk** (catalog: `IMPLEMENTED_TESTED`) | Đọc `predictions` và `policies`; ghi `comments.status`, `review_cases` (`kind`, `reason`, `priority`, `policy_version`, `version`, `context_version`, `assigned_to`) và audit. Luồng lỗi có thể để `UNANALYZED`/manual review, không mặc định publish. | API thực hiện routing; moderator/admin xử lý case; admin quản lý policy. PostgreSQL worker chỉ đọc case/job và không được quyết định hay sửa comment. | PLAN yêu cầu ngưỡng dưới/trên, nhãn ưu tiên cao, policy thiếu/không phủ nhãn và timeout; có workflow/fault tests cho routing, policy thiếu và ML lỗi. Catalog là implemented/tested; **còn xác nhận thresholds gắn đúng release/protocol và đo workload thực**, không suy ra từ trạng thái catalog. | Policy được version bằng bản ghi mới; không thấy quy tắc xóa policy cũ. Trạng thái/case/prediction không có lịch tự purge. |
| **FR-04 Dashboard/queue** (catalog: `IMPLEMENTED_TESTED`) | Đọc `review_cases`, `comments`, `predictions`, `brief_jobs`, `reports`, `decisions`; filter/sort/page trên truy vấn API. Dashboard không có bảng lưu riêng. | Endpoint case/decision/brief yêu cầu moderator hoặc admin; dữ liệu người dùng công khai bị lọc theo trạng thái. Admin có thêm audit/ops. | PLAN yêu cầu sort/priority, filter/search, pagination, case cũ, nhiều moderator, loading/error, desktop/mobile và API thật. Có `tests/test_queue.py`, RBAC và Playwright product mock. **Còn E2E desktop/mobile với backend thật, backlog/provider lỗi và kiểm quyền trên release cuối.** | Dữ liệu queue là bản ghi nghiệp vụ; không có retention riêng. |
| **FR-05 LLM moderator brief** (catalog: `PARTIAL`) | API tạo `brief_jobs` với `snapshot`, `provider`, `model`, `status`, `attempts`, `lease`; worker ghi `result`, `error`, `duration_ms`; `outbox` giữ `job_id`/`last_sent`. Redis mang job message, DB mới là nguồn trạng thái bền vững. Snapshot ghim comment/policy/context. | Moderator mở/xem brief; API/dispatcher tạo và dispatch job; PostgreSQL worker được đọc `review_cases`/`brief_jobs`, chỉ update cột job được cấp. Worker gửi nội dung cần thiết sang provider LLM theo cấu hình. | PLAN yêu cầu case comment/policy thật, quote/identity, ML failure, report/appeal, prompt injection và trạng thái READY/FAILED/STALE. Có schema/quote/clause, job integration và fault/retry tests; **chưa có bằng chứng coverage cho toàn bộ case list hoặc chấm người độc lập đạt ≥90%, semantic quality, availability/cost**. | Snapshot, kết quả và lỗi job đang được lưu; chưa thấy retention/purge. Cần xác định retention của comment/policy snapshot và dữ liệu gửi cho provider. |
| **FR-06 Moderator decision** (catalog: `IMPLEMENTED_TESTED`) | Ghi `decisions` (`case_id`, `actor_id`, `action`, `reason`, `versions`, `created`); cập nhật `comments.status`, `review_cases.status/version/context`, có thể cập nhật `appeals.outcome`; ghi `audit` và `notifications` trong cùng transaction. | Moderator/admin quyết định; author không có quyền gọi endpoint quyết định. PostgreSQL worker không được insert decision, update comment hay audit. | PLAN yêu cầu APPROVE/HIDE/REQUEST_MORE_REVIEW, lý do rỗng, author bị từ chối, hai moderator cạnh tranh và brief tới muộn. Có workflow/transaction/race/role tests; **còn E2E UI trên release cuối và xác nhận trọn bộ ca theo release**. | Quyết định/audit được giữ như lịch sử; không tìm thấy retention hay xóa vật lý tự động. |
| **FR-07 Appeal và xem trạng thái** (catalog: `IMPLEMENTED_TESTED`) | Ghi `appeals` (`case_id`, `decision_id`, `author_id`, `reason`, `outcome`, `created`); moderator tạo decision xử lý appeal, cập nhật outcome/comment status, ghi audit/notification. | Tác giả của nội dung gửi appeal và đọc trạng thái của mình; moderator/admin re-review. Ownership và trạng thái case được kiểm tra ở API. | PLAN yêu cầu appeal HIDE, lặp/sai owner và cả `UPHELD`/`OVERTURNED`. Có workflow/race ownership tests; **acceptance catalog còn yêu cầu E2E hai tài khoản xác nhận cả hai outcome, notification cuối và visibility**. | Lưu lịch sử appeal và decision; chưa có retention/purge policy. |
| **FR-08 Trace, prediction/decision/feedback phục vụ đánh giá** (catalog: `PARTIAL`) | Trace nằm rải trong `predictions`, `review_cases` (version/context/policy), `brief_jobs` (snapshot/provider/model/result), `decisions` (actor/reason/versions), `appeals`, `audit`, `notifications`. Không có model/table `feedback` hay bảng chấm chất lượng brief riêng được tìm thấy. | Audit endpoint chỉ admin; moderator xem decision/brief history; author chỉ trạng thái/notification liên quan. API DB role có quyền đọc rộng theo grant, nên bảo vệ ở app/API và worker grants là quan trọng. | PLAN yêu cầu dựng chuỗi submit→routing→decision→appeal với actor/reason/version và chặn người thường đọc audit/brief nội bộ. Có audit/version/race/role assertions. **Partial đúng với catalog:** chưa có feedback/rating có cấu trúc, study hoặc evidence bundle release cuối. | Audit/decision/history không có lịch xóa được tìm thấy; dữ liệu được giữ trong DB cho tới xóa/restore DB theo vận hành. Chính sách lưu/xóa cần được thống nhất. |
| **FR-09 Failure/fallback không tự kết luận an toàn** (catalog: `IMPLEMENTED_TESTED`) | `comments.analysis_attempts`, `analysis_next_attempt`, status; `predictions.error`; `review_cases`; `brief_jobs.status/attempts/lease/error`; `outbox`; Redis queue tạm. DB giữ trạng thái chuẩn, dispatcher phục hồi job hết lease. | API ghi retry/routing, dispatcher khôi phục job, worker chỉ cập nhật job/brief theo grants; moderator có thể review thủ công. | PLAN yêu cầu ML lỗi/timeout, policy thiếu, Redis down/restart, worker chết sau claim, LLM 429/503/JSON/timeout và DB lỗi; kết quả cần giữ cả ca fail, không mất dữ liệu đã commit và retry hữu hạn. Có fault-injection/fallback/resilience tests. **Cần rerun phần ảnh hưởng trên release cuối và lưu cả lỗi/fail trong evidence**, không coi trạng thái catalog là nghiệm thu release. | Retry/lease có giới hạn nhưng không đồng nghĩa với retention. Job/error/audit cũ chưa có purge policy. |

**Ma trận quyền và vòng đời áp dụng chung:** PostgreSQL tách `ss_owner` (migration/DDL), `ss_api` (API với grants theo bảng/cột) và `ss_worker` (đọc case/job, cập nhật job). Unit/SQLite không có database roles; quyền dựa trên API RBAC/ownership và quyền file/container. Nội dung người dùng xóa hiện được đánh dấu `DELETED`, không phải bằng chứng xóa vật lý. Session có thời hạn và auth từ chối session hết hạn; chưa thấy lịch dọn session hết hạn hay retention thống nhất cho comment, prediction, brief, audit, decision, appeal và notification. Vì vậy cột “Lưu giữ” ở các hàng là trạng thái hiện trạng, không phải chính sách đã được phê duyệt.

**Kết luận Task 3:** đã ánh xạ đủ 9 requirement trong breakdown của repo tới vùng lưu và test liên quan. Các bằng chứng còn thiếu được đánh dấu rõ: chất lượng model do bàn giao ML; đánh giá người chấm brief; E2E backend thật cho dashboard/decision/appeal; feedback/rating lưu có cấu trúc; retention/xóa dữ liệu; và chạy nghiệm thu trên release/topology cuối. Không chạy test trong bước lập ma trận.

## Bằng chứng sao lưu (Task 4)

- [x] **Task 4 — Sao lưu DB trước khi kiểm tra/nâng cấp** — Đã sao lưu ba DB đang hoạt động ngày `2026-11-22`; không sửa DB nguồn và không ghi đè backup cũ.

| Nguồn | Công cụ/kiểm tra | Đích | Kết quả |
| --- | --- | --- | --- |
| Personal PostgreSQL: project `safespace-personal`, DB `safespace`, volume `safespace-personal_production_postgres`, revision `007` | `pg_dump -Fc`; archive đọc được bằng `pg_restore --list`; SHA-256 bản trong container khớp file host | [safespace-personal-20261122-220805.dump](../backups/task4-20261122-220805/safespace-personal-20261122-220805.dump) (56,665 bytes) | SHA-256 `474ccda0364aa67461dcb999d64b7834fd6c2f47ddaa37e2db2d3ea8be6ad3b6` |
| Demo PostgreSQL: project `safespace-demo`, DB `safespace`, volume `safespace-demo_production_postgres`, revision `007` | `pg_dump -Fc`; archive đọc được bằng `pg_restore --list`; SHA-256 bản trong container khớp file host | [safespace-demo-20261122-220805.dump](../backups/task4-20261122-220805/safespace-demo-20261122-220805.dump) (56,664 bytes) | SHA-256 `b92761ff966e4c71bae1ecf3e24554af0139e014b78899385795acf34553f275` |
| SQLite local: `/app/data/safespace.db`, bind từ `data/safespace.db`, revision `004` | `scripts/sqlite_backup.py backup`; kiểm tra `integrity_check`, `foreign_key_check` trên nguồn và bản sao; SHA-256 bản container khớp file host | [safespace-sqlite-20261122-220805.db](../backups/task4-20261122-220805/safespace-sqlite-20261122-220805.db) (286,720 bytes) | Integrity `ok`, 0 lỗi FK; SHA-256 `157f92ab6034f8cf2fd62fd951605833fae367668b4044a651e3ebd085039997` |

Các file nằm trong `backups/task4-20261122-220805/`; thư mục này được `.gitignore` bỏ qua. Chúng là bản backup trên cùng host/repository, chưa được mã hóa hoặc chuyển ra ngoài host, nên không thay thế backup off-site. PostgreSQL dump là archive của từng database; khi restore cần áp lại định nghĩa/grants role từ `deploy/postgres/` theo quy trình trong `docs/OPERATIONS.md`. Kết quả restore được ghi ở Task 5.

## Bằng chứng khôi phục (Task 5)

- [x] **Task 5 — Restore backup sang môi trường thử nghiệm** — Đã restore cả ba backup vào đích mới ngày `2026-11-22`; các DB PostgreSQL thử nghiệm chạy trong container/network cô lập không publish port. Sau kiểm tra, container/network tạm được dọn; file SQLite restore được giữ làm bản thử nghiệm.

| Backup nguồn | Đích restore | Kiểm tra dữ liệu/quyền | Workflow và thời gian |
| --- | --- | --- | --- |
| SQLite `backups/task4-20261122-220805/safespace-sqlite-20261122-220805.db` | [safespace-sqlite-restored.db](../backups/task5-restore-20261122-221841/safespace-sqlite-restored.db) | `scripts/sqlite_backup.py restore` kiểm integrity/FK/schema trên source và target; revision `004`, integrity `ok`, 0 lỗi FK; SHA-256 `157f92ab6034f8cf2fd62fd951605833fae367668b4044a651e3ebd085039997` khớp nguồn | Thời gian restore đo bằng lần chạy lặp tới file mới: `1.832 s`. SQLite restore chưa chạy workflow HTTP riêng. |
| Personal PostgreSQL dump trong Task 4 | Database clone `task5_personal` trong PostgreSQL test tạm | `pg_restore --exit-on-error` thành công; revision `007`, 0 FK chưa validate. Grants kiểm tra đúng: API đọc/insert comment, update status nhưng không update text; worker đọc case/job nhưng không đọc comments hoặc insert decisions. | `scripts/smoke_workflow.py`: **PASS**, `14.528 s`; brief `READY`, decision đóng case, decision record/audit/notification đều xác nhận. `pg_restore`: `2.500 s`. |
| Demo PostgreSQL dump trong Task 4 | Database clone `task5_demo` trong cùng cluster test tạm, độc lập với `task5_personal` | `pg_restore --exit-on-error` thành công; revision `007`, 0 FK chưa validate. Cùng ma trận grants API/worker như personal. | Workflow clone ghi comment `HIDDEN`, brief `READY`, decision `HIDE`, audit `3` sự kiện và notification `2`; `pg_restore`: `2.148 s`. |

DB PostgreSQL thử nghiệm dùng role test và chỉ chứa bản restore cộng tài khoản/record smoke test; container dùng `tmpfs`, không truy cập DB active và đã được xóa sau kiểm tra. SQLite restore còn ở `backups/task5-restore-20261122-221841/` (được `.gitignore` bỏ qua). Các kết quả này chứng minh restore/smoke trên bản sao; không phải diễn tập backup off-site hoặc khôi phục production. Task 6 đã dùng các bản sao này và bản SQLite clone riêng để kiểm migration.

## Bằng chứng schema và migration (Task 6)

- [x] **Task 6 — Đối chiếu schema và migration** — Đã đối chiếu DB PostgreSQL active personal/demo ở revision `007` với chuỗi migration trong repo (`001`–`007`). SQLite active vẫn ở `004`; không chạy migration trên các DB active.
- Tạo hai file riêng trong `backups/task6-migration-20261122-223635/`: clone trước nâng cấp `safespace-sqlite-preupgrade-004.db` và clone thử nghiệm `safespace-sqlite-migrated-007.db`. Chạy `alembic upgrade head` bằng source hiện tại của repo trên clone; revision đạt `007`.
- Kiểm tra sau nâng cấp đạt: `integrity_check=ok`, `foreign_key_check` có 0 lỗi, số comment giữ nguyên (5); bảng `comment_saves`/`comment_reposts` và các cột `parent_id`, `analysis_attempts`, `analysis_next_attempt` đều hiện diện.
- Bản Docker image SQLite đang chạy chỉ chứa migrations đến `004`, nên không dùng image đó làm nguồn migration. Lệnh nâng cấp dùng container tạm mount source hiện tại của repo và chỉ tác động file clone.
- Regression assertions cho các thay đổi `005`–`007` đã chạy và PASS trên bản clone. Sau đó chạy bằng image test `safespace-test-api` (image app SQLite thông thường không có `pytest`): `tests/test_account_migration.py` và `tests/test_product_hardening.py::test_migration_upgrade_and_sqlite_restore` đều PASS, tổng cộng `4 passed` trong `81.98 s`. Có một cảnh báo deprecation từ Starlette/httpx; không làm test thất bại. Python của `.venv` trên host trỏ tới interpreter không còn tồn tại, nên môi trường test Docker đã được dùng thay thế.

## Nâng cấp DB active (Task 7)

- [x] **Task 7 — Lập kế hoạch và nâng cấp DB active** — Chủ vận hành yêu cầu thực hiện ngay ngày `2026-11-22`; bảo trì hoàn tất khoảng `23:20–23:24` giờ Bangkok (ICT). Chỉ nâng SQLite local; hai PostgreSQL vẫn ở `007`.
- **Trước nâng cấp:** SQLite active revision `004`, integrity `ok`, 0 lỗi FK; comment status chỉ gồm `PUBLISHED=2` và `UNDER_REVIEW=3`; brief jobs đều `READY=5`. Đã build image từ source repo và xác nhận Alembic head `007`.
- **Backup sát giờ:** [safespace-preupgrade-004.db](../backups/task7-maintenance-20261122-2320/safespace-preupgrade-004.db), revision `004`, counts `comments=5`, `review_cases=3`, `decisions=0`, `appeals=0`, `audit=13`; SHA-256 `157f92ab6034f8cf2fd62fd951605833fae367668b4044a651e3ebd085039997`. Hash bản lưu trong `backups/` khớp bản tạm trên bind mount.
- **Migration và đối soát:** `init` chạy từ image mới thành công; DB active đạt revision `007`, integrity `ok`, 0 lỗi FK. Counts của cả 5 bảng nghiệp vụ khớp backup; hai bảng social và các cột reply/retry của migrations `005`–`007` có đủ.
- **Sau nâng cấp:** API health `ok` (baseline, Gemini, Celery), ML HTTP `200`, Redis `PONG`, web HTTP `200`; worker Celery báo ready, dispatcher đang chạy. Log kiểm tra không có lỗi khởi động. Regression migration chạy lại: `4 passed` trong `81.33 s`, một cảnh báo deprecation Starlette/httpx.
- **Phát hiện/dọn dẹp trong bảo trì:** tồn tại container `account-mailer` orphan từ cấu hình cũ; service không còn trong `deploy/compose/sqlite.yml` và module `backend.account_mail` không còn trong source hiện tại. Đã dừng rồi xóa đúng container orphan (không dùng `-v`; bind-mounted `data/` và `artifacts/` được giữ). Compose hiện tại có đủ API, worker, dispatcher, web, ML và Redis đang chạy.
- Rollback không cần kích hoạt. Phương án restore vào file mới và diễn tập rollback trên bản sao đã ghi ở trên; không downgrade migration và không ghi đè backup.

## Rà soát quyền và vòng đời dữ liệu (Task 8)

- [x] **Task 8 — Rà soát quyền và vòng đời dữ liệu** — Hoàn tất ngày `2026-11-23`. Sau khi tạo backup mới và xác minh archive PostgreSQL/SQLite, đã nâng cả `safespace-personal`, `safespace-demo` và SQLite local từ `007` lên `008`; build/cập nhật API, worker, dispatcher, web và xác nhận cả ba API health `ok`. Kiểm tra quyền sau migration: trên hai PostgreSQL, `ss_api` không UPDATE `comments.text`, được UPDATE `deleted_at` và `status`. Không chạy retention/redaction trên dữ liệu thật. Backup trước migration ở `backups/task8-pre-migration-20261123-023423/` (cùng host, chưa mã hóa/off-site). Đã đổi `DEMO_LOCAL_PORT` trong `.env.demo-personal` sang `18081` vì personal và demo cùng tranh cổng `18080`.
- **Quyền PostgreSQL:** rà `deploy/postgres/roles.sql` và kiểm tra read-only trên cả `safespace-personal` lẫn `safespace-demo`. Kết quả mỗi DB: `ss_owner` có quyền tạo schema; `ss_api` đọc/insert comments và update status nhưng không update text; `ss_worker` đọc review_cases, không đọc comments, update result của brief_jobs nhưng không insert decisions. Kết quả thực tế khớp grants; Task 5 đã kiểm thêm grants trên DB restore. SQLite không có tách role ở mức DB; bảo vệ dựa vào quyền file/host và phân quyền ứng dụng.
- **Dữ liệu cần bảo vệ:** email/tên và password hash trong `users`; hash session/token cùng user-agent/expiry; nội dung comment/reply, report/appeal reason; prediction scores; moderation case/decision; brief snapshot/result có thể chứa trích dẫn comment; notification và audit actor/event/details. Password được hash PBKDF2; session/token lưu dạng hash, không phải raw bearer token.
- **Hành vi trước migration `008`:** session hết hạn sau 24 giờ và bị từ chối khi xác thực; session cũ chỉ được xóa khi lần đăng nhập sau của chính user chạy cleanup hoặc khi logout. `DELETE /api/comments/{id}` đặt status `DELETED`, đóng case và ghi audit nhưng giữ nội dung/bản ghi trong DB. Chưa có lịch dọn toàn cục.
- **Mã hóa/backup:** PostgreSQL dùng network nội bộ Compose; HTTPS phục vụ web/API không tự mã hóa volume. Mã hóa đĩa host chưa được xác nhận; backup Task 4/7/8/9 đang ở cùng host, chưa mã hóa/off-site. Chưa có retention tự động cho backup.
- **Chính sách được chấp thuận:** session TTL `24 giờ`; dọn session và token hết hạn mỗi ngày; comment bị ẩn ngay khi xóa và nội dung cùng free-text liên quan được redacted sau `30 ngày`; audit được giữ `365 ngày`, sau đó xóa; backup hằng ngày, mã hóa và lưu ngoài host trong `30 ngày`.
- **Code retention:** migration `008` thêm `comments.deleted_at`; comment DELETED cũ được tính cửa sổ 30 ngày từ thời điểm migration để không purge tức thời. `backend.retention` dọn session/token/email hết hạn, redacts nội dung/comment/case/report/appeal/decision/notification/audit/brief liên quan sau 30 ngày, rồi xóa audit rows quá 365 ngày. Giữ cấu trúc case/decision; brief hết hạn chuyển `REDACTED`. Lệnh chạy one-shot được ghi ở [OPERATIONS.md](OPERATIONS.md).
- **Kiểm thử:** retention regression trước đó `9 passed`; PostgreSQL clone đạt revision `008`, API update được `deleted_at` nhưng bị từ chối update `comments.text`. Task 9 sau đó xác nhận migration chain đạt `009`; regression benchmark/account/fallback/hardening: `37 passed`. Frontend build PASS từ lượt Task 8. Không chạy retention trên DB active.
- **Còn trước khi hoàn tất vận hành:** chưa cài lịch retention/backup hằng ngày; chưa chọn đích off-site/khóa mã hóa, xác nhận mã hóa host hoặc đo RPO/RTO. Các phần backup mã hóa/off-site, scheduler và restore drill thuộc Task 10. Retention chưa chạy trên dữ liệu thật.

## Lộ trình tối ưu database đề xuất để xem xét

Mục tiêu là cải thiện **độ an toàn dữ liệu, thời gian truy vấn và khả năng khôi phục** theo tải thực. Không thêm index hoặc đổi DB chỉ vì suy đoán: index tăng tốc đọc nhưng chiếm dung lượng và làm chậm insert/update. SQLite local hiện có ít dữ liệu kiểm thử; benchmark hiệu năng phải dùng dữ liệu tổng hợp/ẩn danh và staging PostgreSQL gần topology public.

| Giai đoạn | Kế hoạch | Điều kiện chuyển bước |
| --- | --- | --- |
| **A — Chốt chính sách (Task 8)** | Chủ vận hành duyệt thời hạn lưu comment đã xóa/audit/session/token/backup; quyết định xử lý xóa tài khoản; xác minh mã hóa host, chọn nơi backup ngoài host và người giữ khóa. Sau đó viết policy, lên lịch dọn session/token hết hạn và kiểm thử quyền/xóa/retention. | Có policy được duyệt, owner chịu trách nhiệm, test chứng minh dữ liệu hết hạn được xóa/ẩn đúng và không làm mất audit cần giữ. |
| **B — Lấy baseline (Task 9)** | Dùng bản sao PG staging, dữ liệu tổng hợp đại diện cho pilot. Đo queue moderation, feed/search, lịch sử case/decision/audit, notification và comment replies. Chạy `EXPLAIN (ANALYZE, BUFFERS)` trên PostgreSQL và lưu query plans, p50/p95/p99, throughput, lỗi, CPU/RAM/disk. Tách thời gian DB, API, ML; không tính thời gian LLM brief vào mục tiêu routing p95 ≤3 giây. | Benchmark đúng đường thành công/fallback; có truy vấn chậm và plan hiện tại làm baseline; không benchmark trên DB người dùng. |
| **C — Chỉ tối ưu điểm nghẽn đã đo** | So plan với index hiện có trước: migration `003` đã có index cho owner/history/queue; migration `006` có index `comments.parent_id`. Task 9 thử `pg_trgm`/GIN trên staging và thêm migration `009` cho `comments.text`; đã nâng PostgreSQL personal/demo và SQLite lên `009`. Chưa đổi queue/feed/cursor vì chưa có bằng chứng đủ mạnh. | Đã có query plan, benchmark trước/sau, regression; tiếp tục theo dõi chi phí ghi/dung lượng và xác nhận lại bằng runtime model/tải gần production. |
| **D — Bảo vệ và khôi phục (Task 10)** | RPO ≤24 giờ, RTO ≤60 phút đã được duyệt; backup PostgreSQL hằng ngày lúc 12:00, mã hóa ra nơi lưu độc lập host, giữ 30 bản ngày. Dùng PostgreSQL custom dump; khóa mã hóa tách khỏi backup. Tự kiểm integrity/hash/schema, cảnh báo nếu job thiếu/sai; định kỳ restore vào DB mới và chạy role + workflow smoke. | Có restore gần production, thời gian/RPO/RTO đo được, cảnh báo thử tới người phụ trách; backup mới nhất đọc/giải mã/restore được. |
| **E — Vận hành liên tục (Task 11)** | Theo dõi DB health, dung lượng DB/WAL/volume, kết nối, latency, lỗi/deadlock và slow query; PostgreSQL thêm replication/WAL/autovacuum metrics khi topology cần. Theo dõi backup age/failure, migration revision, queue depth/tuổi job/lease. Cấu hình cảnh báo và runbook, không chỉ dashboard. | Tạo thử từng tình huống cảnh báo ở staging, chứng minh người trực nhận được; release gate gồm migration clone, role tests, backup/restore, smoke và performance budget. |

**Mốc đã chốt:** comment đã xóa 30 ngày, audit 365 ngày, backup hằng ngày giữ 30 ngày. **RPO ≤24 giờ/RTO ≤60 phút đã được owner duyệt;** backup PostgreSQL dự kiến 12:00 hằng ngày giờ Hà Nội (`Asia/Bangkok`, GMT+7); ngưỡng runner ban đầu DB 50 GB/1.000 active connection. Retention code chưa chạy trên DB active; backup mã hóa/off-site và lịch tự động chưa cấu hình.

**Task 9 — kết quả ngày 2026-11-23:** sửa `scripts/benchmark.py` để tách primary/fallback/pending/manual-review/HTTP/transport errors, thêm warm-up và dùng client riêng theo thread. Dữ liệu staging chỉ tổng hợp: 5.000 comment, 1.000 case, 500 decision; PostgreSQL 16.16, Docker engine 8 CPU/5,6 GiB. 30 request sau 5 warm-up, concurrency 4: 30/30 route thành công, p95 `823 ms` trước GIN và `1.526 ms` sau GIN; cả hai dưới 3 giây. Runtime là `ML_MODE=demo`, nên số này **không phải nghiệm thu DistilBERT/production**.

- Query plan tìm kiếm trước index quét tuần tự 5.065 comment, loại 4.965 dòng; EXPLAIN một lượt `24,7 ms`. 20 lượt: p50/p95 `41,0/64,2 ms` trước GIN, `2,9/16,3 ms` sau GIN (xấp xỉ 14x/4x nhanh hơn); index chiếm `544 kB` trên bảng `2.368 kB`.
- Chi phí ghi thử 20 INSERT rollback: p50 `13,0 ms` trước và `16,6 ms` sau; p95 `16,0/33,0 ms`, dao động lớn. Đây là trade-off cần theo dõi khi có tải thật; route submit p95 sau index vẫn dưới mục tiêu nhưng runtime demo và mẫu nhỏ.
- Queue `30,8 ms`, feed `35,9 ms`, author history `0,72 ms`, deep OFFSET 1000 `52,3 ms`, audit object history `1,31 ms` trong staging; không thêm index các luồng này ở lượt này. Không có căn cứ để thay OFFSET bằng keyset từ phép đo hiện tại.
- Migration `009` tạo extension `pg_trgm` và GIN index trên PostgreSQL; SQLite migration no-op. Đã nâng personal/demo PostgreSQL và SQLite local lên revision `009`, xác nhận index/extension tồn tại và cả ba API health `ok`. Backup trước nâng nằm ở `backups/task9-pre-index-20261123-033802/`.
- Raw reports, query plans, dataset tổng hợp và phép đo trước/sau ở `logs/evaluation/task9-baseline-20261123/` (bị `.gitignore` loại khỏi Git). Chưa đo riêng thời gian brief/LLM trên provider thật; không gộp nó vào p95 routing.
- **Tối ưu đọc sau benchmark:** `/api/cases` trước đó dựng từng case bằng nhiều lượt truy vấn lặp; giờ batch-load comments, prediction, audit mới nhất, decisions, brief jobs, policies, appeals và reports. `/api/comments/mine` cũng gom full prediction cho toàn bộ comment của author thay vì gọi loader từng dòng. Benchmark PostgreSQL cô lập ngày 2026-11-23, cùng 10.000 comment tổng hợp/2.000 case, 30 request tuần tự, mỗi trang 100 case: p50 `4.207 giây` → `233 ms` (nhanh hơn 18,1x), p95 `6.785 giây` → `413 ms` (nhanh hơn 16,4x); cả 30 request thành công. Với concurrency 4 ở code mới: p50/p95 `815/1.184 ms`. Không tính 5 warm-up vào mẫu chính; raw report ở `logs/evaluation/task12-case-batch-20261123/` (ignored).

**Task 10 — phần đã triển khai ngày 2026-11-23:** thêm `scripts/backup_postgres.py` và `scripts/backup_sqlite.py`: PostgreSQL custom dump hoặc SQLite online backup, mã hóa age, giải mã/hash kiểm tra, kiểm tra archive/integrity, upload/đối chiếu nội dung qua rclone và retention theo prefix. Thêm `scripts/db_ops_check.py` kiểm tra API health, tuổi/hash artifact và backlog/lease tùy chọn; webhook cấu hình qua environment. Đã diễn tập DB-only trên staging tổng hợp: restore vào DB mới, `pg_restore --list` PASS, revision `009`, 5.100 comment/1.000 case/500 decision, extension/index còn đủ; dump/restore và xác minh mất `8,79 giây`. Bằng chứng ở `logs/evaluation/task9-baseline-20261123/restore-drill/` (ignored).

**Task 10 còn mở:** đã bổ sung runner `scripts/run_db_maintenance.py` và template systemd/timer/secret-env trong `deploy/ops/`; runner bắt buộc backup + remote verify trước retention (retention mặc định tắt), rồi mới kiểm tra health/ops. Scope vận hành đã chốt PostgreSQL production, RPO ≤24 giờ/RTO ≤60 phút và timer 12:00 hằng ngày giờ Hà Nội (`Asia/Bangkok`, GMT+7). Tuy nhiên chưa cấu hình scheduler trên host vận hành, rclone remote thật, khóa age/secret store, người nhận cảnh báo; chưa chạy hai backup script end-to-end trên remote thật hoặc đo restore API/workflow từ bản off-site. Vì vậy số 8,79 giây chỉ là thời gian clone DB nhỏ tổng hợp, không đại diện RTO production. Hướng dẫn cấu hình ở [OPERATIONS.md](OPERATIONS.md).

**Task 11 — phần đã triển khai:** `/api/ops` báo revision migration, database size, PostgreSQL active connections/deadlocks/WAL generation, SQLite WAL size và queue/lease. `scripts/db_ops_check.py` có thể xác thực admin qua HTTPS bằng credential từ secret environment, so revision và ngưỡng DB size/connection, kiểm backup age/hash/remote artifact, lease/job age; trả exit code lỗi và có thể gửi webhook. Có checklist phát hành ở [DB_RELEASE_CHECKLIST.md](DB_RELEASE_CHECKLIST.md).

**Task 11 còn mở:** template scheduler đã có nhưng chưa có scheduler/monitoring host đang chạy, ngưỡng production được duyệt, webhook/người trực để thử nhận cảnh báo. Disk trống host, WAL disk usage, slow-query latency và autovacuum vẫn cần exporter/cấu hình hạ tầng; WAL API hiện chỉ là bộ đếm generation.

**Sau merge `main` ngày 2026-11-23:** migration spam từng dùng trùng revision `009` với migration search của Task 9, làm Alembic có hai head. Đã đổi spam branch thành `009_spam`, merge point `010` phụ thuộc cả search `009` và spam `009_spam`; `alembic heads` chỉ còn `010` và full Pytest không ghi failure. Không chạy migration trên database personal active trong lượt merge này: DB đó vẫn revision `009` cho tới khi clone upgrade/backup/bảo trì được duyệt. Release mới phải nâng schema lên `010` trước khi bật operations check expected revision `010`.

**Kiểm tra personal sau merge:** PostgreSQL, API và ML của project `safespace-personal` đều `healthy`; local health endpoint trả `status: ok`, ML primary/fallback sẵn sàng, circuit closed, Gemini/Celery đang bật. PostgreSQL active đọc revision `009`. Đây là trạng thái phù hợp để chuẩn bị clone upgrade, nhưng chưa phải quyền chạy migration active: bước kế tiếp là backup mới → restore/upgrade ở đích cô lập tới `010` → role/workflow smoke → chỉ sau đó mới xin duyệt maintenance window cho personal.

**Regression gần nhất:** `162 passed, 10 skipped, 257 deselected` trong `4 phút 14 giây`; có 2 warning dependency/regex đã biết. Sửa `training/train.py` để thiếu executable Git chỉ ghi revision `unknown`, không làm huấn luyện baseline thất bại trong runtime image tối giản.

## Danh sách công việc

- [x] **Task 1 — Xác định DB đang được ứng dụng sử dụng**
  - Kiểm tra cấu hình DB của API, worker và dispatcher trong từng môi trường; đối chiếu với [backend/config.py](../backend/config.py) và các Compose tương ứng.
  - Xác định tiến trình Safe-Space nào đang chạy, vai trò của nó và DB mà tiến trình sử dụng. Nếu dùng Docker, kiểm tra trạng thái các service bằng Compose.
  - Phân biệt cấu hình trong `.env` với cấu hình đã được nạp vào tiến trình đang chạy; không in hoặc chia sẻ mật khẩu.
  - **Hoàn thành khi:** xác định được DB active của từng tiến trình, vị trí lưu và môi trường (local, test hay production).

- [x] **Task 2 — Lập bản đồ nơi lưu dữ liệu**
  - Ghi lại DB ứng dụng, Redis, test DB, đường dẫn file/volume, môi trường sử dụng và dịch vụ truy cập.
  - Đối chiếu [Compose SQLite](../deploy/compose/sqlite.yml), [Compose PostgreSQL](../deploy/compose/postgres.yml), [Compose production](../deploy/compose/production.yml) và [hướng dẫn triển khai](../deploy/README.md).
  - **Hoàn thành khi:** phân biệt rõ dữ liệu local, test và production; xác nhận Redis là hạ tầng job, không phải DB nghiệp vụ chính.

- [x] **Task 3 — Lập ma trận yêu cầu, dữ liệu và kiểm thử**
  - Dùng [tài liệu yêu cầu hệ thống](../../../CHỦ-ĐỀ-2-1.docx) để đối chiếu FR-01 đến FR-09 với bảng/cột, thao tác đọc/ghi, quyền truy cập, chính sách lưu giữ và test.
  - Kiểm tra các luồng comment, prediction, moderation case, brief/job, decision, appeal và audit.
  - **Hoàn thành khi:** mỗi yêu cầu có nơi lưu dữ liệu và cách kiểm chứng; các mục chưa có bằng chứng được đánh dấu rõ.

- [x] **Task 4 — Sao lưu DB trước khi kiểm tra/nâng cấp**
  - Chọn công cụ theo loại DB: [SQLite backup tool](../scripts/sqlite_backup.py) hoặc quy trình PostgreSQL trong [OPERATIONS.md](OPERATIONS.md).
  - Lưu backup ở vị trí khác DB nguồn; không ghi đè backup cũ.
  - **Hoàn thành khi:** có bản backup mới, xác minh được tính toàn vẹn và nguồn/đích được ghi nhận.

- [x] **Task 5 — Restore backup sang môi trường thử nghiệm**
  - Khôi phục vào file/database mới, không restore đè DB đang chạy.
  - Kiểm tra integrity, khóa ngoại, quyền DB và các luồng smoke test trên bản khôi phục.
  - **Hoàn thành khi:** bản khôi phục chạy được workflow cần thiết; thời gian backup/restore được ghi lại.

- [x] **Task 6 — Đối chiếu schema và migration**
  - So sánh schema của DB active với migration hiện có trong [migrations/](../migrations/).
  - Trên DB thử nghiệm ở Task 5, kiểm tra và thử nâng đến revision mới nhất; repo hiện có migration đến `007`.
  - **Hoàn thành khi:** bản thử nghiệm đạt đúng revision, kiểm tra toàn vẹn đạt và regression tests liên quan thành công.

- [x] **Task 7 — Lập kế hoạch nâng cấp DB active**
  - Nếu DB active chưa ở revision mới nhất, lên lịch bảo trì, tạo backup sát thời điểm nâng cấp, xác định kiểm tra sau nâng cấp và phương án rollback bằng restore.
  - Chỉ nâng DB active sau khi quy trình đã chạy thành công trên bản sao.
  - **Hoàn thành khi:** kế hoạch được duyệt và có kết quả thử nghiệm nâng cấp/rollback trên bản sao.

- [x] **Task 8 — Rà soát quyền và vòng đời dữ liệu**
  - Kiểm tra role owner/API/worker và grants trong [roles.sql](../deploy/postgres/roles.sql).
  - Thống nhất dữ liệu cần bảo vệ, mã hóa ổ đĩa/backup, retention, quy trình ẩn/xóa dữ liệu và xử lý token/session hết hạn.
  - **Hoàn thành khi:** có ma trận quyền đã kiểm thử và chính sách lưu/xóa dữ liệu được thống nhất.

- [x] **Task 9 — Đo hiệu năng trước khi thay index**
  - Dùng dữ liệu đại diện đã ẩn danh để đo truy vấn queue, tìm kiếm, lịch sử và phân trang; kiểm tra query plan trước khi thêm/sửa index.
  - Đo riêng thời gian DB và thời gian toàn luồng. Đối chiếu p95 ≤ 3 giây cho thời gian từ nhận comment đến phân loại/định tuyến theo yêu cầu.
  - **Hoàn thành khi:** có baseline, danh sách truy vấn chậm và kết quả đo sau tối ưu.

- [ ] **Task 10 — Tự động hóa backup và diễn tập restore** *(công cụ và DB-only drill xong; triển khai vận hành còn thiếu)*
  - [x] Có script mã hóa/xác minh/upload/retention và bằng chứng restore DB tổng hợp sang DB mới.
  - [x] Có runner backup/verify → retention opt-in → operations check và template systemd daily timer cho Linux production.
  - [ ] Cấu hình lịch 12:00 giờ Hà Nội và remote/khóa thật ngoài host; diễn tập restore off-site gồm role + API workflow smoke và cảnh báo.
  - **Hoàn thành khi:** backup gần nhất ở remote độc lập được kiểm chứng; restore đầy đủ có thời gian đo; quy trình và người phụ trách đã xác nhận.

- [ ] **Task 11 — Thiết lập giám sát và tiêu chí phát hành** *(check runner và checklist xong; vận hành/cảnh báo còn thiếu)*
  - [x] Có runner health/backup-age/backlog snapshot và checklist nghiệm thu release.
  - [x] Có template systemd chạy runner, với hardening, staging directory và kiểm tra remote/ops bắt buộc.
  - [ ] Tích hợp scheduler/metrics/alert recipient trên host thật; thử cảnh báo đến người trực và ghi kết quả release gate.
  - **Hoàn thành khi:** theo dõi có lịch chạy, metric/ngưỡng được duyệt, cảnh báo nhận được và checklist được thực thi trên release.

## Nguyên tắc an toàn

- Không chạy migration, downgrade, restore hoặc test phá hủy trực tiếp trên DB người dùng.
- Luôn thử trên bản sao; giữ DB nguồn nguyên vẹn cho tới khi kiểm tra sau nâng cấp đạt.
- Không đưa `.env`, mật khẩu, URL kết nối có credential hoặc dữ liệu người dùng vào tài liệu này.
