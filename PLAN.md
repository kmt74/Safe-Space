# PLAN — Hoàn thiện SafeSpace với 4 người

**Cập nhật: 16/11/2026 · Tích hợp `be-eval-final` với `main` đã chứa `kmt`, `ngot`, `thao`.** Chưa có tên thành viên nên dùng Người 1–4. [README.md](README.md) là nguồn duy nhất cho kiến trúc, cách chạy và trạng thái kiểm chứng; file này chỉ giữ việc còn lại và phân công.

**Kiểm tra tích hợp 16/11:** 91 pytest passed, 3 Playwright passed, frontend build và năm Compose configs PASS; parity baseline 50/50 (max diff 0), rollback code `7baec88` với SQLite schema `003` PASS. Đã sửa grant `lease` cho dispatcher PostgreSQL và bỏ đường dẫn máy cá nhân khỏi runner rollback. Docker daemon chưa phản hồi: cần chạy lại 7 PG role tests (gồm regression mới), 17 SQLite integration và 240 PG race cases. Giữ `compose.production.yml` dùng SQLite; PostgreSQL production là lựa chọn riêng tại `compose.production.pg.yml`.

## 1. Mục tiêu và điểm xuất phát

Hoàn thành yêu cầu trong **CHỦ ĐỀ 2 (1).docx** và **Báo cáo kiến trúc SafeSpace — Chủ đề 2 — Nhóm 4.pdf** đã được nhóm cung cấp: FR-01–FR-09, REQ-01–REQ-07, C1–C9, luồng F01–F14 và các assumptions. Tài liệu gốc không kèm repo; không tự đặt thêm ngưỡng F1 hoặc recall nhãn hiếm thành yêu cầu chính thức.

**Không làm lại:** các sửa ML contract, idempotency, comment cũ/appeal, phân trang, context/history/pinning brief, checksum/startup, migration 003, backup/release/package CLI và Compose production đã có. Nền kiểm chứng là 41 pytest + 3 browser mock tests và build qua; vẫn phải mở rộng tích hợp, fault/race và đánh giá chất lượng.

**Các khoảng thiếu quyết định:**

| Khoảng thiếu | Việc phải hoàn tất |
| --- | --- |
| ML | Chốt dataset/splits, evaluator độc lập, train DistilBERT thật và so sánh baseline; recall test baseline lưu 83,97% chưa đạt 85% |
| LLM | Policy/rubric/case set chung, batch runner, số đo latency/token/cost và hai người chấm ý nghĩa brief |
| Hệ thống | Stack test riêng, lỗi phân tán, transaction đồng thời, restore/rollback có workflow và benchmark đúng phạm vi |
| Nghiệm thu | CI, E2E backend thật, manual–assisted study, matrix yêu cầu→bằng chứng và clean install |
| Kiến trúc/production | Giữ SQLite theo yêu cầu; ghi ngoại lệ C7. Host/domain và PostgreSQL chỉ mở theo điều kiện bên dưới |

**Phân loại:** phát triển model/sửa ứng dụng/vận hành là *code chức năng*; evaluator/test/benchmark/CI là *code đánh giá*; chấm brief và user study là *đánh giá cần người*. Có code không đồng nghĩa tiêu chí chất lượng đã đạt.

## 2. Phân công và ranh giới chỉnh sửa

| Người | Vai trò | Khu vực chính | Bàn giao |
| --- | --- | --- | --- |
| **1** | Backend, tích hợp & vận hành | Backend lifecycle/DB, integration fixtures, Compose test, migration, recovery/deploy | Stack test + fault/race/restore/rollback reports |
| **2** | ML & dữ liệu | `training/`, `ml_service/`, ML evaluator, model bundle | Protocol/split hashes + evaluator + DistilBERT + comparison |
| **3** | LLM & policy | `jobs.py`, `brief_config.py`, brief schema/runner/rubric | Policy/cases + checks/ratings + availability/latency/cost |
| **4** | Frontend, QA & nghiệm thu | Frontend/E2E, CI, benchmark, acceptance/study | CI/E2E + performance/user-study + hồ sơ cuối |

