> Tài liệu lịch sử. Các trạng thái, số đo và đường dẫn máy trong bản này chỉ áp dụng cho lượt rà soát đã ghi. Hướng dẫn hiện hành: [README](../../README.md), [vận hành](../OPERATIONS.md), [điều kiện phát hành](../PLAN.md).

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
| Personal PostgreSQL: project `safespace-personal`, DB `safespace`, volume `safespace-personal_production_postgres`, revision `007` | `pg_dump -Fc`; archive đọc được bằng `pg_restore --list`; SHA-256 bản trong container khớp file host | safespace-personal-20261122-220805.dump (`../../backups/task4-20261122-220805/safespace-personal-20261122-220805.dump`, hồ sơ gốc ngoài Git) (56,665 bytes) | SHA-256 `474ccda0364aa67461dcb999d64b7834fd6c2f47ddaa37e2db2d3ea8be6ad3b6` |
| Demo PostgreSQL: project `safespace-demo`, DB `safespace`, volume `safespace-demo_production_postgres`, revision `007` | `pg_dump -Fc`; archive đọc được bằng `pg_restore --list`; SHA-256 bản trong container khớp file host | safespace-demo-20261122-220805.dump (`../../backups/task4-20261122-220805/safespace-demo-20261122-220805.dump`, hồ sơ gốc ngoài Git) (56,664 bytes) | SHA-256 `b92761ff966e4c71bae1ecf3e24554af0139e014b78899385795acf34553f275` |
| SQLite local: `/app/data/safespace.db`, bind từ `data/safespace.db`, revision `004` | `scripts/sqlite_backup.py backup`; kiểm tra `integrity_check`, `foreign_key_check` trên nguồn và bản sao; SHA-256 bản container khớp file host | safespace-sqlite-20261122-220805.db (`../../backups/task4-20261122-220805/safespace-sqlite-20261122-220805.db`, hồ sơ gốc ngoài Git) (286,720 bytes) | Integrity `ok`, 0 lỗi FK; SHA-256 `157f92ab6034f8cf2fd62fd951605833fae367668b4044a651e3ebd085039997` |

Các file nằm trong `backups/task4-20261122-220805/`; thư mục này được `.gitignore` bỏ qua. Chúng là bản backup trên cùng host/repository, chưa được mã hóa hoặc chuyển ra ngoài host, nên không thay thế backup off-site. PostgreSQL dump là archive của từng database; khi restore cần áp lại định nghĩa/grants role từ `deploy/postgres/` theo quy trình trong `docs/OPERATIONS.md`. Kết quả restore được ghi ở Task 5.

## Bằng chứng khôi phục (Task 5)

- [x] **Task 5 — Restore backup sang môi trường thử nghiệm** — Đã restore cả ba backup vào đích mới ngày `2026-11-22`; các DB PostgreSQL thử nghiệm chạy trong container/network cô lập không publish port. Sau kiểm tra, container/network tạm được dọn; file SQLite restore được giữ làm bản thử nghiệm.

| Backup nguồn | Đích restore | Kiểm tra dữ liệu/quyền | Workflow và thời gian |
| --- | --- | --- | --- |
| SQLite `backups/task4-20261122-220805/safespace-sqlite-20261122-220805.db` | safespace-sqlite-restored.db (`../../backups/task5-restore-20261122-221841/safespace-sqlite-restored.db`, hồ sơ gốc ngoài Git) | `scripts/sqlite_backup.py restore` kiểm integrity/FK/schema trên source và target; revision `004`, integrity `ok`, 0 lỗi FK; SHA-256 `157f92ab6034f8cf2fd62fd951605833fae367668b4044a651e3ebd085039997` khớp nguồn | Thời gian restore đo bằng lần chạy lặp tới file mới: `1.832 s`. SQLite restore chưa chạy workflow HTTP riêng. |
| Personal PostgreSQL dump trong Task 4 | Database clone `task5_personal` trong PostgreSQL test tạm | `pg_restore --exit-on-error` thành công; revision `007`, 0 FK chưa validate. Grants kiểm tra đúng: API đọc/insert comment, update status nhưng không update text; worker đọc case/job nhưng không đọc comments hoặc insert decisions. | `scripts/smoke_workflow.py`: **PASS**, `14.528 s`; brief `READY`, decision đóng case, decision record/audit/notification đều xác nhận. `pg_restore`: `2.500 s`. |
| Demo PostgreSQL dump trong Task 4 | Database clone `task5_demo` trong cùng cluster test tạm, độc lập với `task5_personal` | `pg_restore --exit-on-error` thành công; revision `007`, 0 FK chưa validate. Cùng ma trận grants API/worker như personal. | Workflow clone ghi comment `HIDDEN`, brief `READY`, decision `HIDE`, audit `3` sự kiện và notification `2`; `pg_restore`: `2.148 s`. |

