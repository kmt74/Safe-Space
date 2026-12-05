> Tài liệu lịch sử. Các trạng thái, số đo và đường dẫn máy trong bản này chỉ áp dụng cho lượt rà soát đã ghi. Hướng dẫn hiện hành: [README](../../README.md), [vận hành](../OPERATIONS.md), [điều kiện phát hành](../PLAN.md).

# Kế hoạch hoàn thiện yêu cầu và phát hành SafeSpace công khai

**Rà soát ngày 27/11/2026:** xem [kết quả và kế hoạch chi tiết](requirements-review-2026-11-27.md) cùng [ma trận rà soát 60 mục](../../evaluation/acceptance-review-20261127.csv). Các kết quả bên dưới được giữ theo ngày/revision lịch sử; trạng thái release hiện tại được phân biệt trong bản rà soát mới.

**Sau khi bật Docker:** [báo cáo test, sửa và deploy Vercel](vercel-demo-2026-11-27.md) ghi kết quả mới; demo `https://thraeds.vercel.app` đã qua browser HTTPS với model/LLM/DB/job thật. Các mục lịch sử về API 502/format fail trong rà soát ban đầu đã được xử lý.

**Thay đổi phạm vi 21/11/2026 theo yêu cầu người dùng:** tài khoản chỉ còn tạo tài khoản và đăng nhập, không xác minh email/khôi phục/đổi mật khẩu/quản lý thiết bị. Không cần SMTP, Mailpit, account-mailer hoặc email delivery gate. Đăng ký dùng được ngay; tài khoản cũ giữ nguyên. Các mô tả email/account lifecycle ngày 17/11 bên dưới là lịch sử và đã được thay thế bởi phạm vi này. Những mục hạ tầng, ML, LLM, quota và vận hành khác vẫn được theo dõi riêng. Hướng dẫn hiện tại ở OPERATIONS mục 4.


**Kế hoạch gốc 16/11/2026; cập nhật tài khoản 17/11 trên `kmt`, phát triển từ `main` `900f846`.** Theo yêu cầu mới: phần huấn luyện/đánh giá chất lượng ML do người khác phụ trách; kế hoạch này tập trung vào các yêu cầu còn lại và đưa website lên Internet cho mọi người sử dụng. Triển khai công khai là mục tiêu bắt buộc của nhóm trong kế hoạch này, dù đề bài cho phép demo mô phỏng.

Chưa deploy hoặc mua dịch vụ trong lượt lập kế hoạch. Chưa có thông tin host, domain, tài khoản triển khai, dịch vụ gửi email và ngân sách vận hành. Các phần dưới là việc cần làm và tiêu chí kiểm chứng, không phải khẳng định đã PASS.

**Cập nhật code tài khoản 17/11:** đã triển khai UI/API đăng ký author, email verify/resend, forgot/reset/change password và list/revoke sessions; migration 004 giữ user cũ, token single-use hashed/HMAC, durable SMTP outbox/mailer riêng, cooldown/lease/retry, production configuration gates và grants PG. Đã chạy suite chung 110 passed (8 PG skipped, 257 integration deselected), bộ account/workflow/hardening cuối 53 passed (25 account tests, có nâng hash legacy), real API/SMTP browser E2E 1 passed, 3 browser mocks và frontend build PASS. Docker/PG và SMTP TLS/domain/provider thật chưa được kiểm chứng; **PROD-03 = PARTIAL, code/test xong nhưng deployment evidence còn thiếu**. Hướng dẫn ở docs/OPERATIONS.md mục 4. Các mục LLM, load, quota toàn cục, hosting/backup/alerts vẫn giữ nguyên phạm vi còn lại.

**Dọn cấu trúc repo 17/11:** toàn bộ Docker Compose nằm ở `deploy/compose/`; xem [deploy/README.md](../../deploy/README.md). Giữ SQLite local, thống nhất PostgreSQL production, bỏ production SQLite/override debug và script race thủ công đã có bộ integration thay thế. Log race được lưu trong `logs/evaluation/pg-races/`. Đã đối chiếu 7 cấu hình/tổ hợp Compose sau resolve với bản trước: services, build context, bind mounts, project name và volumes không đổi; runner PowerShell parse PASS, pytest collection không lỗi. Không restart stack hoặc migrate DB ứng dụng trong lượt dọn này.

## 1. Thế nào là hoàn thành

