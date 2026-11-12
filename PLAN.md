# Kế hoạch hoàn thiện SafeSpace

Cập nhật: **12/11/2026**. Repo `D:\Workspace\Safe-Space`, nhánh `kmt`. Snapshot audit nền tại HEAD `ba6208e` được lưu ở [READINESS_REVIEW.md](READINESS_REVIEW.md); trạng thái sau sửa code nằm ở bảng dưới và [VALIDATION.md](VALIDATION.md). Kế hoạch này thay bản ngày 30/10/2026. [EVALUATION_PLAN.md](EVALUATION_PLAN.md) là thiết kế đánh giá và snapshot cũ ngày 06/11, không dùng làm trạng thái hiện tại.

## Trạng thái phần code sau triển khai ngày 12/11/2026

Các bảng A–G phía dưới giữ mô tả phạm vi và gate nghiệm thu. Trạng thái triển khai mới nhất được cập nhật riêng ở đây; có code/test không có nghĩa đã đạt các chỉ tiêu chất lượng thực nghiệm.

| Phần phát triển | Trạng thái hiện tại |
| --- | --- |
| A01–A04 | Đã triển khai strict ML contract/version, truy cập comment cũ + ownership, brief nonblank/evidence và UI retry giữ idempotency key |
| A05 + phần release C06 | Đã có checksum/fingerprint, cache manifest theo process, ML startup inference, kiểm tra dependency được khai báo và công cụ prepare/verify release. Quy trình rollback đã mô tả; chưa chạy chiến dịch rollback runtime toàn stack |
| B01–B03 | Đã có context report/appeal, pin provider/model/prompt, API/UI lịch sử brief và unavailable state; giữ lịch sử legacy, không giả gán prompt cũ |
| Phần triển khai B04 | Giữ semantics hiện tại: admin được review; assigned_to là người mở gần nhất, không độc quyền. CAS/version vẫn quyết định request được ghi |
| B05 | API/UI phân trang mine/queue/audit/notifications, tìm/lọc queue/mine/audit; API decisions lọc actor/action/reason/policy version |
| Phần phát triển C03/C04 | Training có seed/learning-rate/provenance, kiểm tra input trước train và checkpoint selection trên validation; **chưa train/tune DistilBERT thật** vì chưa có CSV/splits chung |
| Phần triển khai E04 | Thêm revision 003 cho index, không sửa revision lịch sử; công cụ backup/restore SQLite chống ghi đè. Upgrade 002 → 003 và round-trip restore được kiểm tra |
| E07 | Không đổi sang PostgreSQL; tách role DB vẫn ngoài phạm vi exception SQLite đã chọn |
| F04/F05 | README/quy trình deploy/release/backup được cập nhật; công cụ đóng gói có tùy chọn kèm model đã verify và SHA-256 |
| Phần triển khai G | Có Compose production độc lập, Caddy HTTPS, Secure cookies/origins, DB volume sạch, chỉ worker nhận Gemini key, Redis rate limit, ops endpoint và CLI cấp tài khoản/đổi mật khẩu. Chưa triển khai host/domain thật; chưa có email/reset password tự phục vụ, đăng ký public bị tắt |

Kiểm thử hồi quy đi kèm thay đổi nằm trong `tests/test_product_hardening.py`, `tests/test_gemini.py` và `frontend/e2e/product.spec.ts`. Kết quả chạy cụ thể ở [VALIDATION.md](VALIDATION.md); hướng dẫn vận hành ở [DEPLOYMENT.md](DEPLOYMENT.md). Các evaluator, benchmark campaign, human ratings và user study thuộc nhóm đánh giá vẫn chưa thực hiện trong đợt code này.

## Tách công việc phát triển và công việc đánh giá

Hai bảng dưới đây là cách phân công lại các ticket A–G; không tạo thêm phạm vi công việc. Một ticket có cả sửa sản phẩm và kiểm chứng được tách theo đầu ra. **Script đánh giá và test tự động vẫn là code, nhưng thuộc nhóm đánh giá vì không cung cấp chức năng cho người dùng.**

### Nhóm 1 — Code chức năng, phát triển model và vận hành

