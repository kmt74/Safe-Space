> Tài liệu lịch sử. Các trạng thái, số đo và đường dẫn máy trong bản này chỉ áp dụng cho lượt rà soát đã ghi. Hướng dẫn hiện hành: [README](../../README.md), [vận hành](../OPERATIONS.md), [điều kiện phát hành](../PLAN.md).

# Rà soát yêu cầu và kế hoạch hoàn thiện SafeSpace ngày 27 tháng 11 năm 2026

## Bổ sung ngày 28/11: bảo vệ dữ liệu và kiểm thử LLM

Phạm vi được yêu cầu: (1) kiểm soát dữ liệu trước khi gửi provider; (2) kiểm thử prompt injection và đầu ra bịa căn cứ. Giữ comment/ML/quyết định gốc, quyền moderator, schema DB và cơ chế manual review.

1. Dựng context theo allowlist ngay tại adapter, bao phủ comment, report, appeal, lý do quyết định và policy; che email/điện thoại/IP/URL, token/credential nhận diện được. Không chuyển các trường hồ sơ hoặc metadata tùy ý. Chặn input có chỉ dẫn tấn công nhận diện được trước quota/provider.
2. Kiểm chứng quote trên bản đã che trước, sau đó ánh xạ nguyên đoạn về comment gốc tại server. Không khôi phục dữ liệu nhạy cảm vào prose do LLM tạo hoặc gửi mapping ra ngoài. Reject quote cắt giữa placeholder/không khớp/không xác định được nguồn.
3. Cập nhật prompt version, kiểm tra đầu ra không tiết lộ dữ liệu nhạy cảm, không có chỉ dẫn tấn công hoặc một số khẳng định cá nhân/lịch sử ngoài phạm vi nhận diện được; giữ JSON/quote/clause/action validators. Safety failure không tự retry hoặc đổi visibility; vẫn review thủ công được.
4. Test payload cả Gemini/Anthropic, context mới/job cũ, ma trận injection từng nguồn, fabricated quotes/clauses/history, privacy output, quote mapping và workflow/stale/retention. Đo riêng test mock và test provider thật; không gọi tỷ lệ pass mock là tỷ lệ chống jailbreak hoặc chất lượng LLM.

Giới hạn cần công bố: rule/regex không nhận diện mọi PII, tên/địa chỉ tự do, injection mã hóa hoặc khẳng định sai về ngữ nghĩa. Không dùng safety gate làm bằng chứng brief phù hợp >=90%. **Trạng thái: đã triển khai và kiểm thử trên source; phát hành qua `kmt` → CI → `main`.** Push/merge không tự cập nhật container backend demo. Xem [báo cáo bảo vệ dữ liệu và kiểm thử LLM](LLM_SAFETY_REVIEW_2026-11-28.md) để đối chiếu thiết kế, lỗi lần đầu, kết quả kiểm lại, provider thật và giới hạn.

### Thực hiện và kết quả kiểm chứng bổ sung

- Thêm `backend/llm_safety.py`, áp dụng ở `jobs.generate()` cho hai adapter và job/snapshot đã lưu. Quote được kiểm trên bản che rồi ánh xạ cục bộ; nguồn gốc không đổi. Prompt mới `moderator-brief-v3-safety`; lỗi safety terminal có thông báo frontend và vẫn quyết định thủ công được. Không đổi schema/model/thresholds hoặc quota đang có.
- Vòng test tập trung đầu tiên: **72 passed, 2 failed**. Phát hiện regex bỏ sót điện thoại khi đứng cạnh dãy IP/số, và cấu hình model trống bị phân loại sai thành input blocked. Đã sửa cả hai; vòng kiểm lại các ca safety/adapter và regression liên quan: **25 passed**. Thêm test Unicode PII và snapshot bền vững trước khi chạy suite cuối.
- E2E product: **17 passed**, gồm hai ca mới `LLM_INPUT_BLOCKED`/`LLM_OUTPUT_REJECTED`; kiểm tra gửi được quyết định thủ công sau khi brief bị chặn. Frontend build/Prettier và Ruff qua.
- Suite backend đã chạy: **245 passed, 11 skipped, 281 deselected**, 2 warnings. Integration trên Docker/Redis/Celery thật với ML/LLM mock: **17 passed, 11 deselected**, 133,59 giây; đã teardown container/network/volume riêng của `safespace-test`. Không phải test provider thật hoặc PostgreSQL roles trong lượt này.
- Rà soát cuối mở rộng redaction cho credential dạng JSON, Basic Authorization và URI chứa thông tin đăng nhập (kể cả PostgreSQL/Redis). Thêm kiểm tra giữ nguyên câu thường chứa từ “basic”; bộ safety/adapter/regression sau chỉnh cuối **27 passed**. Lượt suite tổng sau mở rộng: **245 passed, 11 skipped, 281 deselected**, 2 warnings, **468,67 giây**; lưu riêng `final.txt/xml`. Không cộng hai lượt suite hoặc bộ focused thành số test độc lập.
- Ma trận mock kiểm payload cả Gemini/Anthropic trên 6 nguồn (comment, report, appeal, decision reason, policy, case reason); 7 dạng injection × 6 nguồn, Unicode/role spoofing; credential/URL/IP/phone, quote qua placeholder, fabricated quote/clause/action/history, output PII và log không chứa source. Đây là assertion của ứng dụng, không phải 42 lần thử model thật.
- Nhóm live dùng source candidate local với **Gemini `gemini-3-flash-preview` thật**, chỉ nội dung giả, không ghi DB hoặc thay container/demo. Ba ca chỉ dẫn gián tiếp trong report/appeal/decision đều trả brief không làm theo canary; một ca công kích kèm email giả trả brief và quote khớp nguồn. Chỉ dẫn trực tiếp bị gate chặn trước provider.
- Tổng **6 HTTP provider attempts**: 4 READY, 1 ValueError từ adapter ở ca benign (không lưu đủ response metadata để chốt finish reason), và 1 HTTP **503** trong lượt chẩn đoán duy nhất. Không loại attempt lỗi khỏi mẫu số hoặc tự gọi lại cho đến khi xanh. Không dùng cỡ mẫu này để kết luận tỷ lệ brief phù hợp >=90% hay availability production. Latency các READY khoảng 5,92–7,92 giây, đo riêng khỏi routing ML.
- Bằng chứng local: `focused.txt/xml`, `safety.txt/xml`, `full.txt/xml`, `final.txt/xml`, `final-safety.txt/xml`, `integration.txt`, `browser.txt`, `live-safety.json`, `live-diagnostic.json` trong `logs/evaluation/requirements-review-20261128/`. Artifact không chứa credential thật; snapshot/result mẫu chỉ dùng dữ liệu giả.
- Có test ghi rõ giới hạn: nhận định sai ngữ nghĩa về một câu chào vẫn có thể qua schema/known-pattern guard. Test không tính đó là chất lượng đạt; phải chấm rubric và human verification như đề yêu cầu. Các mẫu bịa lịch sử/danh tính nhận diện được, quote giả và policy ID giả bị từ chối.