Mỗi ticket có một người chủ trì theo nhóm dưới. Người 1 và 4 là hai người chấm brief đề xuất, chấm độc lập sau khi hiểu policy; Người 2 phân xử bất đồng nếu đủ chuyên môn, nếu không thì mời moderator/đại diện policy. Người 3 tổ chức và tổng hợp, không lấy tự chấm của người viết prompt làm bằng chứng duy nhất.

### Người 1 — Backend, tích hợp & vận hành

**Mục tiêu:** chứng minh workflow đúng khi component lỗi hoặc có thao tác đồng thời. Ước lượng **3–5 ngày công local**, không gồm deploy/PostgreSQL.

| Ticket | Trạng thái | Công việc cụ thể | Đầu ra và điều kiện hoàn tất | Phụ thuộc |
| --- | :---: | --- | --- | --- |
| **BE-01 · P1** | **DONE** | Dựng stack test riêng: API, ML HTTP, SQLite, Redis, Celery và LLM HTTP mock. Tách env/fixtures khỏi unit tests đang ép demo | Đề xuất `compose.test.yml`, `tests/integration/`; chạy được submit→case→job→brief, tự setup/cleanup DB/queue riêng; không dùng dữ liệu ứng dụng hoặc key trả phí | Làm ngay; Người 4 dùng cho CI/E2E |
| **BE-02 · P1** | **DONE** | Fault injection: ML down/slow/schema sai; policy thiếu; Redis down/restart; worker chết sau claim; LLM 429/503/timeout/JSON sai; DB lỗi trước/sau commit | Mỗi ca có expected invariant, kết quả và bằng chứng. Comment đã xác nhận lưu không mất; ML lỗi không tự publish; manual review vẫn dùng được; retry/lease/dedupe hồi phục hữu hạn. Lỗi có fix + regression. Kiểm chứng qua suite 92 tests | BE-01; Người 3 phối hợp provider mock |
| **BE-03 · P1** | **DONE** | Barrier tests và quyền/state/trace versions | Giữ nghiệm thu mới hơn từ nhánh thao: PostgreSQL 240/240 passed, đủ RACE-01–07; SQLite integration 17/17 passed. Runner `scripts/test-pg-races.ps1`, log `pg_races.txt`; xem cập nhật 14/11 bên dưới | BE-01; Người 4 nối acceptance |
| **BE-04 · P1** | **REVIEW** | Fresh install + upgrade revision lịch sử; restore rồi chạy workflow; model mismatch, offline–HTTP parity và rollback code/model trên stack riêng | Có bằng chứng baseline cho REC-01–07, với REC-06 chỉ PASS một phần: REC-01..03, 07 PASS; REC-04 (vá threshold seal + **4 test hồi quy**, 4/4 passed 5.36s); REC-05 (50 mẫu đa dạng, diff 1.38e-17); REC-06 (**PASS một phần**: code cũ `7baec88` tương thích schema 003; giới hạn: chạy SQLite + ML demo mode, chưa kiểm chứng với PG 3-role). Báo cáo: `logs/evaluation/be-final/restore_report.md`. WAITING_INPUT để DONE: bundle DistilBERT (ML-04) | BE-01; bắt đầu bằng baseline, hoàn tất với bundle ML-04 |
| **BE-05 · P3, có điều kiện** | **WAITING_INPUT** | Dùng Compose production hiện có trên host/domain đã chọn; tài khoản thật, quota/monitoring, lịch backup ra ngoài host, rollback deploy | Cấu hình `compose.production.yml`, Caddy, Nginx, `DEMO_SEED=false`, `REGISTRATION_ENABLED=false` và runbook đã kiểm chứng; chờ host, domain, chứng chỉ SSL và ngân sách LLM thật để hoàn tất nghiệm thu HTTPS ngoài Internet. Báo cáo: `logs/evaluation/be-final/deploy_report.md` | Sau nghiệm thu local + có host/domain/ngân sách |
| **BE-06 · Có điều kiện** | **DONE (local PG)** | Nếu cần đúng C7 PostgreSQL: tách migration owner/API runtime/worker role, kiểm tra grants và workflow trên PostgreSQL thật | Đã tách 3 role `ss_owner`, `ss_api`, `ss_worker`. Worker không thể sửa comments/decisions hoặc SELECT bảng nhạy cảm; API chỉ sửa cột `status` của comments. Test quyền `tests/integration/test_db_roles.py` đạt **6/6 passed** (0 skipped, 9.03s) và workflow smoke PASS (9.962s) trên PostgreSQL local. *Chưa kiểm chứng trên production host*. Báo cáo: `logs/evaluation/be-final/pg_permissions.md` | Chỉ thực hiện khi nhóm chọn phạm vi PostgreSQL |