**Kiểm chứng trước merge 17/11:** Docker đã được phục hồi; chạy lại **17 SQLite integration**, **240 PostgreSQL race** và **8 PostgreSQL role tests**, tất cả PASS. CI source `0f83846` SUCCESS với **120 unit/regression tests**, 8 role tests riêng, 3 browser tests, 1 account API/DB/SMTP E2E và build hai image. Đã sửa `scripts/init_db.py` để chạy trực tiếp không cần PYTHONPATH. Xem [báo cáo merge](merge-kmt-2026-11-17.md). Các giới hạn Docker/CI chưa chạy trong các lượt cũ bên dưới là lịch sử; host/domain/SMTP thật, quota/alerts, off-site backup và nghiệm thu public vẫn còn.

**Chuẩn hóa source 17/11:** root dùng `pyproject.toml` cho pytest/Ruff; dependencies ở `requirements/`, mẫu môi trường/Alembic ở `config/`, launcher ở `scripts/`, Dockerfile backend ở `deploy/docker/`, hướng dẫn và báo cáo ở `docs/`. Đã chuẩn hóa Python/frontend, thay wildcard import, bỏ import thừa và script sinh evidence cũ ghi đường dẫn cố định. Image backend chỉ cài runtime pins; SQL errors ẩn bound parameters. CI lint/format/unit/browser/account E2E/build image đã có source, còn xác nhận run trên GitHub. Kiểm tra local: **117 passed, 8 PG skipped, 257 integration deselected** trong suite chính; **2 release/backup tests mới passed**; account API/DB/SMTP E2E **1 passed**; product browser **3 passed**; frontend build, lint/format và 7 topology Compose PASS. Docker daemon timeout nên chưa build image/chạy PG tại máy này. Không migrate DB người dùng hoặc thay bundle ML trong lượt dọn.

Bản cuối phải đồng thời có:

1. Luồng chức năng FR-01–09 hoạt động, có regression tự động và E2E qua UI với backend/DB/worker thật.
2. LLM brief có bằng chứng đánh giá ý nghĩa; latency, độ tin cậy, quyền và audit được kiểm chứng đúng môi trường.
3. Website chạy ở domain HTTPS, có tài khoản người dùng dùng được, cơ chế chống lạm dụng, backup/restore, monitoring và người vận hành.
4. Một release thống nhất: source commit, image, schema, cấu hình, model do người phụ trách ML bàn giao, prompt và policy; có ma trận requirement → test/run/report.

**Ranh giới ML:** không đưa việc train/tune/evaluator/comparator vào danh sách thực hiện của kế hoạch này. Người phụ trách ML bàn giao bundle/runtime dependencies, thresholds/versions, kết quả chất lượng và giới hạn. Đội web vẫn phải kiểm tra HTTP contract, timeout/fallback, release tương thích và tốc độ end-to-end. Không được kết luận “tất cả requirements PASS” nếu chưa nhận bằng chứng ML cho các mục thuộc người đó.

Trong [evaluation/acceptance.csv](../../evaluation/acceptance.csv): `IMPLEMENTED_TESTED` nghĩa là đã có code/test bằng chứng, không phải đã nghiệm thu public; `PARTIAL`, `NOT_EVALUATED`, `TARGET_UNVERIFIED`, `NEEDS_INPUT`, `DEVIATION` phải xử lý hoặc giải trình. `scope=ML_EXTERNAL` là bàn giao ngoài phạm vi này; `SHARED_INTEGRATION` là đội web vẫn kiểm phần tích hợp. Các dòng `PROD-*` là điều kiện do mục tiêu mở website công khai, không gán ngược thành FR mới của đề.

## 2. Hiện trạng cần biết