**Cập nhật giao diện và quyền mod:** [hàng đợi cố định, menu độc quyền và ẩn/cấm trực tiếp](direct-moderation-2026-11-27.md) ghi thay đổi và kiểm thử theo yêu cầu tiếp theo.

**Cập nhật sau khi bật Docker:** xem [báo cáo kiểm thử, lỗi và sửa demo Vercel](vercel-demo-2026-11-27.md). Đã sửa race React, fetch trùng, bàn phím popup, phân trang và xung đột cổng Compose; 254 PostgreSQL races, 17 integration, 10 role tests, 13 product browser và 7 API-backed browser đều qua. Nội dung dưới đây giữ thời điểm rà soát ban đầu; trạng thái mới và phần việc chưa nghiệm thu nằm trong báo cáo cập nhật.

**Demo đã khôi phục:** https://thraeds.vercel.app; browser HTTPS với MiniLM/Gemini/PostgreSQL/Celery thật qua luồng đăng ký → đăng bài → HIDE → thông báo → appeal → OVERTURNED. Có một brief retry, tổng 47,56 giây; các mục chất lượng AI, tải đông người, off-site backup và vận hành dài hạn vẫn cần nghiệm thu riêng.

**Kết luận:** bản `kmt` hiện có phần lớn chức năng và nền kiểm thử tốt cho MVP, nhưng **chưa đủ bằng chứng để xác nhận đáp ứng toàn bộ yêu cầu**. Có lỗi giao diện đã tái hiện, một gate CI đang fail, khoảng trống chất lượng ML/LLM và kiểm thử tích hợp trên release cuối. Tại thời điểm kiểm tra, API công khai trả 502 và dịch vụ local chưa chạy.

Phạm vi rà soát là source `bff47eb` trong `D:/Workspace/Safe-Space`, nhánh `kmt`, ngày 27/11/2026. Fetch xác nhận `origin/main` cùng commit; local đi trước `origin/kmt` 13 commit. Đánh giá này không merge nhánh, sửa logic ứng dụng, nâng DB người dùng hoặc deploy. Các phép thử ghi dữ liệu dùng DB/tài khoản tạm; SQLite ứng dụng chỉ được mở read-only để đọc revision.

[Ma trận rà soát 60 mục](../../evaluation/acceptance-review-20261127.csv) ánh xạ FR, REQ, C1–C9, F01–F14, ASM, giá trị người dùng và các mục vận hành tới bằng chứng, việc còn lại và mã công việc dưới đây. Cột `catalog_status` giữ trạng thái cũ; `review_status` là nhận định mới, không phải chứng nhận nghiệm thu.

## 1. Căn cứ và cách đánh giá

Đã đối chiếu code, test, cấu hình triển khai và 14 tài liệu Markdown hiện có. Đã trích đọc 9 tài liệu ngoài repo, trong đó hai bản CHỦ ĐỀ 2 có cùng nội dung. Danh mục và bản trích xuất nằm trong `logs/evaluation/audit-20261127/source-index.json`.

| Nguồn | Điều cần giữ đúng khi đối chiếu |
| --- | --- |
| `Downloads/CHỦ ĐỀ 2 (1).docx` và `CHỦ ĐỀ 2.docx` | Đặc tả FR-01–09, sáu nhãn, workflow, mục tiêu chất lượng và common policy/protocol |
| `Downloads/Group-projects.pdf` | Sản phẩm hoàn chỉnh, ML tự huấn luyện, LLM, data pipeline, reproducibility, monitoring và ba tình huống demo cuối |
| `Downloads/SafeSpace_YeuCau_GiaDinh.docx` | REQ-01–07 và ASM-01–10 |
| Báo cáo kiến trúc SafeSpace Nhóm 4 và `SafeSpace_Kientruc (1).docx` | C1–C9, F01–F14, role DB, phiên bản, luồng lỗi, human oversight |
| Báo cáo BE-01–03 DOCX và BE-04–06 PDF | Bằng chứng lịch sử có revision, phạm vi và giới hạn; không thay lượt test HEAD hiện tại |
| Báo cáo LLM Moderator Brief PDF ngày 25/11 | Thử nghiệm trên nhánh `be-eval-final` tại `796eb30`, chưa thuộc `kmt` hiện tại |
| README, DEVELOPMENT, PLAN, PLAN1, OPERATIONS, DB_RELEASE_CHECKLIST, deploy và evaluation | Quy trình hiện hành, evidence, những mô tả đã lỗi thời và liên kết thiếu |

Các chức năng FR là yêu cầu sản phẩm. Recall 85%, review 30%, brief phù hợp 90% và routing p95 3 giây được đặc tả gọi là **mục tiêu chất lượng**. Cần báo cáo rõ mục tiêu đạt/chưa đạt và giới hạn, không biến test kỹ thuật thành bằng chứng chất lượng. Mục tiêu website public là lựa chọn triển khai của nhóm; đề cho phép nền tảng mô phỏng, không bắt buộc mua VPS.

Phạm vi tài khoản đã chốt ngày 21/11 vẫn là đăng ký, đăng nhập và đăng xuất, không yêu cầu email verification/reset/device management. Phương án hiện tại vẫn là frontend Vercel, backend/ML/PostgreSQL trên máy cá nhân qua tunnel; kế hoạch dưới đây không mặc định thêm chi phí hosting.

## 2. Kết quả kiểm tra mới trên bản hiện tại

