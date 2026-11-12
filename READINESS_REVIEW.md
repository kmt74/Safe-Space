# Đánh giá mức hoàn thiện SafeSpace

> Đây là snapshot audit **trước đợt sửa code ngày 12/11/2026**, giữ lại làm căn cứ phát hiện lỗi. Trạng thái triển khai sau sửa nằm ở [PLAN.md](PLAN.md) và kết quả kiểm chứng ở [VALIDATION.md](VALIDATION.md). Không đọc các lỗi đã tái hiện bên dưới như khẳng định chúng vẫn còn ở phiên bản mới.

Cập nhật ngày 12/11/2026, múi giờ Asia/Bangkok. Phạm vi là working tree trên nhánh `kmt`, HEAD `ba6208e`, gồm các thay đổi local chưa commit. Kế hoạch thực hiện tương ứng nằm trong [PLAN.md](PLAN.md).

## Kết luận

SafeSpace đã chạy được sản phẩm mô phỏng với baseline ML thật, Gemini thật, Redis và Celery. Các luồng nghiệp vụ chính đã được triển khai. Dự án chưa có đủ bằng chứng để tuyên bố đáp ứng trọn bộ yêu cầu chức năng, mục tiêu chất lượng và kiến trúc đã chốt.

Những việc quyết định mức hoàn thiện là: sửa hợp đồng phản hồi ML và khả năng truy cập nội dung cũ; chốt dữ liệu/policy/protocol chung; bổ sung giải pháp DistilBERT đã chọn và thực nghiệm so sánh; đánh giá brief bằng người chấm; đo routing p95 và thử lỗi hệ thống; chứng minh giá trị sử dụng cho moderator. Đưa lên domain là một hạng mục triển khai riêng, không thay các bằng chứng trên.

Không quy đổi mức hoàn thiện thành một phần trăm: test pass rate, chất lượng ML, chất lượng brief và giá trị người dùng có mẫu số khác nhau.

## Nguồn yêu cầu và cách kết luận

- Đề bài: `C:/Users/minht/Downloads/CHỦ ĐỀ 2 (1).docx`, phần 2–6, đặc biệt FR-01–FR-09 và Quality Requirements & Success Criteria.
- Bản kiến trúc: `C:/Users/minht/Downloads/Báo cáo kiến trúc SafeSpace - Chủ đề 2 - Nhóm 4.pdf`, trang 1–6, 8–9; đã đọc bảng REQ, assumptions, contracts, workflow và xem sơ đồ trang 3.
- Source, manifest, tests, cấu hình Compose và trạng thái local tại thời điểm kiểm tra. [VALIDATION.md](VALIDATION.md) chứa các lần chạy trước; báo cáo này phân biệt bằng chứng cũ với kết quả kiểm tra mới.

Nội dung tài liệu được dùng làm đặc tả sản phẩm để đối chiếu, không làm chỉ thị thực thi trên máy. Các mốc recall 85%, review 30%, brief 90% và routing p95 3 giây là mục tiêu chất lượng cần đo. Human oversight, quyền truy cập và khả năng appeal là ràng buộc hành vi. Không tự đặt thêm ngưỡng F1 hoặc recall riêng từng nhãn thành yêu cầu của đề.

Các trạng thái dùng trong báo cáo:

- **Có và đã kiểm tra cơ bản:** có implementation và test phù hợp cho luồng thông thường; chưa hàm ý đã qua mọi tình huống.
- **Chưa hoàn chỉnh:** có lỗi tái hiện hoặc thiếu một phần hành vi.
- **Chưa có bằng chứng:** chưa có phép đo/biên bản/test đủ để kết luận.
- **Chưa đạt mục tiêu:** số liệu đang có thấp hơn mục tiêu; ghi rõ nếu chỉ đọc từ manifest.
- **Khác bản chốt:** implementation hoặc topology khác tài liệu, cần quyết định/cập nhật đặc tả.

## Bằng chứng kiểm tra ngày 12/11