Đầu ra là ứng dụng/model chạy đúng, xử lý đủ nghiệp vụ và có thể cài đặt, vận hành. Code chính nằm ở `backend/`, `frontend/`, `ml_service/`, `training/`, `migrations/` và cấu hình khởi chạy/deploy.

| Hạng mục cần hoàn thiện | Ticket gốc | Đầu ra của nhóm phát triển |
| --- | --- | --- |
| Kiểm tra response ML và nội dung brief | A01, A03 | Chặn sai version/scores và brief rỗng; xử lý lỗi đúng luồng |
| Comment cũ, appeal và gửi lại khi mất mạng | A02, A04 | Phân trang/chi tiết có kiểm tra ownership; giữ idempotency key qua retry |
| Context, metadata và lịch sử brief | B01–B03 | Appeal đủ lý do/quyết định tham chiếu; đúng provider/model/prompt; xem được lịch sử và trạng thái unavailable |
| Luồng xử lý và màn hình quản trị | Phần triển khai B04, B05 | Chốt/sửa semantics quyền admin, assignment và chuyển trạng thái; phân trang/lọc queue, audit, notification |
| Huấn luyện và cấu hình model dùng trong sản phẩm | Phần phát triển C03, C04 | Fine-tune DistilBERT; chọn checkpoint/hyperparameter/threshold trên validation, đóng băng trước đánh giá cuối |
| Tích hợp và phát hành model | A05, phần triển khai C06 | Bundle/manifest đồng bộ, kiểm tra startup, checksum và cơ chế rollback |
| Migration, khôi phục và quyền DB | Phần triển khai E04, E07 nếu áp dụng | Bổ sung/sửa migration, công cụ backup/restore; cấu hình role nếu chọn PostgreSQL. Giữ ngoại lệ SQLite hiện tại |
| Cài đặt, tài liệu và triển khai web | F04, phần đóng gói F05, phần triển khai G | README/sơ đồ khớp code; source và artifacts bàn giao được; production config, HTTPS, secrets, monitoring và backup |

**Huấn luyện/cải thiện model là phát triển ML**, không phải phép đo chất lượng. Kết quả của model sau huấn luyện phải được kiểm tra riêng ở nhóm 2. Các lỗi được phát hiện khi fault/load test cũng quay về nhóm 1 để sửa.

### Nhóm 2 — Kiểm thử, đo chất lượng và bằng chứng nghiệm thu

Đầu ra là test, công cụ đo, dữ liệu đánh giá và báo cáo chứng minh sản phẩm đáp ứng yêu cầu. Code nằm ở `tests/`, `frontend/e2e/`, các script đánh giá/benchmark và CI; case set/rubric/báo cáo theo các đường dẫn đề xuất ở từng mốc bên dưới. Không mặc định toàn bộ `scripts/` là đánh giá: script cài đặt/vận hành thuộc nhóm 1.

| Hạng mục cần thực hiện | Ticket gốc | Bằng chứng cần có |
| --- | --- | --- |
| Test chức năng, quyền và workflow | Regression A01–A05/B01–B05, phần test B04, B06 | Đúng hành vi ở nhánh thành công/lỗi; ownership, appeal, lịch sử và audit; không có AI tự quyết định moderation |
| Chuẩn bị dữ liệu/protocol | C01 | Dataset/splits có hash, kiểm tra trùng/leakage/nhãn, coverage và quy tắc đánh giá được chốt |
| Đo chất lượng ML | C02, phần so sánh C03/C04, C05 | So sánh baseline–DistilBERT cùng protocol; recall, review rate, P/R/F1, FPR, FN và lát cắt khó; test giữ riêng khi tune |
| Kiểm tra bundle và khả năng tái hiện | Phần kiểm chứng C06 | Clean-environment load, kết quả offline–HTTP khớp, lineage và rollback có bằng chứng |
| Đánh giá Gemini Moderator Brief | D01–D04 | Bộ case/rubric, script gọi thật, checks tự động và hai người chấm; tỷ lệ phù hợp, thiếu căn cứ, availability, latency và chi phí |
| Kiểm thử lỗi, đồng thời và phục hồi | E01–E04, phần kiểm chứng E07 | Stack test riêng; fault injection, race/rollback, migration/restore; kiểm chứng quyền DB nếu dùng PostgreSQL |
| Đo hiệu năng hệ thống | E05–E06 | Benchmark đúng submit → routing đã commit; p50/p95/p99, throughput, error rate; phân biệt fallback và ML thành công |
| Đánh giá lợi ích cho moderator | F01 | So sánh manual–assisted: thời gian, độ đúng, workload và tỷ lệ sửa/bác đề xuất AI |
| Tự động hóa và báo cáo nghiệm thu | F02–F03, phần kiểm chứng F05/G | CI, E2E theo mode, clean-install/HTTPS smoke; mapping FR/REQ với PASS/FAIL/NOT_RUN và kết quả thô có version |