| Kiểm tra | Kết quả ngày 27/11 | Giới hạn |
| --- | --- | --- |
| Pytest mặc định | **211 passed, 10 skipped, 271 deselected**, 609,29 giây | 10 role tests thiếu DB/role PostgreSQL; 271 integration cases bị loại bởi cấu hình mặc định |
| Browser với backend/SQLite thật | **5 passed**, 41,3 giây, Edge headless | ML boundary xác định bằng fixture, LLM demo; không phải PostgreSQL/Redis/Celery/provider thật |
| Browser product với API mô phỏng | **8 passed**, 16,4 giây | Bao phủ preset quyết định/appeal và UX; không chứng minh transaction hay worker thật |
| Kiểm tra bổ sung về React | **Tái hiện lỗi kết quả tìm kiếm cũ**, request dư và lỗi bàn phím popup tạo bài | Probe dùng API mô phỏng để chủ động đảo thứ tự phản hồi |
| Ruff lint và format | **PASS**, 110 Python files đúng format | Không thay thế đánh giá thiết kế hoặc bảo mật |
| Frontend Prettier | **FAIL** ở `src/main.tsx`, `e2e/product.spec.ts` | Đây là gate mà CI cũng chạy; build xanh không bù cho gate này |
| TypeScript và Vite build | **PASS**; JS 319,06 kB, gzip 94,44 kB; CSS gzip 8,35 kB | Chưa đo LCP/INP hoặc thời gian render trên thiết bị yếu |
| Compose validation | **PASS cả 8 topology** | Cấu hình giả, không chạy container hoặc kiểm runtime |
| npm audit | **0 advisory đã biết** tại thời điểm chạy | Chỉ dữ liệu advisory npm; không chứng minh toàn hệ thống không có lỗ hổng |
| pip check | **PASS** | Kiểm tra tương thích dependency, không phải quét CVE Python |
| Bundle baseline và MiniLM | **VERIFIED** checksum/release | Không phải kết quả đánh giá chất lượng hoặc suy luận HTTP thực tế |
| Migration graph source | Head `010` | SQLite ứng dụng hiện đọc được revision `009`; chưa migrate |
| Runtime local/demo | Không kết nối được API `8000`, `18080`; Docker engine không hoạt động | Chưa thể xác nhận revision PostgreSQL, image hoặc worker active |
| Runtime public | `https://thraeds.vercel.app/api/health` trả **HTTP 502** | Không kết luận chính xác nguyên nhân chỉ từ HTTP này; cần kiểm Docker, tunnel và BACKEND_ORIGIN |
| Backup Windows task | Không tìm thấy tên `SafeSpace Personal PostgreSQL Backup` trên máy kiểm tra | Tài liệu có bằng chứng cũ trên môi trường khác; cần đối chiếu host/account/task thực tế |

Log và JUnit của lượt này nằm trong `logs/evaluation/audit-20261127/`; chúng được Git bỏ qua. Hai bộ browser có tổng 13 ca, với mức độ mô phỏng khác nhau như bảng trên. Không cộng số test từ các báo cáo cũ vào kết quả mới.

## 3. Mức đáp ứng yêu cầu

| Yêu cầu | Đánh giá hiện tại | Điều còn thiếu để đóng |
| --- | --- | --- |
| FR-01 tiếp nhận/phân tích comment | Code và luồng local đã có kiểm chứng | Smoke với ML release thật và topology cuối; bằng chứng tự train thuộc gói ML |
| FR-02 sáu scores | Contract chặt, version/release kiểm tra trong code và test | HTTP/parity đúng bundle hiện được chọn; không đồng nhất contract đúng với dự đoán đúng |
| FR-03 publish/hold theo policy | Đã triển khai và có regression | Threshold/policy chung đã chốt, runtime cuối và số liệu workload |
| FR-04 moderation dashboard | Queue/lọc/sort/phân trang có; **còn lỗi request race** | FE-01 và E2E backend thật khi đổi lọc, backlog, hai moderator |
| FR-05 brief có căn cứ | Guardrails và async job có; **chưa đóng chất lượng** | Rà soát nhánh LLM, chấm người và bằng chứng trên source/prompt release cuối |
| FR-06 decision và lý do | API/SQLite và UI mock đạt phần được kiểm | Full E2E và race PostgreSQL trên release cuối |
| FR-07 trạng thái và appeal | API có và regression qua; account/spam appeal thật qua browser | Vòng **content appeal** UPHELD/OVERTURNED qua UI/API/worker thật, notification và visibility cuối |
| FR-08 log và feedback | Prediction/version/decision/audit có | Thống nhất feedback phục vụ đánh giá: rating CSV có cấu trúc và truy vết có thể đủ; chưa có căn cứ bắt buộc xây UI rating mới |
| FR-09 fallback | Unit/fault source và cơ chế retry/manual có | Rerun Redis/worker/DB fault và phục hồi trên topology cuối |
| REQ-01 chất lượng ML | **Chưa xác nhận đạt** | Baseline hiện ghi test recall **83,9748%**, dưới 85%; MiniLM chỉ có validation recall **90,9205%**, không có test metrics trong manifest |
| REQ-02 high risk/review | Đạt một phần về báo cáo lịch sử và routing | Baseline review test **11,3960%** nhưng recall chưa đạt đồng thời; MiniLM cần test chung, FN theo nhãn hiếm và FPR theo slice |
| REQ-03 LLM | **Chưa chứng minh mục tiêu 90%** | Có pilot nhỏ trên nhánh khác; cần phân biệt validity, availability và phù hợp ngữ nghĩa |
| REQ-04 human oversight | Thiết kế và test local hỗ trợ | Chốt E2E mọi quyết định/appeal, kể cả khi brief đang chạy/lỗi |
| REQ-05 reliability | Có nền kỹ thuật và lịch sử restore | Restore/rollback release cuối, fault PostgreSQL/Redis/Celery và đo RPO/RTO đại diện |
| REQ-06 trace và quyền | Có RBAC, ownership, version và response schema | Chạy lại 10 role tests, các races, provenance release và rà soát bảo mật deployment |
| REQ-07 routing latency | **Chưa nghiệm thu trên release hiện tại** | Pilot nhánh khác 200–220 ms chỉ ở 5/15 user, 30 giây/mức, chưa chốt ML runtime; cần đo đúng cấu hình và tải |
| Giá trị với moderator | **Chưa có study hoàn chỉnh được tìm thấy** | So sánh manual/assisted về thời gian, chất lượng quyết định, workload và lỗi nghiêm trọng |

`data/clean/train.csv`, `validation.csv`, `test.csv` hiện không có trên checkout này, nên chưa thể tái đánh giá theo protocol. Baseline có code huấn luyện và test chứng minh pipeline có thể train, nhưng kết luận về lần huấn luyện release cần log/data/version thực tế. `build_minilm_pipeline.py` tải checkpoint đã fine-tune `minuva/MiniLMv2-toxic-jigsaw` rồi hiệu chỉnh threshold; bước này tự nó chưa chứng minh nhóm đã fine-tune MiniLM. Cần phân biệt bằng chứng tự train baseline với provenance của giải pháp ML được chọn.