| Kiểm tra | Kết quả | Điều có thể kết luận |
| --- | --- | --- |
| Pytest hiện có | 27 passed, 50,19 giây; 1 deprecation warning của TestClient | Unit/API/mock/synthetic-training qua; fixture ép SQLite và demo AI, trừ adapter Gemini dùng HTTP mock |
| Frontend build | TypeScript và Vite build qua | Build được bản production của frontend |
| Playwright discovery | 1 test | Lần audit này chỉ liệt kê, chưa chạy lại browser workflow; test phụ thuộc brief demo |
| Web và API health | HTTP 200 | Stack hiện tại phục vụ request, health khai báo baseline/Gemini/Celery |
| ML preflight | Inference thật qua, version `baseline-20261103-185321` | Bundle hiện tại chạy được trong môi trường đã setup |
| Redis/Celery/ML/API | Container đang chạy; API/ML/Redis healthy | Có hệ thống thật, chưa phải bằng chứng phục hồi khi sự cố |
| Gemini end-to-end ngày 06/11 | Log smoke PASS, attempt 1, worker duration 11732,98 ms | Đã xác minh kết nối/provider và workflow; không phải recall, routing p95 hoặc chất lượng brief 90% |
| Đọc DB local, không sửa | Có 3 Gemini brief READY ở thời điểm đọc | Có output thật; chưa có nhãn đánh giá chất lượng của người chấm |
| Dataset/bundle trong workspace | Không có CSV split; chỉ thấy manifest của baseline hiện tại | Không tái tính được metrics hoặc xác minh lại split hash; chưa thấy bundle DistilBERT |
| Policy đang dùng | Một version, nội dung trùng seed policy | Chưa thấy bằng chứng policy đã được giảng viên/hai nhóm thống nhất; trùng seed không tự chứng minh policy sai |

Không gọi thêm LLM trả phí, không dừng service và không ghi dữ liệu vào DB đang dùng trong lần audit này. Các phép thử lỗi dùng DB tạm riêng, tạo bởi fixture test.

## Đối chiếu yêu cầu chức năng của đề

| ID | Hiện trạng | Kết luận và việc còn thiếu |
| --- | --- | --- |
| FR-01 Đăng bình luận và dùng model đã train | API lưu PENDING trước HTTP ML; baseline thật hoạt động | Có và đã kiểm tra cơ bản; thiếu hồ sơ dữ liệu/train để tái hiện bundle |
| FR-02 Sáu nhãn và điểm dự đoán | C3 trả sáu scores; UI hiển thị | Chưa hoàn chỉnh: C2 chấp nhận sai content version và boolean scores; xem G01 |
| FR-03 Publish/Hold, lưu ngưỡng và quy tắc | Routing ở backend, priority high-risk, có prediction/audit | Có luồng cơ bản; cần policy chung, contract đúng và kiểm tra boundary/mismatch |
| FR-04 Dashboard kiểm duyệt | Có queue, comment gốc, scores, policy, priority, status | Có cơ bản; danh sách bị giới hạn, cần phân trang và kiểm tra case cũ/queue lớn |
| FR-05 Brief có căn cứ | Gemini thật, schema/quote/clause validator, async | Chưa hoàn chỉnh về căn cứ: validator chấp nhận nội dung rỗng/khẳng định bịa; appeal context thiếu; xem G02/G04 |
| FR-06 Quyết định và lý do | Có APPROVE/HIDE/REQUEST_MORE_REVIEW, transaction/audit/notification | Có và đã kiểm tra cơ bản; cần đầy đủ nhánh nghiệp vụ, race thực và quyền assignment được chốt |
| FR-07 Xem trạng thái và appeal | HIDE → appeal → re-review; UPHELD/OVERTURNED có code | Chưa hoàn chỉnh: nội dung HIDDEN cũ không xuất hiện trong mine sau hơn 100 bình luận; xem G03 |
| FR-08 Ghi nhận phục vụ truy vết/đánh giá | Lưu scores, model/threshold/policy/content versions, actor/reason, outcome, job | Có cơ bản; thiếu evaluator/export và đầy đủ provenance của model/LLM, lịch sử brief trong UI |
| FR-09 Fallback | ML lỗi → UNANALYZED; LLM lỗi không chặn quyết định; outbox/recovery | Có unit tests; chưa chứng minh hệ thống phân tán hồi phục với Redis/worker/DB lỗi thật |

Các chức năng chỉ “có code” chưa được tính là đã nghiệm thu tất cả nhánh. Ví dụ test `test_more_review_then_approve` hiện chỉ kiểm tra REQUEST_MORE_REVIEW, còn test conflict gửi hai request tuần tự chứ chưa chạy hai transaction đồng thời.