| Đã có | Còn cần đóng trên bản cuối |
| --- | --- |
| Đăng nhập/role/ownership, comment/routing, queue, review, notification, report/appeal, policy version và audit | E2E đủ cả vòng appeal outcome trên backend thật; xác nhận quyền và UI trên HTTPS |
| BE-01–03: stack riêng, fault tests, barrier/race tests; báo cáo 17 SQLite integration và 240 PostgreSQL cases | Không viết lại; chạy xác nhận trên release ứng viên và phần ảnh hưởng sau thay đổi, gắn commit/config/log |
| Ngày 16/11 trước lượt lập kế hoạch: 91 pytest passed, 3 Playwright mock passed, build PASS; Compose validate | Đây là kết quả local. 257 integration cases không chạy trong lượt mặc định; hiện có 7 PG role tests cần DB riêng |
| REC-04 đã có TestClient kiểm `/health` và `/predict` trả 503 cho bundle baseline hỏng | Cần smoke ở process/container với artifact release bàn giao; không gọi phần TestClient hiện có là “chưa test HTTP” |
| Backup/migration/restore tools và kiểm tra baseline; rollback code cũ đã qua login/submit SQLite | Restore/rollback cần đủ case→brief→decision→notification trên topology cuối, không chỉ counts/hash/health |
| `deploy/compose/production.yml`, PostgreSQL 3 role, Redis/Celery, Nginx/Caddy, secure cookie, no demo seed | Chưa có server/domain thật, backup ngoài host, cảnh báo, tài khoản public hoặc nghiệm thu HTTPS |
| Endpoint `/api/ops`, rate limit Redis, retry/lease/outbox | Chưa có cảnh báo ra ngoài, quota chi phí LLM toàn cục, giới hạn theo tài khoản và lịch trực moderator |
| Adapter Gemini và validators quote/clause/schema | Chưa có case set/rubric/rating report để chứng minh brief phù hợp ≥90% |

Docker local đang không phản hồi ở lần kiểm tra gần nhất; phải khôi phục Docker hoặc dùng runner Linux/staging trước khi chạy integration. Không vì vậy mà phủ nhận các báo cáo cũ, cũng không coi báo cáo cũ là PASS cho bản đã thay đổi. Báo cáo 97 passed trước merge và lượt 91 passed + 6 skipped khác phạm vi; không cộng hoặc coi skip là pass.

## 3. Từng requirement cần kiểm bằng gì

### 3.1 Chức năng FR

| Requirement | Dùng gì để kiểm | Ca bắt buộc trong bộ nghiệm thu | Bằng chứng/điều kiện PASS |
| --- | --- | --- | --- |
| **FR-01 tiếp nhận comment** | Pytest API/DB + Playwright UI | Submit hợp lệ; input sai/ngoài giới hạn; double-click/lost response; DB lỗi trước/sau commit | Comment đã xác nhận chỉ lưu một lần, không mất sau restart; lỗi rõ; ảnh/trace UI và DB assertions |
| **FR-02 scores** | Contract test HTTP với ML + smoke artifact bàn giao | Đủ 6 nhãn, số hữu hạn, version đúng; response thiếu nhãn/sai schema/sai release | Web/API không hiển thị hoặc áp dụng scores sai. Chất lượng dự đoán do người phụ trách ML cung cấp |
| **FR-03 publish/hold/risk** | Pytest integration trên DB thật | Dưới/trên ngưỡng, nhãn ưu tiên cao, policy thiếu/không phủ nhãn, timeout | Trạng thái và case/priority khớp luật; policy/model/threshold version truy vết; lỗi không mặc định publish |
| **FR-04 dashboard** | Playwright desktop/mobile, API thật | Queue sorting/priority, filter/search, pagination, case cũ, nhiều moderator, loading/error | Thấy nguồn/scores/status đúng, không đọc dữ liệu trái quyền, mobile dùng được |
| **FR-05 LLM brief** | Schema/quote/clause tests + integration job + chấm người | Bình luận/policy thật; quote/identity/ML failure/report/appeal/injection; READY/FAILED/stale | Validator qua chỉ là điều kiện kỹ thuật; thêm report người chấm để chứng minh phù hợp ≥90%, không khẳng định quan trọng thiếu căn cứ |
| **FR-06 moderator decision** | Pytest transaction/race + Playwright | APPROVE/HIDE/REQUEST_MORE_REVIEW; reason rỗng; author quyết định; hai moderator cạnh tranh; brief đến muộn | Chỉ moderator/admin thắng hợp lệ; status/decision/audit/notification trong cùng transaction; AI không tự quyết định |
| **FR-07 appeal** | Pytest ownership/race + E2E hai tài khoản | Tác giả xem trạng thái, appeal HIDE, appeal lặp/khác owner; UPHELD và OVERTURNED | Giữ lịch sử gốc, có quyết định appeal mới, visibility và notification cuối đúng; không chỉ test gửi appeal |
| **FR-08 logging/trace** | DB/API assertions, audit reconstruction, manual report | Chọn một comment, dựng lịch sử từ submit→routing→decision→appeal | Có actor/reason, content/case/context/model/threshold/policy versions; người thường không đọc audit/brief nội bộ |
| **FR-09 fallback** | Docker fault injection trên stack riêng | ML lỗi/timeout; policy thiếu; Redis down/restart; worker chết sau claim; LLM 429/503/JSON/timeout; DB lỗi | Không mất dữ liệu đã xác nhận, không tự safe/permanent action; manual review dùng được, recovery/retry hữu hạn; giữ cả ca FAIL |