DB PostgreSQL thử nghiệm dùng role test và chỉ chứa bản restore cộng tài khoản/record smoke test; container dùng `tmpfs`, không truy cập DB active và đã được xóa sau kiểm tra. SQLite restore còn ở `backups/task5-restore-20261122-221841/` (được `.gitignore` bỏ qua). Các kết quả này chứng minh restore/smoke trên bản sao; không phải diễn tập backup off-site hoặc khôi phục production. Task 6 có thể dựng lại PostgreSQL test từ các archive Task 4 trước khi kiểm migration.

## Bằng chứng schema và migration (Task 6)

- [x] **Task 6 — Đối chiếu schema và migration** — Đã đối chiếu DB PostgreSQL active personal/demo ở revision `007` với chuỗi migration trong repo (`001`–`007`). SQLite active vẫn ở `004`; không chạy migration trên các DB active.
- Tạo hai file riêng trong `backups/task6-migration-20261122-223635/`: clone trước nâng cấp `safespace-sqlite-preupgrade-004.db` và clone thử nghiệm `safespace-sqlite-migrated-007.db`. Chạy `alembic upgrade head` bằng source hiện tại của repo trên clone; revision đạt `007`.
- Kiểm tra sau nâng cấp đạt: `integrity_check=ok`, `foreign_key_check` có 0 lỗi, số comment giữ nguyên (5); bảng `comment_saves`/`comment_reposts` và các cột `parent_id`, `analysis_attempts`, `analysis_next_attempt` đều hiện diện.
- Bản Docker image SQLite đang chạy chỉ chứa migrations đến `004`, nên không dùng image đó làm nguồn migration. Lệnh nâng cấp dùng container tạm mount source hiện tại của repo và chỉ tác động file clone.
- Regression assertions cho các thay đổi `005`–`007` đã chạy và PASS trên bản clone. Bộ pytest có sẵn chưa chạy được trong môi trường này: Python trên host trỏ tới interpreter không tồn tại, còn image app không cài `pytest`; cần chạy `tests/test_account_migration.py` và `tests/test_product_hardening.py::test_migration_upgrade_and_sqlite_restore` trong môi trường dev có pytest trước khi phát hành.

## Danh sách công việc

- [x] **Task 1 — Xác định DB đang được ứng dụng sử dụng**
  - Kiểm tra cấu hình DB của API, worker và dispatcher trong từng môi trường; đối chiếu với [backend/config.py](../../backend/config.py) và các Compose tương ứng.
  - Xác định tiến trình Safe-Space nào đang chạy, vai trò của nó và DB mà tiến trình sử dụng. Nếu dùng Docker, kiểm tra trạng thái các service bằng Compose.
  - Phân biệt cấu hình trong `.env` với cấu hình đã được nạp vào tiến trình đang chạy; không in hoặc chia sẻ mật khẩu.
  - **Hoàn thành khi:** xác định được DB active của từng tiến trình, vị trí lưu và môi trường (local, test hay production).

- [x] **Task 2 — Lập bản đồ nơi lưu dữ liệu**
  - Ghi lại DB ứng dụng, Redis, test DB, đường dẫn file/volume, môi trường sử dụng và dịch vụ truy cập.
  - Đối chiếu [Compose SQLite](../../deploy/compose/sqlite.yml), [Compose PostgreSQL](../../deploy/compose/postgres.yml), [Compose production](../../deploy/compose/production.yml) và [hướng dẫn triển khai](../../deploy/README.md).
  - **Hoàn thành khi:** phân biệt rõ dữ liệu local, test và production; xác nhận Redis là hạ tầng job, không phải DB nghiệp vụ chính.

- [x] **Task 3 — Lập ma trận yêu cầu, dữ liệu và kiểm thử**
  - Dùng tài liệu yêu cầu hệ thống (`../../../../CHỦ-ĐỀ-2-1.docx`, hồ sơ gốc ngoài Git) để đối chiếu FR-01 đến FR-09 với bảng/cột, thao tác đọc/ghi, quyền truy cập, chính sách lưu giữ và test.
  - Kiểm tra các luồng comment, prediction, moderation case, brief/job, decision, appeal và audit.
  - **Hoàn thành khi:** mỗi yêu cầu có nơi lưu dữ liệu và cách kiểm chứng; các mục chưa có bằng chứng được đánh dấu rõ.