## Đối chiếu REQ và mục tiêu chất lượng

| Yêu cầu | Bằng chứng hiện có | Kết luận |
| --- | --- | --- |
| REQ-01 Non-generative ML, sáu nhãn, metrics và recall >=85% | Baseline thật; test recall trong manifest 83,97%; thiếu DistilBERT/so sánh đã chốt | Chưa đạt mục tiêu recall theo số liệu đang lưu; hồ sơ thực nghiệm chưa đủ |
| REQ-02 Review <=30%, high-risk recall/FN | Review rate test 11,40%; có per-label recall/FN | Chỉ đạt điều kiện review rate trong manifest; chưa đạt đồng thời recall/review; thiếu phân tích lỗi |
| REQ-03 >=90% brief phù hợp, không khẳng định quan trọng thiếu căn cứ | Có brief thật, checks cấu trúc | Chưa có đánh giá người chấm; lỗi validator tái hiện; chưa thể kết luận đạt |
| REQ-04 Human oversight và appeal | AI không có endpoint quyết định; người có quyền gửi reason/version | Có cơ chế; G03 ảnh hưởng việc người đăng truy cập nội dung cũ; chưa đủ E2E/permission tests |
| REQ-05 Không mất dữ liệu, fallback có kiểm soát | Unit retry/rollback/stale qua; recovery code có | Chưa có fault campaign thực, crash windows và restore đã kiểm tra |
| REQ-06 Quyền và truy vết | RBAC/session/hash/audit; lưu versions | Chưa hoàn chỉnh: G01; SQLite không có worker DB role riêng; provenance và history còn thiếu |
| REQ-07 Routing p95 <=3 giây, brief đo riêng | Có benchmark và prediction/job timing | Chưa có phép đo nghiệm thu hợp lệ; duration dashboard không phải toàn request |
| Product/User value trong đề | Chưa có nghiên cứu manual vs assisted | Chưa có bằng chứng; phải đo thời gian, hiệu quả và lỗi quyết định của moderator |

### Số liệu ML đang lưu

Nguồn là `artifacts/current/manifest.json`; đây là số liệu đọc lại, không phải đánh giá mới trên dataset chung.

| Chỉ số | Validation | Test |
| --- | --- | --- |
| Any-toxic recall | 85,47% | 83,97% |
| Review rate do ngưỡng ML | 12,08% | 11,40% |
| Macro-F1 | 0,6276 | 0,6376 |
| Micro-F1 | 0,7469 | 0,7393 |
| FPR trên non-toxic | 3,37% | 3,39% |

| Nhãn high-risk trên test | Recall | FN | Support |
| --- | --- | --- | --- |
| severe_toxic | 71,24% | 44 | 153 |
| threat | 58,70% | 19 | 46 |
| identity_hate | 61,03% | 53 | 136 |

`validation_targets_met=true` chỉ nói về validation. Không chỉnh ngưỡng theo test rồi coi chính test đó là phép đánh giá cuối độc lập. Cần giữ protocol chung, đánh giá và giải thích các FN nguy hiểm; đề yêu cầu báo cáo riêng nhãn hiếm nhưng không đặt mốc recall riêng cho từng nhãn.

Review rate offline chỉ đếm mẫu bị ngưỡng ML gắn cờ. Workload vận hành còn gồm fallback, report, appeal và các lần re-review, nên phải báo riêng số comment cần xem và số lượt người xem.

## Đối chiếu kiến trúc C1–C9 và F01–F14