**Cập nhật 13/11/2026 — BE-01: DONE.** Stack Compose test riêng và test HTTP `submit→case→job→brief` đã chạy pass; `scripts/test-integration.ps1` dựng stack sạch, chạy test rồi luôn xóa riêng container/network/SQLite/Redis volumes của project test. Không dùng DB ứng dụng hay provider key thật.

**Cập nhật 13/11/2026 — BE-02: DONE.** Fault matrix chạy pass 13/13: ML down/slow/schema sai; policy thiếu/manual review; Redis stop/restart; LLM 429/503/timeout/JSON sai và retry; worker chết sau claim rồi lease/dispatcher phục hồi; lỗi DB trước commit không lưu comment và lỗi sau commit giữ comment để recovery. Tests phát hiện và regression-fix hai lỗi: policy coverage ghi đè lỗi policy thiếu; DB IntegrityError không phải duplicate bị trả nhầm 409.

**Cập nhật 14/11/2026 — BE-03: DONE.** Thêm barrier tests HTTP đồng thời cho decision–decision, policy–decision và report–decision; xác nhận kết quả chỉ thuộc các trạng thái tuần tự hóa hợp lệ và không để lại decision/audit/notification sai. Bổ sung kiểm tra RBAC, ownership, action không hợp lệ, stale/closed case, appeal lặp và trace actor/reason/content/model/threshold/policy versions. PostgreSQL 16 acceptance chạy **240/240 passed** (7 nhóm RACE-01–07 × 30 vòng, cộng 30 vòng kiểm tra tuần tự hai hướng RACE-03; 761,14 giây); log tại `pg_races.txt`, runner dọn stack và volumes riêng. SQLite integration: **17/17 passed**; suite mặc định **41 passed, 257 deselected** (gồm 17 SQLite integration và 240 ca PostgreSQL). RACE-03 xác nhận cả hai luồng tuần tự hợp lệ—report→approve và approve→report—nhưng không thể coi đây là hai request đồng thời đều hợp lệ ở cùng trạng thái ban đầu: report yêu cầu comment `PUBLISHED` và chuyển sang `HELD`, còn decision yêu cầu case `OPEN`.

**Việc tiếp theo:** BE-04 fresh install/upgrade, restore rồi chạy workflow, model mismatch/parity và rollback; cần giữ report/evidence riêng. Khi backend lỗi từ QA/LLM, Người 1 sửa lifecycle/transaction; người báo lỗi giữ ca hồi quy và xác nhận lại.

### Người 2 — ML & dữ liệu

**Mục tiêu:** có model được tự huấn luyện, so sánh tái hiện được và kết luận trung thực. Ước lượng **4–7 ngày công**, chưa gồm chờ dataset/GPU.