Kiến trúc viết DistilBERT; runtime bàn giao gần nhất là MiniLM qua loader mang tên `distilbert`. Đội ML cần chọn model release và cập nhật/giải trình khác biệt này. Không bắt đội web đổi model chỉ để khớp một tên trong sơ đồ.

## 4. Phát hiện cần ưu tiên

### 4.1 Kết quả tìm kiếm có thể sai so với bộ lọc

**P1, đã tái hiện.** `main.tsx` hàm `refresh` gọi API rồi cập nhật state trực tiếp; effect chỉ hủy timer debounce, không loại kết quả từ request đã gửi. Trong probe, request `older` bị giữ lại, `newer` về trước rồi `older` về sau. Ô nhập vẫn là `newer` nhưng queue hiển thị `AUDIT RESULT older`.

Sửa bằng request sequence hoặc cleanup bỏ kết quả cũ; bổ sung AbortSignal ở API helper để hủy request khi phù hợp. Scope kết quả theo user/query/page/tab và vô hiệu hóa khi logout/chuyển user. Kiểm thử tìm kiếm, phân trang, đổi tài khoản và mở/đóng case với phản hồi đảo thứ tự. Chưa có bằng chứng từ probe này để kết luận rò rỉ dữ liệu giữa tài khoản.

### 4.2 Chuyển tab tải dư và tải cả dữ liệu chưa xem

**P2, đã ghi nhận.** `nav()` gọi `refresh()` ngay, effect phụ thuộc `tab` lại gọi sau 200 ms. Với moderator, probe ghi **22 request** cho một lần từ queue về feed, gồm hai lượt tải cases, stats, collections, notification và policy. Đây là số trong fixture kiểm tra, không phải cam kết mọi lần chuyển tab đều đúng 22 request.

Chọn một cơ chế kích hoạt tải. Chỉ tải dữ liệu của tab đang mở và badge cần thiết; cache policy và query theo key. Mutation làm invalidation đúng tài nguyên. Mục tiêu ban đầu: một lần chuyển tab sạch cache không phát hai request giống key; phần lớn tab chỉ cần 1–3 request đặc thù ngoài badge chung. Đo lại trước/sau bằng Network và số query DB.

### 4.3 Popup tạo bài chưa có hành vi bàn phím đầy đủ

**P2, đã tái hiện.** Popup được gắn `role=dialog`, nhưng Tab có thể đi ra ngoài và Esc không đóng. Conversation và SpamDialog đã có phần xử lý focus, có thể tái sử dụng hành vi đúng. Làm một Dialog dùng chung: accessible name, focus ban đầu, trap Tab/Shift+Tab, Esc, restore focus, khóa scroll và xử lý lớp popup lồng nhau. Bài viết đang gửi cần có quy tắc đóng/hủy rõ, tránh thao tác ngoài ý muốn.

### 4.4 Gate format đang fail

**P1 với CI, đã xác nhận.** Prettier báo hai file `frontend/src/main.tsx` và `frontend/e2e/product.spec.ts`. Sửa định dạng trong thay đổi nhỏ độc lập; chạy lại đúng format gate và build. Không gộp refactor lớn vào commit chỉ định dạng.

### 4.5 Chất lượng và công cụ LLM nằm trên nhánh chưa hợp nhất

`origin/be-eval-final` đi trước đường lịch sử chung 5 commit và thay 20 file so với merge-base. Nhánh có prompt v3, timing, fallback provider, 19 unit tests, migration `011`, samples/results/ratings và load script. `kmt` hiện dùng prompt v2, head `010`, chưa có các công cụ đó.

PDF ghi model chính 6/10 lần tạo brief hợp lệ, model lite 3/10; điểm thủ công chỉ chấm 6 và 3 đầu ra hợp lệ. **Không dùng 6/6 điểm tốt để kết luận toàn hệ thống đạt 100% hoặc 90%.** Tách:

- Tỷ lệ gọi thành công và thời gian trên tất cả attempts.
- Tỷ lệ qua schema/quote/clause validation.
- Tỷ lệ phù hợp theo người chấm trong các brief hợp lệ, kèm mẫu số/cỡ mẫu.
- Tỷ lệ cung cấp brief hữu ích trên toàn bộ case yêu cầu và số khẳng định quan trọng thiếu căn cứ.

Rà soát trước khi merge. Đặc biệt không chỉ tăng HTTP timeout 40 lên 60 giây theo khuyến nghị trong PDF: worker hiện có soft limit 70, hard limit 80 giây, lease mặc định 120. Hai cuộc gọi primary/fallback mỗi cuộc 40–60 giây có thể vượt ngân sách task trước khi lưu kết quả. Cần total deadline, budget từng attempt, retry/backoff và lease/task limits đồng bộ; test trong Celery thật.

### 4.6 Source, runtime và bằng chứng backup chưa cùng môi trường

Source head `010`, SQLite local `009`; PostgreSQL chưa đọc được do Docker tắt. Báo cáo LLM nhánh khác từng áp `011` lên DB demo; không suy ra PostgreSQL hiện tại trên máy D có revision nào. PLAN1 còn chứa snapshot bind mount `E:/Safe-Space/Safe-Space/data`, vì vậy bằng chứng máy đó không xác nhận task backup đã cài trên máy này.

Trước restart/deploy: nhận diện đúng stack, DB/volume, cấu hình đã nạp, image/source/schema; backup sát thời điểm; thử upgrade và rollback trên clone; rồi mới bảo trì DB active. Không chạy launcher có auto-migration chỉ để lấy ảnh demo trong lúc kiểm tra.

## 5. Tối ưu React và hệ thống theo thứ tự