Đánh giá tự động bao gồm regression/API/E2E, metrics ML, checks brief, fault/race/restore và benchmark. Đánh giá ý nghĩa brief và giá trị sử dụng vẫn cần người chấm/người tham gia; schema pass hoặc CI xanh chưa thay thế được hai phần này.

### Thứ tự phối hợp hai nhóm

1. Nhóm phát triển sửa A01–A03 trước; mỗi sửa đổi kèm regression tương ứng ở nhóm đánh giá.
2. Trong lúc hoàn thiện A04–A05/B, nhóm đánh giá chuẩn bị dataset/protocol, case/rubric, test stack và evaluator. Phần huấn luyện ML bắt đầu khi dữ liệu/protocol đã chốt.
3. Chạy test tích hợp và đánh giá thử để tìm lỗi; sửa ứng dụng/model rồi chạy lại phần bị ảnh hưởng. Chỉ tune model/threshold bằng train/validation.
4. Khi phiên bản code/model/policy đã chốt, chạy đánh giá cuối ML, LLM, reliability, hiệu năng và user study; tổng hợp tiêu chí đạt/chưa đạt. Triển khai public theo G sau nghiệm thu local.

## Mục tiêu và thứ tự ưu tiên

Hoàn thành bài tập theo FR-01–FR-09, REQ-01–REQ-07, assumptions và tiêu chí giá trị người dùng. Ưu tiên tính đúng của workflow, bằng chứng chất lượng và khả năng tái hiện; triển khai domain là bước tiếp theo.

- **P0:** sửa lỗi có thể áp dự đoán sai phiên bản, chấp nhận brief rỗng, hoặc làm tác giả không truy cập được nội dung cần appeal.
- **P1:** hoàn thiện các nhánh nghiệp vụ, context/provenance, recovery và bộ dữ liệu/protocol để đánh giá hợp lệ.
- **P2:** đo, cải thiện và báo cáo chất lượng ML/LLM/hiệu năng/giá trị người dùng theo cùng điều kiện nghiệm thu.
- **P3:** chuẩn bị vận hành public và bảo trì sau khi có kết quả nghiệm thu local.

Các bảng chi tiết mô tả yêu cầu hoàn tất của từng mốc; đối chiếu bảng trạng thái đầu tài liệu để biết phần code đã triển khai. Những file evaluator/rubric chưa có trong repo vẫn là **đề xuất**, không phải sản phẩm đánh giá đã hoàn tất.

## Những việc đã có và không cần làm lại

- [x] Baseline tự huấn luyện dạng TF-IDF word/char + Logistic Regression có bundle, sáu scores, manifest và thresholds.
- [x] Baseline chạy được trong `.venv` và container với dependency đã khóa.
- [x] Gemini thật qua adapter, key qua header, một lần gọi mỗi job attempt, kiểm tra response hoàn chỉnh; không fallback ngầm sang demo.
- [x] API, ML riêng, Redis, Celery, dispatcher/outbox và SQLite local đang chạy.
- [x] Có các luồng publish/hold, report, human decision, appeal, policy version, audit và notification.
- [x] Có 27 unit/API/adapter/synthetic-training tests; chạy lại ngày 12/11 qua toàn bộ. Frontend build qua.
- [x] Có smoke test thật ngày 06/11: ML → case → Redis/Celery → Gemini READY. Đây là bằng chứng tích hợp, không phải bằng chứng đạt chất lượng.