| Ticket | Công việc cụ thể | Đầu ra và điều kiện hoàn tất | Phụ thuộc |
| --- | --- | --- | --- |
| **ML-01 · P1** | Lấy đúng train/validation/test chung; chốt nguồn, schema, nhãn 0/1, -1, duplicate/overlap, overlength/language và support nhãn hiếm | Đề xuất `evaluation/data_protocol.json` + validator; split hashes/counts/coverage/exclusions; lỗi dữ liệu phải báo rõ, không âm thầm đổi split/loại mẫu | Viết validator ngay; chạy thật chờ dataset/protocol |
| **ML-02 · P1** | Viết `scripts/evaluate_model.py` chỉ nạp bundle và đọc test, không train/tune; xuất predictions từng mẫu | Metrics tái tính được, lưu model/data/threshold/config hash; any-toxic recall, ML-review rate, P/R/F1/support/FN theo nhãn, macro/micro-F1 và non-toxic FPR. Synthetic data chỉ test công cụ | Schema ML-01; chưa cần đợi train xong |
| **ML-03 · P1** | Fine-tune DistilBERT bằng pipeline hiện có; chọn hyperparameter/checkpoint và thresholds trên validation, ghi experiment config | Bundle model/tokenizer thật; seed/command/dependency/hardware/code revision; model/threshold đóng băng trước test cuối. Không dùng checkpoint toxicity sẵn thay tự fine-tune | Dataset/protocol ML-01 + CPU/GPU |
| **ML-04 · P1** | Đánh giá baseline–DistilBERT cùng protocol; slices quote/negation/identity trung tính/obfuscation/sarcasm/ngắn–dài; phân tích FP/FN và high-risk labels | `ml_metrics.json`, `predictions.csv`, comparison/error report; chọn release có hash/lineage, bàn giao Người 1 kiểm tra parity/rollback. FAIL vẫn phải giữ trong báo cáo | ML-02/03; phối hợp BE-04 |

**Quy tắc ML:** đạt khi any-toxic recall ≥85% **và** ML-review ≤30% trên cùng test chung. ML-review offline là tỷ lệ bị ngưỡng gắn cờ; workload thực còn gồm fallback/report/appeal/re-review, phải báo riêng. Không tune trên test; nếu test đã dùng để phát triển thì ghi nhận và thống nhất lại protocol cuối. Không tự thay split chung bằng `training/split.py`.

**Cập nhật ML 16/11:** đã merge protocol/validator, evaluator/comparator cùng unit tests và notebook từ `ngot`. ML-03/04 còn chờ bundle DistilBERT, CSV/predictions/metrics gốc và xác nhận protocol chung. Báo cáo ML có số recall không thống nhất (84,28%/84,35%), đều dưới 85%; cần đối chiếu đầu ra gốc trước khi chốt kết quả. Không thay baseline đang dùng bằng model chưa được bàn giao.

**Việc đầu tiên:** thu thập splits/protocol và viết evaluator. Khi còn chờ dữ liệu, hoàn thiện validator/evaluator bằng fixtures; không tạo số nghiệm thu bằng dữ liệu giả.

### Người 3 — LLM & policy

**Mục tiêu:** đo brief có căn cứ, phù hợp policy và hỗ trợ moderator; không đồng nhất schema pass với chất lượng. Ước lượng **3–5 ngày công**, chưa gồm lịch chấm/chờ policy.

| Ticket | Công việc cụ thể | Đầu ra và điều kiện hoàn tất | Phụ thuộc |
| --- | --- | --- | --- |
| **LLM-01 · P1** | Chốt policy/version/clause IDs và case set: abuse/threat, safe-but-reported, quotation, identity trung tính, ML failure, appeal, injection | Đề xuất `evaluation/brief_cases.jsonl`, `evaluation/brief_rubric.json`; mỗi ca có source/context, evidence/policy/action tham chiếu hoặc tập action chấp nhận được; định nghĩa mẫu số/coverage trước chạy | Bản nháp làm ngay; nghiệm thu chờ policy chung |
| **LLM-02 · P1** | Viết `scripts/evaluate_briefs.py`: dry-run/mock, batch thật có budget cap; lưu mọi attempt, thành công/lỗi, schema/quote/clause checks và config pin | `brief_checks.jsonl` + raw results; không loại âm thầm ca fail/stale/retry. Đo pipeline bằng job; direct-provider probe được ghi riêng | LLM-01 + harness BE-01 |
| **LLM-03 · P1** | Thu thập/bổ sung timestamps cho queue wait, processing từng attempt, total latency/retry; usage tokens, availability và chi phí | Model/prompt/policy/context versions + usage/timing report. Thiếu usage ghi UNKNOWN, không coi là 0; công thức giá có nguồn/ngày. Nếu cần đổi schema, thêm migration mới; budget chốt trước gọi batch | LLM-02; Người 1 review instrumentation |
| **LLM-04 · P2** | Pilot rubric, hai người chấm độc lập; sửa rubric trước freeze; chạy bộ nghiệm thu, phân xử bất đồng và tổng hợp | Ratings/adjudication, agreement, tỷ lệ phù hợp, unsupported important claims và loại lỗi; availability báo riêng. Không dùng LLM judge chưa hiệu chuẩn thay người chấm | LLM-01/02/03 + lịch người chấm |