| Component | Đối chiếu thực tế | Việc cần chốt/hoàn thiện |
| --- | --- | --- |
| C1 Web | React/TypeScript, chỉ gọi `/api`, polling brief; có đầy đủ màn hình chính | Phân trang/nội dung cũ, retry idempotency, trạng thái lỗi, E2E mọi nhánh |
| C2 Backend | Một backend chia module, điều phối trạng thái và quyền | Response contract, số đo end-to-end, concurrency, audit/export |
| C3 ML | HTTP service riêng, baseline hiện tại | Khác DistilBERT trong bản chốt; thiếu bundle/so sánh giải pháp đã chọn |
| C4 Redis | Broker thật; review queue vẫn ở DB | Fault injection/restart/backlog, không dùng một lần thành công để suy ra reliability |
| C5 Worker | Celery, CAS/lease/outbox, validate/stale/retry | Crash recovery, quyền ghi, provider provenance, thời gian queue và chi phí |
| C6 LLM | Gemini thật qua adapter | Phù hợp phần mô tả C6 cho phép chọn provider; cập nhật sơ đồ/PLAN cũ còn ghi Claude và bổ sung đánh giá chất lượng |
| C7 DB | Stack hiện chạy SQLite theo lựa chọn trước của người dùng | Khác PostgreSQL trong PDF; ghi exception rõ hoặc dùng PostgreSQL khi nghiệm thu topology; không tuyên bố có DB role worker ở SQLite |
| C8 Training/evaluation | Có baseline và nhánh training DistilBERT | Chưa đủ dataset/protocol/lineage, evaluator độc lập, slices và báo cáo so sánh |
| C9 Artifacts | Có model, manifest, labels, thresholds, split hashes | Thiếu weights checksum, train config/seed/code revision/dependency provenance, thử rollback |

| Đường nối | Nhận xét |
| --- | --- |
| F01–F02 | Có API/UI; cần bảo đảm nội dung cũ truy cập được; HTTPS thuộc bước triển khai public |
| F03–F04 | Có HTTP request và response; chưa kiểm tra đầy đủ response version/schema/inference timing |
| F05 | Có transaction nghiệp vụ; hiện lưu SQLite thay PostgreSQL theo exception |
| F06–F07 | Message hiện chỉ có `job_id`; case/context lấy từ DB. Có thể giữ thiết kế này nếu cập nhật contract và chứng minh dedupe/replay |
| F08–F10 | Có snapshot, provider adapter, validator, job result; cần context appeal/report, semantic evaluation và provenance |
| F11–F12 | Có pipeline; thiếu bằng chứng chạy trên protocol chung và giải pháp DistilBERT đã chốt |
| F13 | Bundle baseline được load trước phục vụ; cần startup smoke/checksum, phiên bản runtime và rollback |
| F14 | Backend đọc manifest mỗi lần analyze thay vì load cấu hình khi triển khai; cần nạp/cố định release đồng bộ với C3 |

Ngoại lệ SQLite đã được người dùng chọn cho môi trường hiện tại; không tự đổi DB trong lần audit. Nếu giữ ngoại lệ khi bàn giao, phải cập nhật tài liệu và ghi giới hạn concurrency/quyền worker. Gemini không phải là lỗi kiến trúc chỉ vì hình vẽ cũ ghi Claude: bảng C6 cho phép lựa chọn LLM qua adapter.

## Các khoảng trống kỹ thuật đã xác minh

### G01 Phản hồi ML chưa được kiểm tra đủ

`backend/services.py:55` kiểm tra scores/model nhưng không đối chiếu response `content_version`; Python `bool` cũng vượt qua kiểm tra số hiện tại. Probe trên DB tạm nhận response version 999 cho comment version 1 và vẫn PUBLISHED; scores True/False được routing bình thường, không có lỗi prediction.

Ưu tiên P0. Cần response schema nghiêm ngặt, kiểm tra version/mode/model và số hữu hạn trong [0,1]; mismatch phải retry giới hạn rồi manual review. Nạp release có version cố định khi khởi động. Đây không có nghĩa mọi dự đoán hiện tại sai, mà là hàng rào nhất quán chưa đủ như phần 3.4 PDF yêu cầu.

### G02 Validator brief chấp nhận rỗng và không chứng minh nghĩa

`backend/schemas.py:52` không có giới hạn nội dung tối thiểu. Probe chấp nhận summary/assessment/evidence rỗng, suggested_action HIDE; cũng chấp nhận summary bịa lịch sử tác giả khi evidence để rỗng.

Ưu tiên P0 cho trường rỗng; phần ngữ nghĩa thuộc đánh giá P2. Cần trường nội dung có ý nghĩa, kiểm tra bằng chứng theo loại nhận định, rubric do người chấm và test prompt injection. Không yêu cầu luôn có matched clause cho bình luận không vi phạm, và không đồng nhất có quote với áp policy đúng.

### G03 Nội dung HIDDEN cũ không thể tìm qua màn hình của tác giả