Không còn cần xin lại API key, cài lại toàn bộ môi trường hoặc kết nối lại Gemini từ đầu. Các phần code cải tiến vẫn cần commit để clone nhánh remote tái hiện được working tree.

## Các đầu vào phải chốt ngay

| Đầu vào | Hiện tại | Việc cần chốt | Phụ trách đề xuất |
| --- | --- | --- | --- |
| Common dataset/split protocol | Không có CSV trong workspace; manifest có hash nhưng chưa tái xác minh | Nguồn, ID/hash train/validation/test, cách xử lý duplicate/-1/overlength/language và tập test cuối | ML/Data + đại diện nhóm |
| Common moderation policy | DB đang dùng policy trùng seed | Policy, clause IDs, ngoại lệ, expected decisions và version dùng chung do giảng viên/hai nhóm xác nhận | LLM/Policy + moderator |
| C3/C8 DistilBERT | Có code train, chưa có bundle/so sánh | Hoàn thành phương án trong PDF; mọi thay đổi giải pháp cần cập nhật đặc tả được chấp nhận | ML/Data |
| Ngoại lệ SQLite | Đã được người dùng chọn cho môi trường hiện tại | Giữ và ghi rõ ngoại lệ C7, hoặc dùng PostgreSQL khi cần chứng minh đúng topology/quyền DB trong PDF | Backend + đại diện nhóm |
| Người chấm và moderator | Chưa có hồ sơ đánh giá | Hai người chấm brief; người tham gia so sánh manual/assisted; tiêu chí xử lý bất đồng | LLM/Policy + QA |
| Môi trường đo | Có localhost nhưng chưa có protocol tải | CPU/RAM, region/network, model, concurrency, warm-up, độ dài input, rate limit, ngân sách API | QA/Performance |

Không tự thay protocol giảng viên bằng random split của `training/split.py`. Không sửa ngưỡng theo test hiện tại rồi công bố lại chính tập đó là đánh giá độc lập. Nếu kết quả test đã được dùng để phát triển tiếp, phải ghi nhận và chốt cách đánh giá cuối với giảng viên.

## Mốc A Sửa lỗi tính đúng và quyền truy cập nội dung

Ưu tiên thực hiện trước khi chạy đánh giá lớn. Tham chiếu G01–G04 trong báo cáo.

| ID | Ưu tiên | Công việc và mã liên quan | Điều kiện hoàn tất |
| --- | --- | --- | --- |
| A01 | P0 | Response model nghiêm ngặt ở `backend/schemas.py`, dùng trong `services.analyze`; đối chiếu content/model/mode và inference timing | Reject missing/wrong version, boolean/NaN/Infinity/out-of-range/missing labels; retry giới hạn rồi UNANALYZED + case; response sai version không publish |
| A02 | P0 | Phân trang/filter `comments/mine`, endpoint chi tiết theo ownership, điều hướng từ notification; UI không phụ thuộc 100 bản ghi gần nhất | Tác giả có hơn 100 comment vẫn tìm, xem trạng thái và appeal comment HIDDEN cũ; user khác không đọc được nội dung private |
| A03 | P0 | Ràng buộc trường text brief có nội dung trong `schemas.py`; xác định yêu cầu evidence theo kiểu nhận định | Whitespace/empty summary hoặc assessment bị từ chối; quote/clause checks giữ nguyên; bình luận không vi phạm không bị buộc gắn một clause sai |
| A04 | P1 | Giữ idempotency key cho một lần gửi comment ở `frontend/src/main.tsx` qua network retry | Server đã commit nhưng response mất, người dùng retry vẫn chỉ có một comment/prediction/audit submission |
| A05 | P1 | Nạp manifest/release đồng bộ khi khởi động thay vì đọc lại trên từng comment; startup inference smoke và kiểm tra checksum/dependency | Artifact hỏng hoặc API–ML mismatch không phục vụ routing như thành công; rollback về bundle cũ có kiểm tra |

**Gate A:** A01–A03 qua regression; không còn lỗi P0 đã biết. Các probe audit phải được chuyển thành regression tests có assertion hành vi đúng sau khi sửa. Không biến test “chấp nhận lỗi hiện tại” thành acceptance test.

## Mốc B Hoàn thiện nghiệp vụ và truy vết