**Rubric tối thiểu:** phân biệt quan sát/nhận định; quote chính xác và liên quan; policy match đúng; không bịa intent/history/context; suggested action thận trọng; thể hiện điều chưa chắc chắn. Report/appeal là lời khai chưa xác minh, không mặc nhiên là sự thật.

**Quy tắc LLM:** brief phù hợp ≥90% theo định nghĩa/mẫu số đã chốt, không có khẳng định quan trọng thiếu căn cứ trong tập nghiệm thu. Công bố riêng schema/quote/clause validity, semantic quality và availability. Cỡ mẫu 100–200 có thể dùng để lập ngân sách ban đầu, không phải chuẩn bắt buộc hay bảo đảm chất lượng.

**Việc đầu tiên:** policy/cases/rubric và runner mock; giữ provider Gemini hiện có. Người 1/4 chấm, Người 3 tổ chức và tổng hợp.

### Người 4 — Frontend, QA & nghiệm thu

**Mục tiêu:** có CI, phép đo đúng và bộ bằng chứng chứng minh lợi ích sử dụng. Ước lượng **4–6 ngày công**, chưa gồm tuyển/lịch moderator study.

| Ticket | Công việc cụ thể | Đầu ra và điều kiện hoàn tất | Phụ thuộc |
| --- | --- | --- | --- |
| **QA-01 · P1** | CI pytest + frontend build + ba mock browser tests; thêm integration job khi stack sẵn sàng | Đề xuất `.github/workflows/ci.yml`; clean checkout chạy được, không cần key thật; unit/mock/integration tách mode, giữ JUnit/Playwright reports | Làm ngay; integration chờ BE-01 |
| **QA-02 · P1** | E2E backend thật trên stack riêng: submit→routing→case→brief→decision→notification→appeal; quyền, stale, comment cũ, unavailable và mobile | Case-by-case reports; sửa `workflow.spec.ts` theo mode, không đợi template demo khi dùng Gemini. Real-provider smoke chạy tùy chọn; không ghi test lên DB người dùng | BE-01; Người 1 xử lý backend lỗi |
| **QA-03 · P1** | Sửa `scripts/benchmark.py`: full submit HTTP tới routing đã commit; phân nhóm ML success/fallback/pending/4xx/429/5xx/transport/JSON error | p50/p95/p99, throughput, sample count/error rate theo nhóm; không gộp mọi 201 là ML success. Có length/concurrency/warm-up/rate-limit/config | Người 1 chốt response/invariants; làm sớm |
| **QA-04 · P2** | Đo cold/warm, độ dài input và concurrency theo môi trường chung; chạy nhiều lượt; brief đo riêng | `latency.json` + report có phần cứng/network/model/config và lỗi. Routing p95 ≤3 giây hoặc FAIL rõ; không dùng duration dashboard làm HTTP end-to-end | QA-03; code/model/policy đã freeze |
| **QA-05 · P2** | Thiết kế và chạy moderator manual–assisted study với quyết định tham chiếu; cân bằng thứ tự và tránh học lại cùng case | Thời gian/ca, độ đúng/lỗi nghiêm trọng, workload, tỷ lệ sửa/bác AI; mô tả người tham gia/cỡ mẫu/hạn chế. Không tự đặt mức cải thiện thành yêu cầu của đề | Protocol làm ngay; chạy chờ cases/policy/người tham gia |
| **QA-06 · P1** | Tạo `evaluation/acceptance.csv` từ đầu; nhận evidence của 3 người, hoàn thiện sơ đồ/README/PLAN, clean install và package cuối | Mỗi FR/REQ/component/flow/assumption có test/run/report hoặc giới hạn; source/model/config/hash cùng phiên bản; không tính “có code” là PASS nghiệm thu | Làm matrix ngay; đóng sau các báo cáo |

**Việc đầu tiên:** QA-01, skeleton acceptance matrix và QA-03. Người 4 tổng hợp evidence, không tự làm lại nghiên cứu ML/LLM của Người 2/3. Sửa UI trong phạm vi lỗi được test phát hiện, không mở thêm feature mạng xã hội.