### 3.2 Chất lượng, tính nhất quán và giá trị sử dụng

| Yêu cầu | Cách chứng minh | Việc còn thiếu |
| --- | --- | --- |
| **REQ-01 và phần metrics REQ-02** | Báo cáo/bundle/predictions do người phụ trách ML bàn giao | Theo dõi phụ thuộc, không train hoặc sửa đánh giá ML trong kế hoạch này |
| **REQ-02 phần routing/workload** | Integration + thống kê các đường ML success, fallback, report, appeal | Tách ML-review offline do ML cung cấp với workload moderator thực tế |
| **REQ-03 chất lượng brief** | Case set + rubric freeze, hai người chấm độc lập, phân xử bất đồng | Viết runner qua job pipeline; lưu ratings/adjudication, coverage/mẫu số và lỗi. Báo availability riêng, không loại ngầm case fail |
| **REQ-04 human oversight** | RBAC/DB role tests + race + E2E | Mọi quyết định cuối có actor moderator; worker không sửa decision/content; stale brief không ghi đè; moderator có thể bác AI |
| **REQ-05 reliability** | Fault/recovery + restart + backup/restore/rollback diễn tập thật | Full workflow sau restore; grant lease recovery trên PG; xác nhận không báo thành công trước commit |
| **REQ-06 access/audit** | Ma trận role × endpoint × owner; 7 PG role tests; audit/version assertions | Chạy trên DB thật; anonymous/author/other-owner/mod/admin; worker/API/owner đúng quyền; không lộ secrets |
| **REQ-07 latency** | Benchmark HTTP hoặc k6 trên cấu hình staging gần production | p95 routing ≤3 giây tại tải đã chốt; tách LLM. Sửa benchmark gộp HTTP 201 để fallback không bị tính ML success; giữ transport/JSON/429/5xx và pending |
| **Product/User value** | Study manual vs assisted với người tham gia hiểu policy | Cùng chất lượng case/tham chiếu; cân bằng thứ tự; đo thời gian, độ đúng, lỗi nặng, workload, tỷ lệ sửa/bác AI; báo hạn chế mẫu |
| **C1–C9 / F01–F14 / ASM-01–10** | Đối chiếu ma trận acceptance với code, config và dữ liệu từng run | PG để khớp C7 trên bản public; Gemini qua adapter hợp C6; F06 thực tế chỉ gửi job_id, context tra DB cần cập nhật tài liệu; ML-owned items nhận bàn giao |

**Phân biệt test và đánh giá:** kiểm thử tự động chứng minh quyền, trạng thái, transaction, schema và hành vi lỗi; người chấm chứng minh chất lượng ý nghĩa brief; study chứng minh giá trị với moderator; chạy thật trên host chứng minh deploy/restore/restart/HTTPS. Không thay một loại bằng loại khác.

## 4. Bộ công cụ và môi trường

| Lớp | Công cụ sử dụng | Chạy ở đâu | Kết quả cần lưu |
| --- | --- | --- | --- |
| Unit/API contract | Pytest + FastAPI TestClient/HTTPX hiện có | Máy dev và CI mỗi PR | JUnit, failed assertions, revision |
| DB/worker/broker | Docker Compose, PostgreSQL/SQLite/Redis/Celery + mocks HTTP | Test project độc lập, Linux CI hoặc staging | Integration/race logs, invariants, cấu hình seed/cleanup |
| UI end-to-end | Playwright; API/DB/worker thật, provider mock trong CI | CI/staging; lượt smoke domain dùng tài khoản test | HTML report, screenshots/trace; desktop và mobile |
| LLM semantic | Runner qua job, JSONL checks, CSV ratings + 2 người chấm | Staging riêng, provider thật trong ngân sách | Attempts/failures, versions, ratings/adjudication, quality/availability/timing/usage |
| Performance | Sửa `scripts/benchmark.py`; k6 nếu cần ramp-up/threshold tự động | Staging gần production, generator tách khi đo tải | p50/p95/p99, throughput, error rate, CPU/RAM/disk, warm-up/input/concurrency |
| Security | Tests auth/ownership/CSRF/XSS/rate limit; npm audit + pip-audit; ZAP baseline và rà soát tay | CI dependency scans; ZAP/browser trên staging do nhóm quản lý | Báo cáo và phân loại từng finding, fixes/regressions; scan không thay kiểm RBAC |
| Deployment/operations | Docker Compose + Caddy/Nginx, curl/browser/Playwright, `pg_dump`/`pg_restore`, log/uptime alerts | Host thật; restore vào DB/môi trường mới | TLS/cookie/port checks, restart/restore/rollback timings và full smoke |