| ID | Ưu tiên | Công việc | Điều kiện hoàn tất |
| --- | --- | --- | --- |
| B01 | P1 | Context builder cho review/report/appeal: reason, decision tham chiếu, dữ liệu tối thiểu cần thiết và version | Snapshot appeal chứa lý do và quyết định liên quan; xác định rõ đây là dữ liệu chưa xác minh; không thêm email/tên tác giả không cần thiết |
| B02 | P1 | Pin provider/model/prompt config cho job, xử lý job backlog khi đổi provider và ghi actual provider | Job metadata phản ánh đúng lời gọi thực tế kể cả sau redeploy; request/job lặp không tạo kết quả có hiệu lực trùng |
| B03 | P1 | History brief theo case/context với quyền moderator; UI policy-unavailable/brief-unavailable thay spinner vô hạn | Brief cũ tra cứu được và có nhãn hết hiệu lực; thiếu policy không chặn manual review và không hiện đang chạy mãi |
| B04 | P1 | Hoàn chỉnh state transition tests và semantics assignment/admin | APPROVE/HIDE/MORE_REVIEW/UPHELD/OVERTURNED, sai action, stale/closed case, appeal lặp/ownership và lý do được kiểm tra; quyền admin và assigned_to có đặc tả |
| B05 | P1 | Pagination cho queue/audit/notifications; lọc priority/status và tra cứu decision theo actor/reason/version | Không bị giới hạn cứng làm mất đường tiếp cận dữ liệu; case có thể xử lý và lịch sử dựng lại được |
| B06 | P1 | Smoke/regression quyền và lịch sử | Mọi decision có actor có quyền, reason và content/model/threshold/policy versions; không có AI tự ghi decision/visibility |

**Gate B:** FR-01–FR-09 có danh sách acceptance cases và mapping test. Những nhánh chưa chạy phải đánh dấu NOT_RUN; không dùng tên test làm bằng chứng nếu assertion chưa kiểm tra đủ hành vi.

## Mốc C Dữ liệu, baseline và giải pháp ML đã chọn

Khởi động thu thập dữ liệu ngay, có thể song song Mốc A/B. Đánh giá cuối cần source ổn định, protocol và policy đã chốt.

| ID | Ưu tiên | Công việc | Sản phẩm và điều kiện hoàn tất |
| --- | --- | --- | --- |
| C01 | P1 | Viết data protocol và validator: schema, nhãn 0/1, duplicate/overlap, support nhãn hiếm, hash/seed, coverage/exclusions | `docs/data_protocol.md` và báo cáo kiểm tra split; cùng dataset/splits giữa các phương án và hai nhóm |
| C02 | P1 | Evaluator độc lập nạp bundle đã chọn, không train hoặc tune lại: đề xuất `scripts/evaluate_model.py` | Metrics + predictions từng mẫu; hash/model/threshold/config được lưu; kết quả tái tính khớp trong dung sai đã chốt |
| C03 | P1 | Fine-tune DistilBERT theo bản kiến trúc, chọn hyperparameter/checkpoint trên validation | Bundle model/tokenizer và experiment config; so sánh với baseline trên cùng protocol; không dùng checkpoint toxicity sẵn có thay tự fine-tune |
| C04 | P2 | Chọn thresholds trên validation, xét đồng thời recall >=85% và ML-review <=30%; phân tích trade-off | Bảng validation, đường trade-off và test giữ riêng; không tự nâng ngưỡng để giảm queue mà bỏ qua FN |
| C05 | P2 | Phân tích từng nhãn và lát cắt khó: quote, negation, identity trung tính, obfuscation, sarcasm, ngắn/dài | P/R/F1/support/FN theo nhãn, any-toxic recall, FPR; tập ca FP/FN và phân tích high-risk; không chỉ điểm tổng hợp |
| C06 | P1 | Model release và tái hiện: weights hash, labels/order, thresholds, dữ liệu, dependency, train command/seed/hardware/code revision | Manifest có lineage, clean-environment load/inference, parity offline–HTTP và thử rollback; không trộn file của hai bundle |