## 3. Những đầu vào phải chốt

| Đầu vào / quyết định | Chủ trì | Phải có trước | Khi chưa có |
| --- | --- | --- | --- |
| Dataset/splits/common protocol | Người 2 + đại diện nhóm/giảng viên | ML-03 và ML-04 | Vẫn viết validator/evaluator; chưa train/đánh giá ML thật |
| Policy/expected decisions | Người 3 + moderator/đại diện nhóm | LLM-04 và QA-05 | Không tự coi policy seed là policy chung |
| Môi trường/tải đo | Người 1 + 4 | QA-04 và campaign cuối | Chốt CPU/RAM/GPU/network, concurrency, warm-up, input length, rate limit và cách tính lỗi |
| Ngân sách/model LLM | Người 3 | Batch provider thật | Chạy mock/dry-run được; chưa gọi batch khi chưa chốt budget/quota |
| Hai người chấm, người phân xử, moderator tham gia | Người 3 lo chấm; Người 4 lo study | LLM-04/QA-05 | Chưa kết luận đạt semantic quality/user value |
| Ngoại lệ SQLite so với C7 PostgreSQL | Người 1 ghi nhận; đại diện nhóm chốt yêu cầu nghiệm thu | Chốt báo cáo kiến trúc | Mặc định giữ SQLite; chỉ mở BE-06 nếu cần PostgreSQL. Không tuyên bố đã có quyền DB riêng |
| Host/domain/chi phí/người vận hành | Người 1 | BE-05 | Không chặn nghiệm thu local; production đăng ký public vẫn tắt |

## 4. Thứ tự phối hợp

| Mốc | Công việc song song | Điều kiện bàn giao |
| --- | --- | --- |
| **M1 — Chuẩn bị** | Người 1 BE-01/invariants; Người 2 ML-01/02; Người 3 LLM-01/runner mock; Người 4 QA-01/03/acceptance | Owner/inputs/protocol rõ; harness và tool skeleton có thể review. Ghi đầu vào thiếu, không chờ thụ động |
| **M2 — Công cụ và model ứng viên** | Fault/race; evaluator + train; LLM instrumentation/pilot rubric; E2E và benchmark | Stack/runners chạy, model/prompt ứng viên có version; lỗi có ticket và chủ sửa |
| **M3 — Freeze và đo cuối** | ML-04, LLM-04, BE-04, QA-04/05; hai người chấm độc lập | Freeze code/model/threshold/prompt/policy/cases trước chạy; kết quả PASS/FAIL/NOT_RUN có evidence, không trộn các phiên bản |
| **M4 — Bàn giao** | QA-06, package/clean install; BE-05 chỉ khi có host | Bản nguồn/artifact/config khớp báo cáo; lỗi chặn đã xử lý hoặc giới hạn được chấp nhận |

Tổng ước lượng local **14–23 ngày công**, làm song song theo phụ thuộc. Không phải cam kết 14–23 ngày lịch; chưa gồm chờ dataset/policy, GPU, người tham gia hoặc deploy. Điều chỉnh sau M1; không chia đều theo số ticket.

## 5. Tiêu chí nghiệm thu và cách tính