Tận dụng `scripts/test-integration.ps1`, `scripts/test-pg-races.ps1`, `tests/integration/test_db_roles.py` và `scripts/smoke_workflow.py`. Chưa có CI Linux runner tương đương PS thì bổ sung script/workflow phù hợp. `smoke_workflow.py` hiện cho phép PASS khi brief FAILED/UNAVAILABLE để chứng minh manual fallback; **smoke release bình thường phải yêu cầu brief READY**, còn fallback là ca riêng. Bổ sung vòng appeal; không dùng script hiện tại để kết luận đã đủ toàn bộ E2E.

## 5. Các việc phải hoàn thiện trước khi mọi người đăng ký dùng

Đây là các việc `PROD-*` do mục tiêu public, không tự gán thành yêu cầu môn học mới.

| Mã | Hiện trạng / công việc | Kiểm chứng và điều kiện mở public |
| --- | --- | --- |
| **PROD-01 host/runtime** | Chọn VPS Linux chạy dịch vụ liên tục; PostgreSQL theo `deploy/compose/production.yml`; DB và model volume bền vững | Clean install trên host mới; khởi động lại server/container không mất comment/decision/job; chỉ edge publish public ports |
| **PROD-02 domain/HTTPS** | Domain/subdomain, DNS về VPS, Caddy certificate/renewal, Nginx reverse proxy | Truy cập từ mạng ngoài; HTTP redirect HTTPS; chứng chỉ hợp lệ; cookie Secure/HttpOnly/SameSite; routing reload SPA đúng; real IP không bị giả mạo qua forwarded headers |
| **PROD-03 tạo tài khoản/đăng nhập** | Chỉ còn tạo tài khoản author và đăng nhập; đã bỏ email verification/recovery/session UI theo yêu cầu 21/11 | Đăng ký vào được ngay, email trùng bị từ chối, mật khẩu sai bị từ chối, session/logout hoạt động, không tự cấp role; nghiệm thu lại trên domain đích |
| **PROD-04 anti-abuse/cost** | Rate limit Redis hiện chủ yếu theo IP/path; chưa có quota user và budget stop toàn hệ thống | Giới hạn submit/report/retry-brief theo user + IP và quota LLM toàn cục; tránh report spam/queue growth; hết budget không gọi provider tiếp, manual review vẫn dùng được; cơ chế xử lý tài khoản spam có người phụ trách |
| **PROD-05 backup/restore** | Volume chưa phải off-site backup; cần lịch dump, nơi lưu ngoài VPS và retention | Backup định kỳ, kiểm hash/encryption/access, diễn tập restore DB mới + đúng grants + đủ workflow; ghi RPO/RTO thực đo. Đề xuất ban đầu RPO ≤24h/RTO ≤60 phút, là SLO nhóm cần chốt, không phải số của đề |
| **PROD-06 monitor/operator** | Health và `/api/ops` đã có nhưng chưa có alert channel hoặc người xử lý | Alert uptime/5xx, ML health, queue age, stuck job/lease, CPU/RAM/disk, backup age và provider quota/cost tới người phụ trách; thử tạo một sự cố trên staging và đo nhận/xử lý cảnh báo |
| **PROD-07 release/rollback** | Đã có CI lint/format/unit/browser/account E2E và build image; còn xác nhận run trên GitHub và chưa có pipeline deploy đã diễn tập; cần image/commit/schema/config/model/policy/prompt version thống nhất | PR CI qua → staging → release tag → production; backup trước migration; rollback image/code compatible schema; model handoff rollback đúng release; không tự downgrade DB; lưu runbook và full smoke sau rollback |
| **PROD-08 security** | Có origin checks, secure config, role/grants và proxy; cần test qua toàn chuỗi public | Test CSRF/origin, XSS text rendering, IDOR, role escalation, login/reset brute-force, cookie/session expiry, spoof IP; audit dependencies/secrets/logs; xử lý finding nghiêm trọng có thể khai thác trước khi mở rộng |
| **PROD-09 UX/policy/data** | Cần trang hướng dẫn, policy/report/appeal và liên hệ hỗ trợ phù hợp người ngoài nhóm | Nêu chỉ phân tích comment tiếng Anh, policy/version, AI là hỗ trợ, thông báo trạng thái/lỗi; mô tả dữ liệu gửi LLM và lưu trữ tối thiểu; empty/error/loading states; bỏ/ẩn nút chưa hoạt động gây hiểu lầm |
| **PROD-10 live acceptance** | Host/domain live chưa được nghiệm thu | Tài khoản mới từ mạng ngoài đi hết normal→moderation→notification→appeal→outcome; real brief READY; thử quyền, tải pilot, restart, restore, rollback và alert; có moderator và owner vận hành được chỉ định |