- [x] **Task 4 — Sao lưu DB trước khi kiểm tra/nâng cấp**
  - Chọn công cụ theo loại DB: [SQLite backup tool](../../scripts/sqlite_backup.py) hoặc quy trình PostgreSQL trong [OPERATIONS.md](../OPERATIONS.md).
  - Lưu backup ở vị trí khác DB nguồn; không ghi đè backup cũ.
  - **Hoàn thành khi:** có bản backup mới, xác minh được tính toàn vẹn và nguồn/đích được ghi nhận.

- [x] **Task 5 — Restore backup sang môi trường thử nghiệm**
  - Khôi phục vào file/database mới, không restore đè DB đang chạy.
  - Kiểm tra integrity, khóa ngoại, quyền DB và các luồng smoke test trên bản khôi phục.
  - **Hoàn thành khi:** bản khôi phục chạy được workflow cần thiết; thời gian backup/restore được ghi lại.

- [ ] **Task 6 — Đối chiếu schema và migration**
  - So sánh schema của DB active với migration hiện có trong [migrations/](../../migrations).
  - Trên DB thử nghiệm ở Task 5, kiểm tra và thử nâng đến revision mới nhất; repo hiện có migration đến `007`.
  - **Hoàn thành khi:** bản thử nghiệm đạt đúng revision, kiểm tra toàn vẹn đạt và regression tests liên quan thành công.

- [ ] **Task 7 — Lập kế hoạch nâng cấp DB active**
  - Nếu DB active chưa ở revision mới nhất, lên lịch bảo trì, tạo backup sát thời điểm nâng cấp, xác định kiểm tra sau nâng cấp và phương án rollback bằng restore.
  - Chỉ nâng DB active sau khi quy trình đã chạy thành công trên bản sao.
  - **Hoàn thành khi:** kế hoạch được duyệt và có kết quả thử nghiệm nâng cấp/rollback trên bản sao.

- [ ] **Task 8 — Rà soát quyền và vòng đời dữ liệu**
  - Kiểm tra role owner/API/worker và grants trong [roles.sql](../../deploy/postgres/roles.sql).
  - Thống nhất dữ liệu cần bảo vệ, mã hóa ổ đĩa/backup, retention, quy trình ẩn/xóa dữ liệu và xử lý token/session hết hạn.
  - **Hoàn thành khi:** có ma trận quyền đã kiểm thử và chính sách lưu/xóa dữ liệu được thống nhất.

- [ ] **Task 9 — Đo hiệu năng trước khi thay index**
  - Dùng dữ liệu đại diện đã ẩn danh để đo truy vấn queue, tìm kiếm, lịch sử và phân trang; kiểm tra query plan trước khi thêm/sửa index.
  - Đo riêng thời gian DB và thời gian toàn luồng. Đối chiếu p95 ≤ 3 giây cho thời gian từ nhận comment đến phân loại/định tuyến theo yêu cầu.
  - **Hoàn thành khi:** có baseline, danh sách truy vấn chậm và kết quả đo sau tối ưu.