| Nhóm yêu cầu | Cần chứng minh | Evidence chính / owner |
| --- | --- | --- |
| FR-01–09 / human oversight | Luồng đăng bài, sáu scores, routing, queue, brief, quyết định/lý do, appeal, truy vết và fallback có ca test thành công/lỗi/quyền. AI không tự quyết định cuối | Acceptance + E2E/integration / Người 1, 4 |
| REQ-01/02 — ML | Recall ≥85% và ML-review ≤30% đồng thời trên test chung; báo per-label/slices/FN, baseline–DistilBERT và hash | Predictions/metrics/comparison / Người 2 |
| REQ-03 — Brief | ≥90% phù hợp; không unsupported important claims trong tập nghiệm thu; availability và lỗi giữ riêng | Checks + human ratings/adjudication / Người 3, hai người chấm |
| REQ-04–06 — Quyền/reliability/audit | Ownership/RBAC/version đúng, không mất dữ liệu đã xác nhận, retry/dedupe/recovery/restore; giới hạn SQLite được ghi rõ | Fault/race/restore reports / Người 1 |
| REQ-07 — Hiệu năng | Routing p95 ≤3 giây trong môi trường/tải chung; report đủ lỗi/fallback/sample count, brief tách riêng | Latency/throughput/config / Người 4, hỗ trợ Người 1 |
| Giá trị cho moderator | Manual–assisted có thời gian/độ đúng/workload và hạn chế mẫu | Study protocol/results / Người 4 |
| C1–C9 / F01–F14 / assumptions | Topology/contract/sơ đồ khớp code; DistilBERT/C7 có trạng thái rõ; message `job_id`, snapshot, model loading/parity/rollback được kiểm chứng | Acceptance matrix + README / cả nhóm |
| Public nếu thực hiện | HTTPS/quyền/cookie, workflow thật, restart/backup/restore trên host đích | Production smoke/runbook / Người 1, 4 |

Trạng thái ticket: **TODO → DOING → REVIEW → DONE**, hoặc **WAITING_INPUT** kèm đầu vào/chủ cung cấp. Trạng thái phép đo: **PASS / FAIL / NOT_RUN**, có commit/run/scope. Tool có thể DONE trong khi chỉ tiêu chất lượng vẫn FAIL; không quy đổi test pass rate thành phần trăm chất lượng hệ thống.

## 6. Bằng chứng và quy tắc bàn giao

- Mỗi run dùng `logs/evaluation/<run_id>/` (bị bỏ qua Git): lưu ngày, commit/dirty state, dependencies/hardware, config và data/model/threshold/policy/prompt hashes; predictions, metrics, brief checks/ratings, latency, fault/race/restore, study và JUnit/Playwright reports. Không đưa key/cookie/DB hoặc dữ liệu cá nhân không cần thiết vào báo cáo chia sẻ.
- Giữ **README + PLAN** là hai tài liệu hướng dẫn chính. Case/protocol/rubric/acceptance là assets có cấu trúc trong `evaluation/` theo các ticket đề xuất, không tạo thêm nhiều bản kế hoạch/audit lặp nhau. Snapshot audit cũ có trong Git tại `f228a73`.
- Khi benchmark/fault/restore, dùng stack/DB/queue riêng; không ghi đè `artifacts/current`, splits hoặc DB ứng dụng. Chỉ gọi LLM thật trong run được cấu hình budget; CI không dùng key thật.
- PR theo ticket, có phạm vi/code path và lệnh kiểm chứng. Gợi ý nhánh: `work/backend-reliability`, `work/ml-evaluation`, `work/llm-evaluation`, `work/qa-acceptance`, tạo từ bản base chung mới nhất của nhóm; chưa tự tạo các nhánh này.
- Khi cùng sửa `jobs.py`, `schemas.py`, Compose hoặc manifest, thống nhất contract trước và review chéo Người 1/2/3 theo component. Lỗi quay về owner sửa; người viết test xác nhận hồi quy.
- Sau khi sửa source/model/prompt/policy, chạy lại phần ảnh hưởng và ghi version; không giữ số của bản cũ như kết quả mới. Đóng ticket bằng commit/run/report link, cập nhật kết quả ngắn trong README và tiến độ trong PLAN.

## 7. Checklist tuần làm việc đầu tiên

- [ ] **Người 1:** stack test BE-01 chạy được, fault/race invariants đã review; quyết định ngoại lệ SQLite được ghi nhận.
- [ ] **Người 2:** nguồn/splits/protocol có người xác nhận hoặc người cung cấp cụ thể; evaluator ML-02 có thể chạy trên fixtures và baseline.
- [ ] **Người 3:** policy/rubric/cases bản nháp, lịch hai người chấm và budget đề xuất; runner mock lưu cả lỗi/thành công.
- [ ] **Người 4:** CI cho tests/build hiện có, acceptance skeleton và benchmark đã sửa phân nhóm kết quả.
- [ ] **Cả nhóm:** review chéo đầu ra M1, cập nhật blockers/chủ xử lý và lịch M2; không coi thiếu dữ liệu là lý do dừng mọi phần việc.