**Gate C:** có báo cáo baseline–DistilBERT, metrics và dự đoán từng mẫu có thể kiểm tra lại. Đạt mục tiêu khi recall any-toxic >=85% và review <=30% trên cùng test chung; nếu chưa đạt thì ghi FAIL rõ cùng phân tích, không đánh dấu hoàn tất mục tiêu chất lượng. Không tự đặt thêm mốc F1 hoặc recall nhãn hiếm không có trong đề.

Mục tiêu hiện tại còn thiếu: recall test của bundle đang lưu là 83,97%; severe_toxic/threat/identity_hate có recall 71,24%/58,70%/61,03%, FN 44/19/53. Đây là số đọc từ manifest, chưa tái tính trên CSV.

## Mốc D Đánh giá Moderator Brief thật

| ID | Ưu tiên | Công việc | Sản phẩm và điều kiện hoàn tất |
| --- | --- | --- | --- |
| D01 | P1 | Chốt rubric và case set cùng policy/version: direct abuse, threat, safe-but-reported, quotation, identity trung tính, ML failure, appeal và injection | `evaluation/brief_cases.*`, `evaluation/brief_rubric.md`; evidence/clause/action tham chiếu hoặc tập action chấp nhận được |
| D02 | P2 | Batch evaluator gọi provider thật có ngân sách đã chốt, lưu mọi lần lỗi/thành công | Đề xuất `scripts/evaluate_briefs.py`; lưu raw result trong vùng dữ liệu đánh giá, checks schema/quote/clause, model/prompt/config/version và trạng thái job |
| D03 | P2 | Hai người chấm độc lập, xử lý bất đồng theo rubric | Tỷ lệ phù hợp, unsupported important claims, phân loại lỗi, agreement và adjudication; không lấy schema pass hoặc LLM judge chưa hiệu chuẩn thay người chấm |
| D04 | P2 | Đo availability, queue wait/processing/total latency, retry và token/chi phí | Báo cáo cả provider fail, schema fail, stale và retry; chốt mẫu số trước khi chạy, không loại âm thầm ca thất bại |

Điểm khởi đầu có thể dùng 100–200 case theo nhiều nhóm tình huống, điều chỉnh theo protocol/ngân sách và độ tin cậy cần báo cáo. Cỡ mẫu này là gợi ý thực nghiệm, không phải yêu cầu chính thức hoặc bảo đảm đạt mục tiêu.

**Gate D:** >=90% brief được người chấm xác nhận phù hợp theo định nghĩa đã chốt, không có khẳng định quan trọng thiếu căn cứ trong tập nghiệm thu; công bố các lỗi/giới hạn và availability riêng. Một brief READY hoặc một quote đúng không đủ xác nhận gate.

## Mốc E Reliability, concurrency và hiệu năng

| ID | Ưu tiên | Công việc | Điều kiện hoàn tất |
| --- | --- | --- | --- |
| E01 | P1 | Tách integration fixtures/env khỏi `tests/conftest.py` vốn đang ép SQLite/demo; dựng stack test riêng với LLM HTTP mock | Chạy đúng API–ML HTTP–DB–Redis–Celery; không dùng DB ứng dụng để test crash/load; không gọi API trả phí trong CI |
| E02 | P1 | Fault matrix: ML down/slow/schema sai; policy thiếu; Redis down/restart; worker chết sau claim; LLM 429/503/timeout/JSON sai; DB lỗi trước/sau commit | Comment đã xác nhận lưu không mất; không tự publish khi chưa phân tích; moderator vẫn xử lý khi brief lỗi; job retry/lease/dedupe hồi phục hữu hạn |
| E03 | P1 | Barrier tests cho transaction đồng thời: decision–decision, policy–decision, report–decision; transaction rollback | Một winner đúng version, request cũ 409; decision/status/audit/notification nhất quán; không chỉ hai request tuần tự |
| E04 | P1 | Migration fresh + upgrade DB revision lịch sử; backup/restore và model rollback vào môi trường riêng | Restore giữ comments/cases/decisions/appeals/audit; startup workflow sau restore qua; thêm revision mới thay việc sửa lịch sử tùy tiện |
| E05 | P2 | Sửa benchmark đo toàn submit → routing đã commit; phân nhóm thành công ML/fallback/pending/4xx/429/5xx/transport | Không lấy p95 thấp do UNANALYZED làm kết luận ML nhanh; có p50/p95/p99, throughput, sample count và error rate |
| E06 | P2 | Đo cold/warm, độ dài và concurrency theo môi trường chung; ghi rate limit và phần cứng | Routing p95 <=3 giây ở tải đã chốt; brief đo riêng; báo kết quả nhiều lượt và mọi cấu hình khác điều kiện chung |
| E07 | P1 | Nếu dùng PostgreSQL để nghiệm thu topology: tách migration owner, API runtime và worker role; kiểm tra grants | Worker chỉ có quyền cần cho job/context, không sửa comments/decisions; tests chạy PostgreSQL thật |