Mở beta có tài khoản được cấp để thử nghiệm trước; **mục tiêu cuối là đăng ký tự phục vụ**, không dừng ở beta mời tài khoản. Chỉ bật registration sau khi account lifecycle/anti-abuse/cost và smoke đã đạt. Không có lời hứa uptime/độ an toàn tuyệt đối từ một lượt scan hoặc unit tests.

## 6. Phương án triển khai đề xuất

### Topology

```mermaid
flowchart LR
    User[Người dùng Internet] --> Edge[Caddy HTTPS]
    Edge --> Web[Nginx React]
    Web --> API[FastAPI]
    API --> ML[ML HTTP do người phụ trách bàn giao]
    API --> DB[(PostgreSQL)]
    Dispatcher[Outbox dispatcher] --> DB
    Dispatcher --> Redis[(Redis)]
    Redis --> Worker[Celery Brief Worker]
    Worker --> DB
    Worker --> LLM[Gemini API]
    AccountMailer[Account Mailer] --> DB
    AccountMailer --> Mail[Dịch vụ email xác minh và reset]
    DB --> Backup[Backup ngoài VPS]
    Monitor[Health và alerts] --> Operator[Người vận hành]
```

Dùng VPS + Docker Compose là phương án ban đầu vì repo đã có đầy đủ backend, broker, worker, DB và Caddy. Deploy riêng frontend không đủ để đáp ứng các workflow. Không cần Kubernetes hoặc tách nhiều nhà cung cấp trước khi có nhu cầu thực đo.

- **Host pilot:** điểm xuất phát 4 vCPU, 8 GiB RAM, SSD khoảng 80 GiB, Linux được Docker hỗ trợ. Đây là ước lượng triển khai nhỏ, chưa phải benchmark hoặc bảo đảm p95. Đo tải và memory với runtime người phụ trách ML bàn giao rồi tăng tài nguyên nếu cần; không yêu cầu GPU trước khi có số đo.
- **Máy local:** i7-13700H và khoảng 32 GiB RAM đã kiểm kê phù hợp để bắt đầu chuẩn bị/test; D: còn nhiều dung lượng. Không dùng laptop cá nhân làm máy chủ public lâu dài. Docker/WSL local cần sửa hoặc chuyển integration lên Linux runner.
- **Staging và production:** env/DB/volumes/secrets riêng; staging ưu tiên host riêng hoặc gateway/cổng phân tách. Hai file production SQLite/PG cùng project name `safespace-production`; không chạy chúng như hai stack độc lập cùng lúc hoặc hai edge cùng chiếm 80/443.
- **Network:** public 80/443 tới Caddy, SSH giới hạn quản trị; PostgreSQL/Redis/API/ML không publish Internet. Docker published ports có thể vượt quy tắc ufw, cần kiểm provider firewall và port scan từ ngoài.
- **Storage:** PG/Redis/Caddy data persistent; model/release read-only, secrets ngoài Git; off-site backup và giữ release trước. SQLite local giữ nguyên; nếu chuyển dữ liệu cũ sang PG thì viết migration và đối soát riêng, Compose không tự chuyển.
- **Accounts:** admin/moderator tạo qua CLI server-side hoặc workflow quản trị được kiểm quyền; self-registration luôn author. Có tài khoản test riêng và moderator thực sự xử lý queue của người dùng.
- **Email/LLM:** khóa chỉ ở service cần dùng; budget và alert. Không đưa secrets vào `VITE_*`, source, image hay logs. Chốt nhà cung cấp/ngân sách trước cấu hình kết nối thật.

### Trình tự đưa lên Internet