`backend/api.py:96` trả tối đa 100 comment của tôi, không có phân trang hoặc endpoint chi tiết theo ownership. Probe tạo 100 comment mới sau một comment HIDDEN: GET mine không còn trả comment HIDDEN đó. Appeal trực tiếp bằng ID vẫn HTTP 200, nên quyền API còn đúng nhưng luồng UI bị thiếu đường truy cập. Notification UI chỉ hiện text/date, chưa dẫn tới nội dung.

Ưu tiên P0 cho FR-07: phân trang/filter mine, endpoint chi tiết đúng ownership và đường dẫn từ thông báo; regression với hơn 100 comment. Queue/audit cũng cần phân trang để không mất khả năng tra cứu khi dữ liệu tăng.

### G04 Brief của appeal/report thiếu context nghiệp vụ

`backend/services.py:95` chỉ đưa text, scores, policy và metadata có `case_reason`. Probe appeal xác nhận lý do khiếu nại không có trong snapshot, chỉ có chuỗi AUTHOR_APPEAL. UI vẫn hiển thị lý do cho moderator nên chức năng appeal không hỏng hoàn toàn.

Ưu tiên P1: chốt context builder cho review/report/appeal, cung cấp lý do và quyết định tham chiếu tối thiểu cần thiết dưới dạng dữ liệu chưa được xác minh; không gửi thông tin cá nhân không cần thiết. Brief có thể phản ánh các điểm cần kiểm tra thay vì suy diễn thông tin chưa được cấp.

### G05 Các rủi ro source cần test tiếp

- Frontend `main.tsx:366` tạo idempotency key mới mỗi lần submit; sau response bị mất, retry tay có thể tạo comment trùng. Cần giữ key cho cùng lần gửi đến khi nhận kết quả cuối.
- `backend/jobs.py:108` chọn provider bằng settings của worker, trong khi job lưu provider tại lúc enqueue. Sau đổi provider khi còn job chờ, metadata có thể không phản ánh provider đã thực thi. Cần pin provider/model/prompt config cho job và test thay cấu hình khi có backlog.
- `case_view` chỉ lấy brief hiện hành, không có API/UI history briefs cho moderator xem sau khi context thay đổi. Brief cũ còn trong DB; cần đường tra cứu có quyền nếu muốn đúng điều kiện lịch sử trong PDF.
- Khi policy thiếu, API open case cho phép manual review nhưng không tạo brief. UI coi `brief=null` là đang tạo, nên có thể spinner vô hạn; cần hiển thị unavailable với lý do, vẫn cho quyết định.
- `assigned_to` là ghi nhận phân công, chưa phải lock độc quyền. Admin cũng có quyền moderator trong helper. Cần chốt semantics; chưa tự xem đây là vi phạm nếu admin được cấp quyền kiểm duyệt.
- `Prediction.duration_ms` được tính trước transaction commit cuối, không bao phủ toàn HTTP request; `/api/stats` không chứng minh REQ-07. Benchmark gộp 201 UNANALYZED vào latency thành công và chưa chịu được lỗi transport/JSON tốt.
- Migration 001/002 dùng ORM metadata hiện tại thay schema tường minh của revision. Cần kiểm tra upgrade/restore trên DB lịch sử, không sửa revision đã phát hành mà không có kế hoạch tương thích.
- Chưa có CI được theo dõi trong `.github`; hồ sơ experiment, rubric, slices, user study, performance/fault reports chưa thấy trong repo. Một phần cải tiến đang chưa commit nên clone nhánh remote chưa tái hiện toàn working tree.

Các mục G05 là kết luận từ source/thiếu bằng chứng, chưa phải tất cả đã được tái hiện như G01–G04.

### Những lỗi cũ đã được xử lý

Không còn xem những mục sau là blocker chưa sửa của môi trường hiện tại: scikit-learn lệch phiên bản trong `.venv`/image, thiếu Gemini env cho worker, key trong URL, nested retries Gemini và assertion tiêu đề E2E cũ. Lockfiles, cấu hình worker, adapter và assertion đã được sửa; test/preflight hiện tại qua. E2E vẫn cần tách nhánh demo/mock và real-provider, vì nó còn assert đúng câu brief demo.

## Assumptions và các tiêu chí khác