- [ ] **Task 10 — Tự động hóa backup và diễn tập restore**
  - Thiết lập lịch backup ra ngoài host, mã hóa, retention, kiểm tra backup mới nhất và cảnh báo khi job thất bại.
  - Windows personal có tác vụ `SafeSpace Personal PostgreSQL Backup` lúc 12:00 giờ Hà Nội. Script `deploy/ops/personal-backup.ps1` chạy dưới tài khoản Windows đã cấu hình OAuth Drive, cần phiên đăng nhập và Docker Desktop đang chạy. Lượt chạy thử từ Task Scheduler ngày 25/11/2026 trả mã `0`, xác minh backup trên Drive và health local. Cần xác nhận lần tự chạy lúc 12:00. Xem `LastTaskResult` trong Task Scheduler và `D:/SafeSpace-Backups/staging/personal-backup-last-run.log` để kiểm tra lần chạy gần nhất.
  - Restore thử sang DB mới; kiểm tra quyền, schema và workflow; ghi RPO/RTO đo được. Xem các mục tiêu đề xuất trong [PLAN.md](../PLAN.md) và thống nhất trước khi áp dụng.
  - Ngày 24/11/2026, đã tải bản backup personal mã hóa 58.362 byte từ Google Drive, đối chiếu SHA-256 và giải mã. Restore vào PostgreSQL cô lập đạt revision `009` sau 12,91 giây tính từ lúc bắt đầu tải. Sau 19,34 giây, bản sao đạt `010` và qua kiểm tra quyền API/worker, index tìm kiếm và khóa ngoại. Bốn bảng `comments`, `review_cases`, `decisions` và `audit` đều có 0 bản ghi trước và sau migration.
  - Ngày 25/11/2026, diễn tập lại từ Drive trên PostgreSQL cô lập với API chạy bằng `ss_api` và brief chạy bằng `ss_worker`. Restore đạt `009` sau 14,78 giây và nâng lên `010` sau 20,46 giây tính từ lúc bắt đầu tải. Workflow với tài khoản giả, ML/LLM demo đạt trong 2,19 giây: đăng nhập, đọc API kiểm duyệt tài khoản và spam, gửi bình luận, tạo brief `READY`, quyết định `HIDE`, đối chiếu audit/notification và xác nhận bình luận ẩn không hiện trong feed. Còn cần đo với dữ liệu đại diện và xác minh lịch tự chạy lúc 12:00.
  - Cùng ngày, benchmark off-site với dữ liệu tổng hợp pilot ghi nhận archive mã hóa 821.167 byte, 5.100 comment, 1.000 case, 500 decision và 5.200 audit. Từ lúc bắt đầu tải Drive, restore đạt `009` sau 9,46 giây và clone lên `010` sau 14,37 giây. Số bản ghi giữ nguyên trước/sau migration. Workflow và endpoint kiểm duyệt chạy trong 4,37 giây. Đây là phép đo pilot nhỏ trên cùng host, còn cần phép đo phục hồi trên host khác và với tải/dung lượng mục tiêu trước khi xác nhận RTO cho 50 GB.
  - **Hoàn thành khi:** có bằng chứng restore thành công, quy trình vận hành và người phụ trách.

- [ ] **Task 11 — Thiết lập giám sát và tiêu chí phát hành**
  - Theo dõi tình trạng DB, dung lượng đĩa, kết nối, độ trễ, backup gần nhất, backlog job và lỗi migration.
  - Bổ sung checklist nghiệm thu cho môi trường/release cuối.
  - Ngày 24/11/2026, runner đạt kiểm tra health local, manifest, tuổi, hash local và sự hiện diện của backup mới trên Drive. Health qua Vercel trả HTTP `502` khi tunnel đã dừng. Đã khởi động lại tunnel personal và xác nhận URL tunnel mới trả `200`. Còn cần cập nhật `BACKEND_ORIGIN` trên Vercel, kiểm tra `/api/ops` bằng tài khoản monitor và xác nhận người trực nhận cảnh báo thử.
  - Ngày 25/11/2026, `/api/ops` trên clone PostgreSQL `010` trả `200` cho admin giả và `403` cho author. Đã xác nhận các số liệu revision, dung lượng DB, kết nối và lease. Personal vẫn cần xác minh bằng tài khoản monitor nếu đưa phần giám sát này vào vận hành.
  - Khung bảo trì personal đã chọn là 12:00 giờ Hà Nội. Image chuẩn bị `safespace-personal-release:1791855-010-json2` đã xác nhận Alembic head `010`, hai endpoint kiểm duyệt còn thiếu và schema thành công cho 45/45 thao tác. Frontend xử lý lỗi proxy đã deploy Vercel Production, deployment `dpl_CwifLL2j7idsWYLQJywTRQQnnr4k`. Sau khi lịch backup 12:00 chạy, kiểm tra kết quả, dừng luồng ghi, tạo và xác minh backup sát giờ rồi mới chạy migration. Dùng `deploy/compose/personal-release.yml` để triển khai cùng image cho init, API, dispatcher và worker. Khi khởi động API, giữ cấu hình ML, PostgreSQL và tunnel hiện tại; xác nhận revision, health local/public và các endpoint trước khi kết thúc bảo trì.
  - **Hoàn thành khi:** cảnh báo đến được người phụ trách và checklist có kết quả kiểm chứng.

## Nguyên tắc an toàn

- Không chạy migration, downgrade, restore hoặc test phá hủy trực tiếp trên DB người dùng.
- Luôn thử trên bản sao; giữ DB nguồn nguyên vẹn cho tới khi kiểm tra sau nâng cấp đạt.
- Không đưa `.env`, mật khẩu, URL kết nối có credential hoặc dữ liệu người dùng vào tài liệu này.