1. Chốt VPS/domain, nơi backup, email provider, quota LLM, người vận hành và phạm vi tải pilot. Chuẩn bị `.env` production mới, DB mới và secret riêng; giữ nguyên dữ liệu local.
2. Hoàn tất các thiếu hụt code/QA theo phần 5, CI và E2E; nhận runtime contract từ người phụ trách ML. Freeze release ứng viên.
3. Dựng staging topology PG/Redis/worker/API/Web; chạy migrations/grants, seed policy đã chốt, tạo tài khoản test; bật email sandbox/mock khi test tự động.
4. Chạy integration/race/role, UI E2E, LLM thực có budget, chấm người, load và security; diễn tập restore/rollback/alerts. Sửa lỗi và chạy lại phần ảnh hưởng.
5. Trên VPS production: cài Docker/Compose, kiểm volumes/firewall/DNS, cấu hình Caddy, deploy đúng release; chạy init/migration một cách kiểm soát. Bản đầu dùng DB mới; upgrade phải có backup và kế hoạch compatible schema.
6. Kiểm từ mạng ngoài domain/certificate/cookies và full workflow bằng tài khoản test. Production bình thường phải có real brief READY; fault injection nặng/load burst thực hiện ở staging.
7. Mở beta tài khoản được cấp, theo dõi queue/cost/error và moderator capacity; xử lý phát sinh. Chỉ chuyển sang đăng ký tự phục vụ khi các gate public đạt.
8. Lưu URL, release ID, acceptance/evidence, backup/restore/rollback runbook và người chịu trách nhiệm. Vận hành liên tục sau ngày bảo vệ.

Lệnh Compose dưới đây chỉ minh họa điểm vào triển khai sau khi chuẩn bị host/env/runtime; bản hiện tại vẫn tắt registration và chưa đủ các mục PROD để mở rộng public:

```bash
docker compose --env-file /etc/safespace/production.env -p safespace-production -f deploy/compose/production.yml config --quiet
docker compose --env-file /etc/safespace/production.env -p safespace-production -f deploy/compose/production.yml up --build -d
docker compose --env-file /etc/safespace/production.env -p safespace-production -f deploy/compose/production.yml ps
```

`deploy/compose/production.yml` là cấu hình production PostgreSQL độc lập; cấu hình production SQLite cũ đã được bỏ. Xem [deploy/README.md](../../deploy/README.md) để chọn môi trường. Deploy bằng image/tag đã test được ưu tiên khi pipeline sẵn; `up --build` phù hợp bước bootstrap ban đầu đã kiểm trên staging. `deploy/compose/ml.yml` hiện chỉ chọn transformer build target; đội runtime phải bảo đảm image/dependencies phù hợp bundle bàn giao trước khi dùng ở production.

## 7. Chia việc và thứ tự

| Nhóm việc | Chủ trì | Đầu ra cụ thể |
| --- | --- | --- |
| Backend, account, quyền và DB | Người 1 + frontend phối hợp | Account lifecycle, quota/anti-abuse backend, PG role/lease test, full recovery/restore/rollback; migration và runbook |
| ML bên ngoài kế hoạch | Người phụ trách ML | Bàn giao contract/runtime/bundle + report; đội web kiểm phần tích hợp, không làm lại training |
| LLM/policy và vận hành quota | Người 3 | Cases/rubric, runner/attempt telemetry, ratings/adjudication, token/cost report; budget enforcement phối hợp Backend |
| UI/QA/CI và nghiệm thu | Người 4 | Account UI/email flows, E2E, CI, benchmark/k6, security checks, user study và acceptance |
| Hạ tầng/deploy | Một người được nhóm chỉ định, phối hợp Người 1 | VPS/domain/TLS/mail/backup/alerts/secrets, staging→production, release/rollback và lịch trực |

Nếu bốn thành viên, người phụ trách ML có thể tiếp nhận thêm hạ tầng sau khi bàn giao; không ngầm giả định người đó rảnh ngay. Hai người chấm brief có thể là Người 1 và 4; Người 3 tổ chức; ghi lại người phân xử và chuyên môn policy.