| Assumption | Bằng chứng cần bổ sung |
| --- | --- |
| ASM-01 Dữ liệu đại diện | Nguồn/hash/split protocol, phân bố, tập cộng đồng mục tiêu và coverage/exclusions |
| ASM-02 Policy rõ | Policy chung đã chốt, clause IDs, ví dụ khó/ngoại lệ, version và quyết định tham chiếu |
| ASM-03 Đủ moderator | Thông lượng review, thời gian xử lý, backlog, ưu tiên/escalation và thí nghiệm người dùng |
| ASM-04 Hạ tầng đủ | Tải công bố, fault injection, restore/rollback; health đơn thuần chưa đủ |
| ASM-05 Scores là tín hiệu | UI hiện ghi AI tham khảo, người quyết định; cần đánh giá việc moderator có quá tin gợi ý |
| ASM-06 Nhãn hiếm | Recall/FN/support đã lưu; còn phân tích từng lỗi, confidence và cải thiện có đối chứng |
| ASM-07 Không có nhãn safe | Report workflow đã có; cần case ML bỏ sót được report và xử lý đủ luồng |
| ASM-08 Tiếng Anh và độ dài | Có check độ dài/lang heuristic, không truncation; cần test ngôn ngữ ngắn/trộn và protocol xử lý mẫu Jigsaw vượt giới hạn online |
| ASM-09 LLM có thể sai/lỗi | Có fallback, validator; còn semantic review, prompt injection và lỗi provider/worker thực |
| ASM-10 Quy mô MVP | Giới hạn dữ liệu/tải cần công bố; pagination và đường appeal phải hoạt động trong quy mô chốt |

Khi chấm FP/FN cần có lát cắt: quote/negation, nhắc danh tính trung tính, obfuscation, châm biếm và nội dung khó, cùng support của mỗi nhóm. Khi đánh giá brief cần kiểm tra cả mức phù hợp và availability, không loại âm thầm các lần gọi lỗi. Khi đo hiệu quả moderator cần thời gian xử lý và lỗi quyết định, không dùng latency API làm đại diện.

## Điều kiện hoàn thành thực sự

1. FR-01–FR-09 có acceptance cases và regression tests, gồm nội dung cũ, mọi action và lỗi; không còn lỗi P0 mở.
2. Dataset, common policy và protocol được chốt; bundle baseline và giải pháp đã chọn tái hiện được, so sánh cùng test set; báo cáo mọi mục tiêu chưa đạt.
3. Đo đồng thời recall any-toxic/review rate trên test chung, nhãn hiếm và các lát cắt FP/FN; có dự đoán từng mẫu để truy vết.
4. Có rubric, người chấm, tập brief và kết quả 90%/unsupported claims được tính rõ; schema pass không thay chấm chất lượng.
5. Có routing p95 theo đúng ranh giới và môi trường chung; brief queue/processing/retry được đo riêng.
6. Fault/race/backup-restore/rollback qua trong môi trường riêng; lưu audit, actor/reason/versions và bảo đảm AI không quyết định cuối.
7. Có thí nghiệm manual vs assisted và báo cáo workload/decision errors.
8. Bàn giao source đã commit, config mẫu, artifacts có hash/provenance, hướng dẫn clean install và báo cáo acceptance PASS/FAIL/NOT_RUN, cùng ngoại lệ kiến trúc đã được chấp nhận.

Domain/cloud, email verification/reset password, shared rate limit và monitoring production là điều kiện bổ sung khi mở dịch vụ thật ra Internet. Tích hợp mạng xã hội, media moderation, đa ngôn ngữ, khóa tài khoản tự động, vector DB và auto-retrain không phải công việc bắt buộc để đáp ứng phạm vi đề hiện tại.

## Tệp bằng chứng và tham khảo

- Probe cô lập: `logs/audit-20261112/verify_gaps.py`; output `logs/audit-20261112/probes.json`. Chạy từ repo bằng `.venv/Scripts/python.exe logs/audit-20261112/verify_gaps.py`; các probe không gọi Gemini và không dùng DB ứng dụng.
- Smoke thật trước đây: `logs/real-ai-smoke.json`; số liệu baseline: `artifacts/current/manifest.json`.
- [scikit-learn threshold tuning](https://scikit-learn.org/stable/modules/classification_threshold.html): chọn ngưỡng là bước tách khỏi học model và cần dữ liệu validation phù hợp.
- [Celery tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html): delivery/ACK không thay thế xử lý lặp an toàn, timeout và kiểm tra phục hồi.