Với exception SQLite, E07 không phải lệnh tự đổi DB: phải ghi giới hạn về DB role và quy mô, và thống nhất acceptance của exception. Không tuyên bố SQLite đã chứng minh điều kiện quyền worker bằng role PostgreSQL.

Không quy định một concurrency/cỡ mẫu tùy ý là chuẩn đề bài. Có thể bắt đầu smoke ở concurrency 1, rồi 5/10 nếu phù hợp phần cứng, tăng số mẫu và công bố rõ. Rate limit hiện tại 40 POST/phút/IP/endpoint cần cấu hình môi trường đo có kiểm soát để phân biệt 429 với lỗi hệ thống.

**Gate E:** fault/race/restore campaign có kết quả theo từng invariant; latency có phép đo đúng phạm vi. Mọi FAIL/NOT_RUN được giữ nguyên trong báo cáo.

## Mốc F Giá trị sử dụng và bàn giao nghiệm thu

| ID | Ưu tiên | Công việc | Điều kiện hoàn tất |
| --- | --- | --- | --- |
| F01 | P2 | Thí nghiệm moderator manual vs assisted, case có quyết định tham chiếu; cân bằng thứ tự và tránh học lại cùng case | Thời gian/ca, độ đúng và lỗi nghiêm trọng, review workload, tỉ lệ sửa/bác AI; mô tả người tham gia và hạn chế mẫu |
| F02 | P1 | CI pytest + frontend build + E2E mock/demo riêng; tách E2E real-provider tùy chọn | Một clean checkout chạy được bằng hướng dẫn; CI không dùng key thật; test hiện chỉ assert template demo được điều chỉnh theo từng mode |
| F03 | P1 | Xuất báo cáo acceptance và hồ sơ thực nghiệm | Mỗi FR/REQ gắn test/metric/report; PASS/FAIL/NOT_RUN/BLOCKED có phạm vi, không chỉ checklist có code |
| F04 | P1 | Đồng bộ README/PLAN/sơ đồ với Gemini, SQLite exception hoặc PostgreSQL, message contract job_id và release loading | Không còn hướng dẫn setup đã làm xong nằm trong danh sách việc chưa làm; topology/code/tài liệu khớp |
| F05 | P1 | Commit source/config/tests/docs, bàn giao artifacts/dataset protocol riêng có hash; kiểm tra đóng gói không mang secrets | Clone remote và cài mới tái hiện được bản nghiệm thu; script package source hiện loại artifacts nên cần gói model hoặc hướng dẫn tải riêng |

**Gate F:** có đủ bằng chứng chất lượng, hành vi và user value theo đề; có danh sách giới hạn được chấp nhận. Tài khoản giả lập và nội dung giả lập vẫn phù hợp phạm vi MVP; chưa cần biến thành mạng xã hội thật.

## Mốc G Triển khai public sau nghiệm thu local

Đây là nhánh kế hoạch phục vụ yêu cầu đưa lên web trước đó; không thay các gate C/D/E/F.