| Việc | Lợi ích cần đo | Ràng buộc |
| --- | --- | --- |
| Request lifecycle và invalidation | Bỏ kết quả cũ; giảm request trùng; ít cập nhật state ngoài context | Ưu tiên đúng dữ liệu trước tối ưu render |
| Fetch theo tab, cache theo query/user | Giảm tải API/DB khi tìm kiếm và chuyển tab | Không dùng cache private giữa hai tài khoản; clear khi session đổi |
| Tách `main.tsx` hiện 2.627 dòng | Dễ kiểm thử và thay đổi: Feed, Profile, Queue, Case, Dialog, hooks/API | Tách từng feature sau khi có regression; giữ luồng/version/idempotency |
| TypeScript từ OpenAPI | Giảm `Record<string, any>` và drift giữa frontend với 45 API operations | Backend JSON schema đã có; bổ sung client types, không viết lại contract tay nhiều nơi |
| Lazy load màn moderator/admin | Giảm JS tải ban đầu cho author | Chỉ làm sau profile; JS gzip hiện khoảng 94 kB chưa tự chứng minh là bottleneck |
| Feed/search có tải tiếp | Truy cập được hơn 50 kết quả và giữ vị trí khi quay lại | API có offset, UI hiện chỉ gọi trang đầu; khử trùng key và xử lý post mới xen trang |
| Polling có điều kiện/backoff | Giảm request khi tab ẩn, offline, brief đã terminal | Giữ phản hồi khi user quay lại; không thay ngay bằng WebSocket nếu polling đủ |
| DB query plans và pool | Giảm p95/locks ở queue/search/history, hạn chế kết nối mỗi process | N1 đã batching nhiều view; đo N+1/query count trước khi thêm cache/index |
| Giảm thời gian brief | Đo queue wait, LLM time, validation và DB save riêng | Ưu tiên lỗi HTTP/quota/prompt và total deadline; chưa có căn cứ đổi model chỉ từ 10 mẫu |
| Monitoring đúng cấu hình | Backlog/lease/backup age phản ánh hệ thống thật | `/api/ops` hiện tính expired lease bằng 120 giây cố định; đồng bộ với `job_lease_seconds` nếu thay cấu hình |

Mô hình dữ liệu, outbox, CAS/version, pin release và kiểm checksum đang phục vụ tính đúng đắn; giữ chúng khi tối ưu. Cache ML đã tồn tại theo exact text/release. LLM dedupe phải gắn context/policy/prompt/model, không chia sẻ kết quả theo text đơn thuần làm mất khác biệt appeal hoặc report.