| Giai đoạn | Việc thực hiện | Gate kết thúc |
| --- | --- | --- |
| **A — Rà coverage và chuẩn bị host** | Chốt acceptance, kiến trúc public PG, tải/budget/provider/operator; sửa Docker hoặc dùng Linux runner; dựng CI | Mỗi requirement có owner/test/environment; staging có thể dựng lặp lại |
| **B — Hoàn thiện chức năng và kiểm thử** | Public accounts, quota, UI E2E, LLM runner/human rating, benchmark, study; tận dụng BE tests hiện có | Các FR/non-ML REQ đã có bằng chứng, thiếu sót được sửa và regression qua |
| **C — Nghiệm thu staging** | Full topology, security/load/recovery/restore/rollback, backup/alerts; nhận ML handoff | Release ứng viên qua các gate; số đo chất lượng đạt mục tiêu hoặc ghi rõ còn FAIL và tiếp tục cải thiện |
| **D — Public beta** | Deploy domain thật, TLS, smoke; tài khoản được cấp; theo dõi và xử lý queue | PROD-01/02/05/06/07/08/09/10 có evidence host đích; beta dùng được |
| **E — Mở đăng ký và bàn giao** | Account lifecycle/abuse/budget đã đạt; bật đăng ký, theo dõi rollout; chốt report | PROD-03/04 và toàn bộ gate public đạt; URL live và owner vận hành; không bỏ lại phần beta làm mục tiêu cuối |

Không đặt lịch ngày khi chưa có hạn nộp/nguồn lực. Đường găng là account/email + LLM đánh giá bằng người + host/backup/ops + release acceptance; không phải viết lại 240 race tests hoặc huấn luyện ML trong nhóm việc này.

## 8. Các gate trước khi tuyên bố hoàn thành

- **G1 chức năng:** FR-01–09 có trace test, E2E backend thật và evidence đúng revision; app cho phép moderator xử lý cả khi AI lỗi.
- **G2 chất lượng:** REQ-03 có human evaluation phù hợp ≥90%, không unsupported important claims trong bộ nghiệm thu; REQ-07 routing p95 ≤3 giây tại môi trường/tải đã chốt; study manual/assisted thực sự thực hiện. Phần ML do người phụ trách cung cấp report phù hợp. Không ghi toàn bộ PASS khi còn target FAIL/NOT_RUN.
- **G3 dữ liệu/quyền:** role/ownership/race/version qua, PG lease recovery kiểm thật; restore/rollback đủ workflow, không mất dữ liệu đã xác nhận; bản app public không dùng tài khoản/DB demo.
- **G4 public:** domain HTTPS từ Internet, tạo tài khoản/đăng nhập hoạt động, moderator quản lý được queue, budget/quota chống lạm dụng có hiệu lực; private services không lộ public.
- **G5 vận hành:** backup ngoài host đã restore thử, alert có người nhận, restart/rollback đã diễn tập, tài nguyên đáp ứng tải pilot, secrets/release/runbooks được quản lý.
- **G6 hồ sơ:** `evaluation/acceptance.csv` và reports gắn cùng commit/image/config/policy/prompt/schema/runtime; mọi skipped/FAIL/NOT_RUN/giới hạn được ghi, URL và hướng dẫn người dùng/vận hành đầy đủ.

Mỗi evidence có ngày, revision/dirty state, command/config, môi trường/tải và raw outputs. Lưu test logs, Playwright traces, ratings, load/security/restore reports trong `logs/evaluation/<run_id>/`, đồng thời gói/đăng artifact để người khác truy cập được vì thư mục này mặc định ignore Git. Không đưa secrets/cookies/email tokens hoặc DB người dùng vào hồ sơ chia sẻ.

## 9. Nguồn kỹ thuật đã đối chiếu

Đề bài, báo cáo kiến trúc và hai báo cáo BE đã được đọc ở lượt rà soát trước. Các yêu cầu public bổ sung theo yêu cầu mới của người dùng. Kỹ thuật triển khai/kiểm chứng được đối chiếu ngày 16/11:

- [Docker Compose production](https://docs.docker.com/compose/how-tos/production/): một server và cấu hình môi trường staging/production.
- [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https): DNS/80/443 và certificate storage bền vững.
- [Docker firewall integration](https://docs.docker.com/engine/network/packet-filtering-firewalls/): published ports và ufw cần kiểm thực tế.
- [OWASP Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html), [Forgot Password](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html): thiết kế tài khoản/recovery có kiểm soát.
- [k6 thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/): điều kiện pass/fail cho metrics tải; thresholds cụ thể của nhóm phải chốt riêng.
- [ZAP baseline](https://www.zaproxy.org/docs/docker/baseline-scan/): spider/passive findings, không thay kiểm thử nghiệp vụ/quyền; [pip-audit](https://github.com/pypa/pip-audit): dependency audit Python.