- [ ] Chốt hosting/domain/ngân sách và topology triển khai; với SQLite cần ổ đĩa bền vững và một host phù hợp; nếu nhiều service/máy tách biệt thì đánh giá PostgreSQL.
- [ ] Tạo Compose/config production riêng. `compose.sqlite.yml` đang cố định development, localhost origins và cookie không Secure; chỉ sửa `.env` chưa thay các override này.
- [ ] HTTPS, cookie Secure, allowed origins đúng domain, proxy `/api`, tài khoản admin riêng và quản lý secrets chỉ ở server/worker.
- [ ] Không đưa DB có mật khẩu demo đã công bố lên Internet; dùng DB production sạch hoặc thay/khóa các tài khoản demo theo quy trình có kiểm tra.
- [ ] Giới hạn chi phí/quota Gemini, log không chứa secrets, monitoring lỗi/queue/backlog, shared rate limit khi scale, backup/restore và rollback deploy.
- [ ] Nếu mở đăng ký công khai: chốt reset password/xác minh email, chống report lạm dụng và các vận hành cần thiết cho đối tượng người dùng thực tế.
- [ ] Acceptance trên HTTPS: login/logout, submit/routing, Gemini brief, decision/appeal, restart/deploy không mất dữ liệu, không truy cập trái quyền.

## Lịch triển khai đề xuất và phân công

Ước lượng dưới đây là **ngày công kỹ thuật**, chưa phải lịch cam kết; không gồm chờ protocol/dataset, thời gian GPU và thu thập đánh giá người dùng.

| Chặng | Trọng tâm | Phụ thuộc | Ước lượng khởi đầu |
| --- | --- | --- | --- |
| 1 | Chốt đầu vào, A01–A03 và regression | Repo hiện tại | 2–3 ngày công |
| 2 | A04–A05 và B; chuẩn bị C/D/E datasets, fixtures | Có policy/protocol; làm song song chặng 1 được một phần | 3–5 ngày công |
| 3 | C baseline–DistilBERT + evaluator; D brief/rubric/ratings | Dữ liệu/model/người chấm | ML 3–6, LLM 2–4 ngày công; có thể song song |
| 4 | E fault/race/restore/performance và F01 user study | Workflow ổn định, model/provider config chốt | Reliability/perf 3–5 ngày công; study theo lịch người tham gia |
| 5 | F02–F05 CI, báo cáo và clean-install handoff | Các bằng chứng trên | 1–2 ngày công; CI bắt đầu sớm |
| 6 | G public deploy | Chốt hosting và acceptance local | Lập ước lượng sau khi chọn hosting |

Bốn vai trò đề xuất cho nhóm: Backend/Integration, ML/Data, LLM/Policy, Frontend/QA. Hai người chấm brief có thể lấy từ các vai trò khác nhau nhưng cần độc lập khi chấm ban đầu. Cập nhật tiến độ bằng số ticket và gate đã có bằng chứng, không ước lượng “đã xong 90%” từ UI hoặc test pass.

## Hồ sơ kết quả cần lưu

Mỗi run có `run_id`, ngày, commit/working-tree snapshot, config, dependency versions, phần cứng và model/data/policy hashes. Dữ liệu thô riêng trong vùng đánh giá bỏ qua Git hoặc kho có quyền; repo giữ protocol, scripts và kết quả tổng hợp không chứa secrets/thông tin cá nhân không cần thiết.

- `docs/data_protocol.md`, common policy/version và acceptance cases.
- `ml_metrics.json`, `predictions.csv`, baseline–DistilBERT comparison, FP/FN slice report và experiment/model manifests.
- `brief_checks.jsonl`, rubric, human ratings/adjudication, availability/token/cost/latency.
- `fault_results.json`, concurrent transaction results, backup/restore/rollback evidence.
- `latency.json`, workload/user-study results, JUnit/Playwright reports và acceptance matrix.
- Source revision, clean-install guide, config mẫu và artifact hashes để bàn giao.

## Việc nên bắt đầu ngay

1. Chốt dataset/policy/protocol chung; cung cấp splits/checkpoint/log nếu nằm ở máy khác để tiếp tục train DistilBERT thật.
2. Bổ sung evaluator độc lập, so sánh baseline–DistilBERT và bộ case/rubric brief.
3. Dựng integration/fault/performance test environment và CI riêng; dùng regression mới làm nền, không coi là thay toàn bộ campaign.
4. Chạy thực nghiệm, chấm brief và user study, rồi tổng hợp acceptance.
5. Chọn host/domain/ngân sách; dùng cấu hình production đã có, kiểm tra HTTPS/backup/rollback trên môi trường đích trước khi mở sử dụng.