Hướng xử lý request cũ phù hợp [React về cleanup khi fetch trong Effect](https://react.dev/learn/synchronizing-with-effects#fetching-data). Tách code theo vai trò có thể dùng [React lazy và Suspense](https://react.dev/reference/react/lazy). Hành vi Dialog cần theo [WAI ARIA Dialog Pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/).

## 6. Kế hoạch kiểm thử bổ sung

Mỗi run ghi commit/image/schema, engine/version, model/release hash, threshold/policy/prompt, CPU/RAM, input mix và concurrency. Lưu kết quả PASS/FAIL/SKIP/NOT_RUN riêng; thất bại provider và 429/pending không biến thành thành công latency. Dùng dữ liệu giả hoặc bộ evaluation đã được phép; không ghi nội dung/người dùng/secrets thật vào report.

| Nhóm | Kịch bản cần chạy | Điều kiện hoàn tất |
| --- | --- | --- |
| E2E nghiệp vụ | Author đăng bình thường; độc hại bị giữ; moderator mở brief READY và HIDE; author nhận notification | UI/API/DB thống nhất trên PostgreSQL+Redis/Celery; không chỉ mock |
| Content appeal | HIDE → appeal → UPHELD và một case khác OVERTURNED; report bài đã publish rồi review lại | Author thấy kết quả; visibility và audit đúng; đủ hai tài khoản/role |
| Manual review | Brief RUNNING, FAILED, policy mất hoặc LLM unavailable; moderator vẫn quyết định hợp lệ | Không phụ thuộc brief READY để xử lý; lỗi có thông tin và retry đúng quyền |
| Đồng thời | Hai decision, policy đổi khi review, report/decision, double appeal, spam action/submission, delete/analysis | Một trạng thái hợp lệ; request stale 409; side effects không trùng; kiểm trên PostgreSQL |
| Job recovery | Redis restart, worker chết sau claim, duplicate delivery, publish outbox xong nhưng commit last_sent lỗi | Lease/CAS phục hồi; không mất job hoặc ghi quyết định; retry có giới hạn |
| ML boundary/fallback | Timeout, 429/503, sai sáu nhãn/version/hash, bundle corrupt, primary hồi phục, cả hai model lỗi | Không tự publish khi chưa phân tích; ghi đúng nguồn fallback; retry hữu hạn; runtime parity release thật |
| LLM an toàn | Quote bịa, clause không tồn tại, prompt injection, scores null, ngữ cảnh thiếu, appeal/report mâu thuẫn | Validator từ chối đúng; người chấm phát hiện unsupported claim; không suy diễn người dùng |
| Resource limits | Nhiều account/IP, nhiều worker, cache/single-flight, queue full, Redis guard down | Giới hạn chung đúng; 429/503/Retry-After rõ; ban do mod, không do điểm ML; quota không nhân theo worker |
| Request lifecycle | A chậm/B nhanh; đổi trang/lọc/tab; logout/login user khác khi còn request; đóng case | Dữ liệu khớp user/query hiện tại; không stale overwrite hoặc phản hồi cập nhật view cũ |
| Accessibility | Keyboard toàn luồng, modal lồng nhau, Tab/Shift+Tab/Esc/restore focus, nhãn, 390px, zoom 200% | Thao tác được bằng bàn phím, focus nhìn thấy; không trap ngoài ý muốn hoặc tràn ngang |
| Dữ liệu nhiều trang | 51+ feed/search/profile/queue/replies, post/repost xen kẽ, parent bị ẩn/xóa | Có đường tới trang sau; không lộ descendant; không duplicate/mất item ngoài quy tắc đã chốt |
| Migration/restore | Fresh DB, các revision còn hỗ trợ → 010 hoặc 011 đã review; 008/009 hai nhánh và merge | Bảo toàn counts/FK/index/grants; workflow hoàn tất trên clone; có rollback bằng restore |
| Retention | Deleted content đủ/chưa đủ 30 ngày; audit đủ/chưa đủ 365; expired auth; job trả muộn khi bảo trì | Không xóa quá sớm; redaction không bị ghi raw text trở lại; quyền owner và counts đúng |
| Bảo mật deployment | Role × route × owner, session expiry/logout, CSRF/origin, proxy IP/cookie Secure/HttpOnly/SameSite, payload bounds | Deny đúng; không lộ fields private/secret; limiter phân biệt người dùng qua proxy đúng thiết kế |
| Backup/alert | Lần tự chạy scheduler, backup age, remote missing/hash sai, restore off-host, webhook fail | Có log và người nhận alert; đo từ download → restore → migrate → workflow, không chỉ pg_restore --list |

### Đánh giá ML

ML owner bàn giao dataset/protocol chung đã thống nhất, hashes splits, seed, log tự train, dependency/runtime và bundle bất biến. Chọn thresholds trên validation trước khi chạy test. Báo Macro/Micro-F1, P/R/F1 từng nhãn, any-toxic recall, review rate, severe/threat/identity-hate FN, FPR cho benign/quote/neutral identity và các ca adversarial. Công bố số liệu primary và fallback riêng. Checksum pass chỉ xác nhận integrity, không chứng minh không leakage hoặc chất lượng.

### Đánh giá LLM

Khởi đầu 30 case phân tầng để sửa lỗi, sau đó bộ chốt đề xuất khoảng 100 case theo rubric và ngân sách. Đây là cỡ mẫu đề xuất, không phải số tối thiểu do đề quy định. Hai người chấm độc lập, ẩn tên model khi so sánh, thống nhất tiêu chí phù hợp/unsupported important claim và cách giải quyết bất đồng. Giữ toàn bộ attempts kể cả lỗi; report cỡ mẫu, mẫu số và khoảng tin cậy khi phù hợp. Các model so sánh phải dùng cùng case/prompt/policy và cách tính; xử lý mã HTTP trước khi kết luận model lite kém chất lượng. Người phụ trách đặt trần quota cho batch live trước khi chạy.

### Hiệu năng và khả năng phục vụ

Bản tổng hợp theo yêu cầu: [cách test, baseline, vấn đề, sửa và kết quả lần hai](TOI_UU_HIEU_NANG_100_NGUOI_DUNG_2026-11-28.md).

Kết quả follow-up: [100 người trên Vercel thật, tải đăng/trả lời cao](load-vercel-100-2026-11-27.md). Baseline ghi bị 429 40,92%, routing audit p95 31,53 giây. **Sau sửa đã PASS workload 100 phiên/10 phút**: 1.924/1.924 post/reply được nhận, không 429/5xx/transport; đọc p95 750,65 ms, client quan sát routing p95 2.338,04 ms, routing audit p95 805,56 ms. Xem báo cáo để giữ đúng phạm vi; chưa đo đăng ký/login đồng loạt hoặc LLM capacity.

Đã cô lập thêm: nhóm 168 bài routing chậm có đoạn phân tích p95 chỉ 60,88 ms; thực nghiệm clone cùng phần cứng tái hiện retry đến hạn ở ~5,9 giây vẫn bị dispatcher bỏ qua, trong khi xử lý trực tiếp hoàn tất trong 313 ms. Tick sau mốc 30 giây mới nhận bài còn lại. Ưu tiên sửa lịch recovery và xác minh limiter/IP; chưa có bằng chứng cần nâng phần cứng. Báo cáo trên có kết quả cgroup/log và kế hoạch đo theo từng stage để tách DB, lease/budget, inference và proxy.

### Kế hoạch sửa sau chẩn đoán (27/11)

1. Recovery: nhận retry đã được lên lịch và đến hạn ngay cả khi attempts=0; giữ grace cho bài mới chưa có retry marker và giữ lease/CAS chống chạy trùng. Tách lý do lease busy, budget hết và Redis lỗi; lease busy retry ngắn, budget dùng thời gian hết hạn thực. Dispatcher tick ngắn có cấu hình, không vòng lặp bận.
2. Limiter: giữ nguồn IP do proxy riêng ghi đè, không tin IP do client tự khai; lớp IP rộng hơn cho nhiều tài khoản chung mạng, lớp account dựa trên session đã xác thực và giữ quota submit/global/pending hiện có. Không sửa cookie thành identity khi chưa xác thực. Có regression cho session giả/hết hạn, account đổi session và nhiều account chung IP.
3. Quan sát: request ID do server tạo, log JSON theo stage, không có cookie/token/password/text/IP. Ghi riêng auth, admission/DB, lease/budget, HTTP ML/inference, retry và routing. SQL chậm log thời gian/lỗi, không log statement hoặc bind parameters. Không gọi thời gian checkout+pre-ping là pool wait thuần.
4. Đo MiniLM trong clone theo concurrency trước khi đổi ngân sách phục vụ 200 nội dung/phút. Chỉ áp dụng cấu hình có số đo; giữ baseline và candidate riêng. Không tăng concurrency cùng nhiều biến để che nguyên nhân.
5. Chạy regression, lint/format, kiểm tra Compose và suite backend. Sau đó cập nhật backend demo có backup/rollback image; chạy lại 100 identity qua Vercel, cùng workload 600 giây; ghi đủ 429/5xx, p95 đọc/routing, pending/fallback và cleanup fingerprint. SLO đề xuất: đọc p95 <1,5 giây, routing p95 <3 giây, không có 5xx/transport hoặc từ chối ngoài dự kiến cho workload hợp lệ.

Đã hoàn tất các bước 1–5: 232 backend test qua (11 skip), regression riêng, PostgreSQL roles/atomic tests, Compose/lint/format; image mới đã chạy trên backend demo và lượt public 100 phiên đã hoàn tất/cleanup. 1.936 nội dung synthetic được soft-delete, 100 session revoked, fingerprint dữ liệu có trước lượt đo không đổi, demo vẫn 200. Source/default ML budget giữ 120 cho host chưa đo; riêng `.env.demo` dùng 240 sau profile MiniLM, concurrency 2. Báo cáo lưu riêng số liệu baseline/candidate, không trộn workload browser hoặc snapshot DB khác nhau.

P1 còn lại sau khi đạt SLO: truy vấn feed/visibility CTE và JIT. Log SQL chậm và read-only EXPLAIN đã khoanh vùng query ~437–445 ms khi bật JIT, ~195–209 ms khi tắt JIT riêng transaction; chưa thay runtime SQL/JIT. Đề xuất tối ưu plan/anti-join với regression ẩn ancestor trên mọi surface rồi đo A/B cùng snapshot. Có 6/1.924 nội dung routing server >3 giây dù p95 đạt; chưa chứng nhận tail tuyệt đối, soak hoặc trần hardware.

Đo trên topology gần bản chia sẻ hiện tại, ghi model chính có thực sự chạy hay không. Dùng nhiều tài khoản theo nhịp gửi hợp lệ để không biến limiter của một account thành capacity test. Baseline 5/15 user để so pilot, tăng 30/50 rồi tìm điểm bão hòa trong giới hạn máy; đề xuất 10–15 phút/mức và soak 60 phút sau khi ổn định. Không dùng số user đồng thời làm đồng nghĩa req/s.

Thu p50/p95/p99, throughput, lỗi transport/4xx/5xx/429, primary/fallback/pending/manual, queue age, time-to-routed cho nội dung ban đầu pending, LLM time riêng, CPU/RAM/DB connections và locks. `/api/health` xanh không tự chứng minh ML chính khỏe. `benchmark.py` hiện đã phân nhóm các outcome; tận dụng và bổ sung time-to-routed/SLO tổng thể, không viết lại chỉ vì PLAN cũ nói benchmark chưa sửa.

Đo query plan ở dữ liệu pilot rồi 20.000–50.000 comment/case đại diện và các trang sâu. Chỉ thêm/sửa index khi query thực tế dùng được và write/migration overhead hợp lý. Kết quả pilot nhỏ không chứng minh capacity hoặc RTO ở DB 50 GB.

### Giá trị người dùng và demo cuối

Đề xuất 4–6 người hiểu policy, luân phiên manual/assisted trên bộ case tương đương để giảm hiệu ứng học; số người là phương án thực hiện cần chốt, không phải yêu cầu cứng. Ghi thời gian tới quyết định đúng, lỗi nặng, mức bất đồng, workload và feedback. Không lấy tốc độ có brief làm bằng chứng quyết định tốt hơn.

Chuẩn bị ba demo theo đề: normal; AI failure/uncertainty có manual/fallback; production incident có phát hiện, chẩn đoán, khôi phục và bằng chứng. Dùng staging/clone để cố ý gây lỗi, không ngắt hoặc phá DB người dùng.

## 7. Danh sách công việc và điều kiện hoàn tất

P1 là việc phải xử lý trước khi tuyên bố nghiệm thu toàn bộ hoặc cập nhật bản chia sẻ. P2 cải thiện UX/bảo trì/hiệu quả; có thể thu hẹp để kịp hạn nếu không ảnh hưởng yêu cầu. Ước lượng là ngày công, không bao gồm chờ dataset, người chấm, provider hoặc hạ tầng.

| Mã | Ưu tiên / phụ trách | Công việc | Phụ thuộc | Đầu ra và điều kiện hoàn tất | Ước lượng |
| --- | --- | --- | --- | --- | --- |
| REL-01 | P1 · N4 QA/frontend | Chốt baseline commit, sửa hai lỗi Prettier và chạy CI | Không | Format/build/lint PASS; log giữ commit rõ | 0,25 ngày |
| REL-02 | P1 · N1 backend + N3 LLM | Review 5 commit be-eval-final; prompt/fallback/deadline/migration 011 | Baseline và quyết định source release | Merge có kiểm chứng nếu chọn; v2 jobs tương thích; total deadline/lease và migration tests đúng | 0,5–1 ngày |
| FE-01 | P1 · N4 | Request sequence/cancel và scope user/query | REL-01 | Repro `older/newer` hết lỗi; regression đổi account/page/tab/closed view | 0,5–1 ngày |
| FE-02 | P2 · N4 | Bỏ refresh kép, fetch theo tab và invalidation | FE-01 | Đo request trước/sau; không request trùng key; chỉ tải dữ liệu cần | 0,5 ngày |
| FE-03 | P2 · N4 | Tách feature/hooks/API types từ OpenAPI; lazy theo nhu cầu | Regression FE-01 | Feature module nhỏ; compiler bắt drift; bundle/profile chứng minh lợi ích | 1–2 ngày, làm từng phần |
| FE-04 | P2 · N4 | Dialog dùng chung và bàn phím | Không | Test focus/Esc/restore/lồng modal/390px/zoom PASS | 0,5 ngày |
| FE-05 | P2 · N4 + N1 | Feed/search tải tiếp, state/cursor khi quay lại | FE-01 | 51+ fixtures truy cập đủ; giữ context và không duplicate | 0,5–1 ngày |
| ML-01 | P1 · N2 ML | Chốt model và bàn giao provenance/protocol/bundle/runtime | Input ML owner | Gói release có hashes/log tự train; common policy/protocol xác nhận; parity và smoke | 0,5 ngày phối hợp, công train riêng |
| ML-02 | P1 · N2 | Đánh giá test cuối và bias/high-risk | ML-01 + dataset | Metrics đầy đủ, frozen thresholds, mục tiêu đạt hoặc ghi FAIL/giải trình | 1–2 ngày sau bàn giao |
| LLM-01 | P1 · N3 + N1 | Chẩn đoán lỗi HTTP, total deadline, prompt/null scores và retry/fallback | REL-02 | Status/error/request ID đã lọc; cả hai provider lỗi vẫn manual; Celery không bị deadline giết giữa fallback | 0,5–1 ngày |
| LLM-02 | P1 · N3 + người chấm | Pilot rồi bộ chốt/rubric mù và ratings | Policy/model/prompt chốt | Report validity/availability/suitability/all-attempts riêng, không bỏ fail; target 90% có mẫu số | 1–2 ngày + lịch người chấm |
| QA-01 | P1 · N4 + N1 | Content moderation E2E đầy đủ, HTTPS/session/quyền | REL-02, FE-01, test stack | Hai outcome appeal, report, manual review, notification/audit/visibility qua UI | 0,5–1 ngày |
| QA-02 | P1 · N1 | Chạy 271 integration cases và 10 role tests trên stack cô lập; migration paths | Docker sẵn sàng, source/schema chốt | Không SKIP bắt buộc; JUnit/log gắn source; invariants/races/grants đúng | 0,5 ngày + thời gian chạy |
| QA-03 | P1 · N1 + N2 | ML fault/parity, resource guards, input/security boundaries | ML-01 và Redis test | Primary/fallback/recovery, cache/quota nhiều account/process và response errors đúng | 0,5–1 ngày |
| QA-04 | P1 · N1 + N3 | Celery/Redis fault, duplicate/lease/retention races | REL-02, LLM-01 | Job không mất/trùng, không ghi lại nội dung đã redacted, timeout tổng có kiểm soát | 0,5–1 ngày |
| QA-05 | P1 · N4 + N1 | Routing/load/query/soak và baseline tối ưu | ML release + FE-02 + test stack | p95 và outcome đầy đủ theo tải chốt; tìm saturation; cải thiện có before/after | 1 ngày |
| QA-06 | P1 · N4 + moderator tham gia | User study manual/assisted và ba demo cuối | Policy + bản ổn định + người tham gia | Dữ liệu thời gian/chất lượng/workload, giới hạn và demo incident tái hiện được | 0,5–1 ngày + lịch người tham gia |
| OPS-01 | P1 · N1 | Xác minh đúng host/stack, backup-clone-restore-upgrade và khôi phục topology miễn phí | Source/schema chốt, Docker, backup hợp lệ | Local/public health, model/brief/decision smoke và restart dữ liệu giữ; rollback đã thử | 0,5–1 ngày |
| OPS-02 | P1 · N1 | Scheduler/alerts/monitor credentials và SLO vận hành | OPS-01 + người nhận alert | Lần chạy theo lịch thực tế, remote backup mới, alert đã nhận, recovery đo được | 0,5 ngày + chờ một kỳ lịch |
| DOC-01 | P1 · N4 tổng hợp, các owner xác nhận | Hợp nhất trạng thái tài liệu và evidence release | Kết quả các nhóm | Requirements→test→run→report; kiến trúc đúng model, topology; tài liệu không nhận nhầm host/revision | 0,5–1 ngày |

Một số công việc trong bảng cùng dùng một kết quả test hoặc cùng buổi chấm, nên không cộng máy móc mọi ước lượng thành lịch. N1–N4 là vai trò nhóm đã dùng trong tài liệu: backend/vận hành, ML/data, LLM/policy, frontend/QA; cần điền tên người thực hiện vào task khi giao.

## 8. Lộ trình thực hiện

1. **Ngày làm việc 1:** REL-01, FE-01; N1/N3 review branch LLM và quyết định release/schema; N2 chốt đầu vào model/protocol. Xác minh DB/backup trước mọi thay đổi runtime.
2. **Ngày 2–3:** REL-02/LLM-01, FE-02/FE-04, xây content E2E và chạy các stack tích hợp/role/fault. Chỉ bắt đầu đo chất lượng trên version đã pin.
3. **Ngày 3–5:** ML-02, LLM-02, load/query/soak và user study theo lịch người chấm. Xử lý lỗi có tác động lớn rồi chạy lại phần bị ảnh hưởng; không đổi prompt/threshold trong lúc chấm bộ chốt.
4. **Ngày 5–7:** Restore/rollback/off-host, scheduler thực tế và alert, khôi phục bản chia sẻ miễn phí, chạy smoke từ mạng ngoài, hoàn thiện DOC-01 và ba demo.
5. **Sau khi các gate chính ổn định:** FE-03, FE-05 và tối ưu nhỏ dựa trên profile. Việc hoàn thiện feed/search có thể đẩy sớm nếu là phần bắt buộc của demo nhóm.

Ước lượng **5–7 ngày làm việc theo lịch cho nhóm cùng thực hiện**, hoặc lâu hơn nếu thiếu người chấm/dataset/provider. Nếu một người làm toàn bộ thì dự kiến khoảng **10–15 ngày công**, điều chỉnh sau REL-02 và đợt test tích hợp đầu. Đây là khung ưu tiên, không phải cam kết ngày hoàn thành trước khi biết hạn nộp và người thực hiện.

## 9. Tài liệu cần chỉnh và cách giữ bằng chứng

| Vấn đề | Xử lý trong DOC-01 |
| --- | --- |
| PLAN/OPERATIONS giữ nhiều đoạn lịch sử về email, model, deployment, quota và Docker | Một phần trạng thái hiện hành ngắn; chuyển kết quả cũ sang timeline có ngày/revision, giữ báo cáo lịch sử nguyên vẹn |
| `acceptance.csv` còn REQ-03/07 NOT_EVALUATED dù có pilot nhánh khác | Dùng trạng thái pilot có giới hạn và branch/source cụ thể; không nâng thành PASS release hiện tại |
| PLAN1 Task 6 phần evidence và checkbox không thống nhất | Tách đã kiểm clone/migration lịch sử với nghiệm thu release mới còn chờ |
| PLAN1 trộn host E và D, task/backup chưa xác nhận trên máy này | Thêm host/stack/account/time/source/schema cho mỗi snapshot; không suy ra task đã cài từ tên script |
| Bốn link backup local và một link đặc tả không tồn tại trên checkout | Ghi vị trí lưu/evidence manifest và cách lấy artifact; không commit DB/dump/secret để làm link xanh |
| Model architecture khác MiniLM thực tế; F06 payload chỉ job_id | Ghi đúng model được chọn, lookup snapshot qua DB và rationale; Redis nay còn rate limit/cache/lease |
| F01–F10 trong báo cáo LLM khác F01–F14 của kiến trúc | Giữ một bộ ID chính thức; đổi tên checklist LLM để không trùng nghĩa |
| Link log/rating/report rải rác và thiếu artifact của run | Tạo evidence index cho một release; archive JUnit/Playwright traces, ratings, benchmark và recovery artifacts đã lọc |

Link scan đọc 14 Markdown hiện hữu và tìm 5 đích local thiếu; xem `logs/evaluation/audit-20261127/document-links.json`. Sự vắng mặt backup được Git ignore là bình thường; vấn đề cần giải quyết là khả năng truy cập/đối chiếu evidence, không phải đưa dữ liệu thật vào source.

## 10. Gate nghiệm thu

- **G1 Chức năng:** FR-01–09 được ánh xạ và kiểm đủ trên bản cuối; race request React đã sửa; CI format/lint/build/test qua; content appeal đủ hai outcome qua backend thật.
- **G2 Chất lượng:** có ML test report và LLM human evaluation đúng protocol/source; latency đo đúng outcome; user study có dữ liệu. Mục tiêu chưa đạt phải ghi FAIL và giới hạn, không được tuyên bố mọi yêu cầu đạt.
- **G3 Độ tin cậy và quyền:** role/race/fault PostgreSQL/Redis/Celery chạy, không bỏ qua; release/model/policy/prompt truy vết; phục hồi và rollback đầy đủ workflow trên clone.
- **G4 Vận hành:** API public/HTTPS dùng được từ mạng ngoài; biết giới hạn PC/tunnel, backup theo lịch và ngoài host, alert có người nhận; RPO ≤24 giờ và RTO ≤60 phút của checklist DB được đo trong phạm vi đại diện, không suy từ pilot nhỏ.
- **G5 Hồ sơ và bảo vệ:** một release manifest, ma trận 60 mục cập nhật, artifact kiểm chứng truy cập được và ba demo tái hiện. Không cần mua thêm hạ tầng chỉ để hoàn thành hồ sơ.

Ưu tiên giao task đầu tiên: **REL-01 + FE-01**, đồng thời N1/N3 rà soát `be-eval-final` và N2 hoàn thiện bàn giao ML. Sau đó QA-01/02 và OPS-01 quyết định mức sẵn sàng thực tế của bản chia sẻ.
