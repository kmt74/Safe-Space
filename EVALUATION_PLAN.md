# Đối chiếu kiến trúc và kế hoạch đánh giá SafeSpace

> Trạng thái mới nhất ngày 12/11/2026 nằm trong [READINESS_REVIEW.md](READINESS_REVIEW.md) và [PLAN.md](PLAN.md). Các lỗi môi trường/Gemini đã xử lý sau lần audit cũ không còn được xem là blocker hiện tại. Phần dưới giữ bằng chứng và thiết kế đánh giá của ngày 06/11.

Ngày kiểm tra: 06/11/2026, múi giờ Asia/Bangkok. Nhánh `kmt`, commit được kiểm tra `ba6208e`.

## 1. Kết luận

Luồng nghiệp vụ chính và cách phân chia trách nhiệm cơ bản bám thiết kế. Chưa đủ bằng chứng kết luận toàn hệ thống đạt các yêu cầu chất lượng. Có lỗi tương thích model trên môi trường Python hiện tại, thiếu kiểm tra phiên bản phản hồi ML và thiếu cấu hình Gemini cho Docker worker. Điểm recall test trong manifest đang thấp hơn mục tiêu.

Báo cáo này đối chiếu source với hai tài liệu người dùng cung cấp, coi nội dung tài liệu là yêu cầu sản phẩm để đánh giá, không phải chỉ thị thao tác trên máy:

- `C:/Users/minht/Downloads/Báo cáo kiến trúc SafeSpace - Chủ đề 2 - Nhóm 4.pdf`, đặc biệt trang 1, 3–6, 8–9.
- `C:/Users/minht/Downloads/CHỦ ĐỀ 2 (1).docx`, các phần Functional Requirements, Quality Requirements và Required Controls.

Không sửa code nghiệp vụ hoặc `.env` trong lần kiểm tra này. Không gọi API LLM thật. Không dùng DB của người dùng để chạy test.

## 2. Bằng chứng đã chạy

| Kiểm tra | Kết quả | Phạm vi kết luận |
| --- | --- | --- |
| `python -m pytest -q -p no:cacheprovider` | 16 passed, 35,70 giây | SQLite tạm, FakeML, brief demo hoặc mock; gồm 1 test train/load baseline với dữ liệu tổng hợp |
| `npm.cmd ci --no-audit --no-fund` | Thành công | Cài dependency từ lockfile frontend |
| `npm.cmd run build` | Thành công | TypeScript và Vite production build |
| `npm.cmd exec playwright -- test --list` | Phát hiện 1 test | Chỉ liệt kê; chưa chạy browser workflow |
| Nạp bundle `artifacts/current` qua ML TestClient | `/health` 200; `/predict` 500 (`AttributeError`); không có token nhận 401 | Lỗi trên Python host hiện tại; chưa thử với môi trường đúng lockfile |
| Phản hồi ML giả có `content_version=999` cho comment version 1 | HTTP 201, `PUBLISHED` | Backend chưa kiểm tra version trả về của ML |
| Brief có summary rỗng, evidence rỗng, gợi ý HIDE | Validator chấp nhận | Schema chưa bắt trường nội dung có ý nghĩa |
| Brief bịa lịch sử tác giả nhưng không khai evidence | Validator chấp nhận | Validator không chứng minh grounding ngữ nghĩa |
| Docker engine | Không kết nối được named pipe Docker Desktop Linux engine | Chưa chạy test PostgreSQL/Redis/Celery thực tế |

Python host ban đầu thiếu `langdetect`. Để chạy test đã cài riêng `langdetect==1.0.9` và `six` vào thư mục tạm ngoài repo, đưa vào `PYTHONPATH` của tiến trình kiểm tra. Không cài thay phiên bản thư viện ML của máy. Test dùng SQLite tạm do `tests/conftest.py` tạo.

Cấu hình `.env` tại lúc đọc: `ML_MODE=demo`, `LLM_PROVIDER=demo`, `JOB_MODE=local`, DB SQLite. Chưa có Gemini/Anthropic key được cấu hình. Các giá trị secret không được đưa vào báo cáo. Có bundle baseline trong repo không có nghĩa ứng dụng hiện đang sử dụng bundle đó.

## 3. Các phát hiện cần xử lý

### A01 Lỗi tương thích model trên Python host

**Ưu tiên P0 trước đánh giá ML thật. Đã tái hiện.**

Artifact phát cảnh báo được tạo bằng scikit-learn 1.9.1, trong khi Python host dùng 1.5.2. Nạp file không thất bại nên `/health` vẫn 200; `predict_proba` lỗi `LogisticRegression object has no attribute multi_class`. `requirements-lock-windows.txt` và bản Linux đều ghi 1.9.1, nhưng Dockerfile và hướng dẫn cài chính dùng `requirements.txt` có khoảng phiên bản rộng.

Hành động: tạo môi trường đánh giá riêng với dependency tương thích artifact; xác minh lockfile cài được; lưu Python/scikit-learn/numpy/scipy cùng model. Thêm smoke inference khi khởi động và gate gọi `/predict`, không chỉ kiểm tra load file hoặc health. Đây là lỗi môi trường đã quan sát, chưa có bằng chứng bundle cũng lỗi trong môi trường đúng phiên bản.

### A02 Chưa kiểm tra đầy đủ hợp đồng phản hồi ML

**Ưu tiên P0 về tính nhất quán. Đã tái hiện.**

`backend/services.py::analyze` kiểm tra đủ sáu scores, miền giá trị và model version, nhưng bỏ qua `content_version` và `inference_ms` trả về. ML service có trả hai trường này. Thử phản hồi version 999 vẫn publish comment version 1. CAS ở DB chỉ xác minh comment vẫn giữ version đã gửi, chưa chứng minh response thực sự thuộc version đó.

Hành động: định nghĩa response schema; xác minh content version, model/mode và số đo hợp lệ; kết quả sai hợp đồng phải retry giới hạn rồi chuyển `UNANALYZED` và có case thủ công. Thêm test thiếu trường, sai type, boolean scores, NaN/Infinity, sai version và sai model.

### A03 Docker worker chưa nhận cấu hình Gemini

**Ưu tiên P0 nếu nghiệm thu bằng Gemini. Xác nhận từ cấu hình tĩnh.**

`backend/jobs.py` có adapter Gemini nhưng `compose.yml` service worker đặt `env_file: []` và chỉ truyền biến Anthropic. Không có `GEMINI_API_KEY` hoặc `GEMINI_MODEL`. Chỉ điền Gemini vào `.env` chưa đủ để worker Docker nhận được. `.env.example` cũng chưa mô tả hai biến này.

Hành động: truyền rõ hai biến cho worker, cập nhật mẫu cấu hình; thêm config contract test kiểm tra sự hiện diện mà không in secret. Kiểm thử thành công và thiếu key riêng cho từng provider. Không thể dùng kết quả brief demo để xác nhận kết nối Gemini thật.

Việc chọn Gemini tự nó không trái phần mô tả C6 trong PDF: Claude được ghi là một lựa chọn. Sơ đồ trang 3 và README/PLAN vẫn ghi Claude, cần đồng bộ tài liệu nếu chốt Gemini.

### A04 Baseline chưa đạt mục tiêu recall trên test

**Ưu tiên P1 về chất lượng. Kết quả đọc từ manifest, chưa tái tính.**

| Chỉ số | Validation | Test | Đánh giá |
| --- | --- | --- | --- |
| Any-toxic recall | 85,47% | 83,97% | Test thấp hơn mục tiêu 85% |
| Human review rate theo ngưỡng ML | 12,08% | 11,40% | Test dưới giới hạn 30% |
| Macro-F1 | 0,6276 | 0,6376 | Cần so sánh giải pháp thứ hai; đề không đặt ngưỡng F1 cụ thể |
| Micro-F1 | 0,7469 | 0,7393 | Cần so sánh cùng protocol |
| FPR trên bình luận không có nhãn độc hại | 3,37% | 3,39% | Cần thêm lát cắt bias/context |

| Nhãn nguy cơ cao trên test | Recall | False negatives | Support |
| --- | --- | --- | --- |
| severe_toxic | 71,24% | 44 | 153 |
| threat | 58,70% | 19 | 46 |
| identity_hate | 61,03% | 53 | 136 |

`validation_targets_met=true` không phải kết luận đạt trên test. Repo hiện không có CSV train/validation/test để xác minh lại hash hoặc tái tính metrics. Không thấy bundle DistilBERT hoặc báo cáo so sánh baseline với giải pháp đã chọn. Pipeline có hỗ trợ DistilBERT nhưng sự tồn tại của mã training chưa chứng minh đã fine-tune và đánh giá.

Chỉ chọn lại ngưỡng bằng validation. Không sửa ngưỡng dựa trên test hiện tại rồi dùng lại cùng test như bằng chứng độc lập; nếu đã dùng kết quả test để phát triển tiếp, cần chốt protocol đánh giá cuối phù hợp với giảng viên.

### A05 Retry Gemini có thể vượt thời gian sống task

**Ưu tiên P1 về reliability. Rủi ro từ code; chưa fault-test Celery.**

Gemini có tối đa 3 lần HTTP trong một lần `generate`, timeout mỗi lần 40 giây và chờ 2 + 4 giây khi 503. Chuỗi phản hồi 503 chậm có thể vượt soft limit 70 giây/hard limit 80 giây của Celery; lease recovery là 120 giây. HTTPX timeout cũng không phải ngân sách tổng cho toàn job. Một job có tối đa 3 attempts nên số provider calls có thể lên tới 9 trước khi FAILED, chưa tính việc moderator chủ động reset retry.

Hành động: chốt ngân sách tổng, backoff, cách xử lý 429/5xx/timeout và số API calls; bố trí retry ở tầng phù hợp; đo cả thời gian queue và retry. Kiểm tra tham số thinking/structured output với model Gemini thực sự được chọn, không suy ra tương thích chỉ từ tên model mặc định.

### A06 Schema hợp lệ chưa bảo đảm brief phù hợp

**Ưu tiên P1 về REQ-03. Giới hạn đã tái hiện.**

`validate_brief` kiểm tra shape, enum, quote là substring và clause ID tồn tại. Có thể bỏ evidence hoàn toàn, để các trường text rỗng hoặc bịa khẳng định trong summary/assessment mà vẫn qua. Quote có trong nguồn cũng chưa chứng minh điều khoản được áp dụng đúng.

Hành động: kiểm tra nội dung rỗng và yêu cầu bằng chứng theo loại nhận định; ghi tỷ lệ schema, exact quote và clause validity riêng. Chấm grounding/policy/recommendation bằng rubric có người kiểm tra. Không báo “90% brief phù hợp” từ schema pass rate hoặc một LLM judge chưa được hiệu chuẩn.

### A07 Sai khác và khoảng trống khác

- **F14:** PDF mô tả nạp threshold khi triển khai, nhưng `release_config()` đọc manifest mỗi lần phân tích comment. Nên nạp và kiểm tra bundle đồng bộ khi khởi động; test manifest đổi giữa lúc phục vụ và model/backend không cùng version.
- **F06–F07:** message hiện chỉ mang `job_id`, không mang cả case/context như bảng hợp đồng. Job đã lưu trong DB có đủ ID và snapshot nên có thể là đơn giản hóa hợp lệ; cập nhật hợp đồng và kiểm thử idempotency/recovery tương ứng.
- **Brief cho appeal/report:** snapshot chỉ có text, scores, policy và `case_reason`; chưa có lý do appeal/report hay quyết định trước. UI có hiển thị các thông tin này cho moderator. Nếu muốn brief hỗ trợ đánh giá lại, cần chốt context được phép cung cấp và test; chưa kết luận chức năng appeal bị hỏng.
- **E2E đã lệch giao diện:** test đợi heading `Cùng nhau, trò chuyện tốt hơn.` không còn có trong `main.tsx`. Test còn phụ thuộc comment nhất định bị HELD và brief demo chính xác. Cần sửa và tách demo E2E khỏi real-AI E2E trước khi chạy lại; lần này mới liệt kê test, chưa thực thi browser.
- **P95 dashboard:** `/api/stats` dùng `Prediction.duration_ms`; thời gian này không bao phủ toàn request, validation và commit cuối. Không dùng nó để kết luận REQ-07. Benchmark HTTP hiện gộp mọi 201, kể cả `UNANALYZED`, và có thể dừng khi lỗi transport/JSON.
- **Test concurrency hiện tại:** hai quyết định được gửi tuần tự; chưa có hai transaction thực sự chạy cùng lúc trên PostgreSQL. Test pending recovery hiện gọi lại `analyze` trên comment đã xử lý, chưa mô phỏng request chết sau commit PENDING.
- **Quyền moderator:** helper cho cả admin quyết định. Nếu đề hiểu “moderator” là quyền kiểm duyệt thì có thể chấp nhận; nếu yêu cầu role literal moderator, cần chốt và điều chỉnh. `assigned_to` hiện không ngăn moderator khác mở/ra quyết định khi có version mới; CAS tránh ghi đè nhưng không phải exclusive assignment.
- **C9:** có split hashes nhưng chưa có checksum weights, dependency versions, train command/seed/hardware và code revision trong manifest. Chưa kiểm tra runtime hash bundle trước load.
- **Migration:** 001 và 002 đều gọi metadata hiện tại; 001 vì thế thay đổi ý nghĩa khi ORM thay đổi, 002 không thể hiện schema đích tường minh. Cần test DB trống, upgrade DB v001 thực, rollback và phục hồi backup.
- **CI:** chưa có workflow trong `.github` được theo dõi trong repo.

## 4. Luồng đã đối chiếu

| Luồng | Hiện trạng source và test | Cần chứng minh tiếp |
| --- | --- | --- |
| Submit → PENDING → ML → Publish/Hold | Có commit comment trước gọi HTTP, gọi ML ngoài transaction ghi, lưu prediction và routing audit | Contract response đầy đủ, model thật, end-to-end latency |
| ML lỗi → UNANALYZED → manual review | Có retry hai lần, không publish khi ML lỗi; test FakeML lỗi qua | Timeout/HTTP/malformed response thật, service chết, đúng DB PostgreSQL |
| PUBLISHED → report → HELD | Có transaction, dedupe report và tạo/mở lại case; test qua | Report đồng thời với decision, chống report lạm dụng |
| Open case → UNDER_REVIEW → brief nền | Có snapshot/outbox commit rồi dispatcher xử lý; UI polling | Redis/Celery thật, broker restart, task bị mất và worker crash |
| Human decision → status/decision/audit/notification | Có expected_version và transaction; test rollback notification qua | Hai moderator đồng thời, lỗi DB commit, kiểm tra quyền DB worker thật |
| HIDE → appeal → UPHELD/OVERTURNED | Có thêm lịch sử decision và outcome appeal; nhánh OVERTURNED đã test | UPHELD, appeal lặp, loại action không hợp lệ, browser luồng đầy đủ |
| Policy đổi / brief về muộn | Có context version, không áp brief cũ vào visibility; test cơ bản qua | Race policy–decision–worker trên PostgreSQL; truy xuất lịch sử brief cũ |

Đường dữ liệu F01–F05, F08–F10 và F13 có đối ứng trong code. F06–F07 dùng job ID tra DB; F11–F12 có pipeline nhưng chưa có dữ liệu/protocol để tái thực nghiệm. F14 khác cách nạp cấu hình so với mô tả. Chế độ native dùng SQLite + local dispatcher là biến thể phát triển; chỉ Docker mới có C4/C5/C7 đúng stack trong sơ đồ.

## 5. Ma trận kiểm thử theo component

| Component | Kiểm thử tự động cần có | Số đo / bằng chứng |
| --- | --- | --- |
| C1 Web | Auth theo role; trạng thái publish/hold/error; report; appeal; mọi action moderator; stale version 409; brief queued/failed/stale; retry mạng với cùng idempotency key; keyboard/mobile; text chứa HTML/script | Playwright report/trace; assert dữ liệu lưu qua API; không chỉ screenshot hoặc text toast |
| C2 Backend | RBAC theo endpoint và ownership; input boundary/ngôn ngữ; idempotency tuần tự/đồng thời; ML response schema; threshold boundary; policy thiếu; priority high-risk; state transitions; cookie expiry/origin; rollback; audit versions | JUnit; trạng thái DB; 100% ca thuộc hợp đồng bắt buộc qua; không có decision vĩnh viễn từ AI |
| C3 ML service | Load + inference thật; đủ 6 scores hữu hạn; service token; version; text rỗng/1000/1001 ký tự; token limit; không truncation; mode mismatch; cold/warm và concurrency | Scores/raw outputs; p50/p95; lỗi; CPU/RAM; prediction parity với evaluator offline |
| C4 Redis | Mất kết nối trước/sau publish; restart; task delivery lặp; backlog; persistence | Không mất job đã commit; queue chờ có thể hồi phục; moderator vẫn quyết định thủ công |
| C5 Worker | CAS claim; duplicate delivery; retry cạn; worker bị kill khi đang gọi LLM; lease hết hạn; stale context; validation fail; DB ghi kết quả lỗi; quyền ghi giới hạn | Số attempts/API calls; một kết quả có hiệu lực mỗi context; không thay comments/decisions |
| C6 LLM | Mock 200/400/401/429/503/timeout; malformed JSON; empty/blocked/truncated response; quote giả; clause giả; prompt injection; real-provider batch riêng | Availability, schema/quote/clause pass, grounding/policy quality, latency và token/cost nếu có |
| C7 PostgreSQL | Migrations fresh/upgrade/rollback; FK/unique; transaction rollback; concurrent decisions/policy/report; DB unavailable; restart; backup/restore; worker role grants | DB assertions và restore smoke test; không báo thành công khi commit thất bại |
| C8 Training/eval | Schema dataset; labels 0/1; missing/duplicate; split overlap/hash; support nhãn hiếm; seed; threshold chỉ validation; cùng protocol baseline–DistilBERT | Metrics và dự đoán từng mẫu; split hashes; experiment config; phân tích FP/FN |
| C9 Artifacts | Files đủ; labels/order; thresholds/version; weights checksum; dependency compatibility; API–ML parity; bundle hỏng; chọn phiên bản và rollback | Manifest có provenance; smoke prediction sau reload; fail closed khi bundle không tương thích |

## 6. Thiết kế bước đánh giá tự động

Tổ chức thành các tầng độc lập. Các tên file bổ sung bên dưới là đề xuất, chưa được triển khai trong lần audit này.

### Tầng 1 Kiểm tra xác định trên mỗi commit hoặc PR

Chạy unit/API tests với DB tạm, mock ML/LLM; frontend build; contract tests ML/provider; kiểm tra cấu hình Compose và bundle. Chạy E2E demo trên môi trường giả lập riêng. Không dùng secret trả phí hoặc dữ liệu thực trong tầng này.

Thêm regression tests cho A01–A03/A06, token hết hạn, đầy đủ action quyết định, thiếu policy và retry idempotency ở UI. Mục tiêu là kiểm tra hành vi và tính nhất quán; coverage chỉ là chỉ báo tìm chỗ thiếu, không phải chứng minh chất lượng.

### Tầng 2 Tích hợp đúng kiến trúc

Dùng Compose project và DB/volume/cổng riêng cho evaluation. Không chỉ đổi project name vì compose hiện có `name` và host ports cố định; cần override phù hợp. `tests/conftest.py` hiện ép SQLite nên chỉ đặt DATABASE_URL vào pytest chưa biến nó thành test PostgreSQL.

Chạy API → ML service thật → PostgreSQL; API → outbox → Redis → Celery → LLM mock HTTP. Test tắt từng dependency và phục hồi. Dùng barrier để hai request/transaction chạy đồng thời; đối chiếu số decision, prediction, audit, notification sau commit. Không dùng DB nghiệp vụ hiện tại làm benchmark.

### Tầng 3 Đánh giá ML offline và định tuyến online

Đề xuất `scripts/evaluate_model.py` nạp bundle đã chọn, không train lại và không tune ngưỡng. Chạy trên test set chung đã khóa; xác minh hashes trước chạy. Xuất cả metrics và dự đoán từng mẫu để điều tra lỗi.

Định nghĩa cần cố định:

```text
truth_any(i) = có ít nhất một nhãn thật = 1
flag(i) = tồn tại nhãn l sao cho score(i,l) >= threshold(l)
any_toxic_recall = count(truth_any AND flag) / count(truth_any)
ml_review_rate = count(flag) / count(tất cả mẫu)
non_toxic_FPR = count(NOT truth_any AND flag) / count(NOT truth_any)
per_label_FN(l) = count(y_l = 1 AND score_l < threshold_l)
```

Phân biệt `ml_review_rate` với workload thật: workload online còn gồm ML lỗi, policy lỗi, report, appeal và re-review. Report riêng số comment cần người xem và số lần review/decision; một comment có thể được xem nhiều lần.

Bắt buộc: Macro/Micro-F1; P/R/F1/support/FN từng nhãn; recall any-toxic và review rate trên cùng test; nhóm high-risk. Bổ sung FP/FN theo trích dẫn, identity mention trung tính, negation, châm biếm, obfuscation, text ngắn/dài và ngoài ngôn ngữ. Báo cáo support và khoảng tin cậy; không tự đặt mốc recall riêng cho nhãn hiếm thành yêu cầu của đề.

So sánh C3 HTTP với inference offline trên cùng tập nhỏ: scores trong dung sai định trước, cùng threshold/version và routing. Phân biệt mẫu bị API từ chối do độ dài/ngôn ngữ với lỗi phân loại; phải báo coverage/exclusion của tập chung, không âm thầm bỏ mẫu để cải thiện điểm.

### Tầng 4 Đánh giá brief

Đề xuất `scripts/evaluate_briefs.py` và tập case cố định kèm policy version, expected evidence/clause/action hoặc tập action chấp nhận được. Gồm safe-but-reported, direct abuse, threat, quote/negation, identity trung tính, thiếu scores, policy conflict và prompt injection. Chốt cỡ mẫu và hạn mức API trước thực nghiệm; khoảng 100–200 case là điểm khởi đầu thực dụng, chưa mặc nhiên đủ độ tin cậy cho mọi kết luận.

Tự động đo: API success, schema, quote, clause, trường rỗng, metadata/model/policy, job stale, retry, latency và cost. Báo cáo chất lượng trên brief sinh thành công và availability trên tất cả yêu cầu; không loại silently những ca provider lỗi.

Người chấm rubric: summary đúng; evidence từ nguồn; điều khoản áp dụng đúng; gợi ý phù hợp; phân biệt quan sát/nhận định; không khẳng định quan trọng thiếu căn cứ. Một brief chỉ phù hợp khi thỏa tất cả tiêu chí đã chốt. Nên có hai người chấm độc lập, đối chiếu bất đồng và lưu lý do. Có thể dùng LLM judge để sàng lọc sau khi hiệu chuẩn với người chấm; không thay hoàn toàn đánh giá của người như đề yêu cầu.

Mục tiêu REQ-03: >=90% brief phù hợp; tách riêng số ca có khẳng định quan trọng thiếu căn cứ. Schema pass không thay tiêu chí này. Đây là phần bán tự động.

### Tầng 5 Hiệu năng và thử lỗi

Đề xuất `scripts/evaluate_system.py` hoặc mở rộng benchmark hiện có. Đo từ ngay trước HTTP submit đến khi nhận kết quả routing đã commit. Tách mẫu thành PUBLISHED/HELD thành công qua ML, UNANALYZED/fallback, pending, 4xx/429, 5xx, transport timeout. Ghi p50/p95/p99, throughput và tỷ lệ từng loại; không dùng p95 nhanh do fallback để công bố ML đạt yêu cầu.

Khởi đầu smoke nhỏ, sau đó chạy hàng trăm đến hàng nghìn request phù hợp tài nguyên ở các mức concurrency 1/5/10, nhiều lượt; ghi warm-up/cold start, CPU/RAM, mode/model, độ dài text, dependency versions, rate limit và tải. Các mức này là đề xuất thử nghiệm, không phải ngưỡng đề bài.

Rate limit hiện 40 POST/phút/IP/endpoint; chạy tải lớn cần cấu hình đánh giá riêng và báo rõ. Đo brief từ enqueue đến READY/FAILED, đồng thời tách queue wait và worker processing; `BriefJob.duration_ms` hiện chưa bao gồm toàn thời gian chờ queue/retry. Mục tiêu p95 <=3 giây áp dụng classification/routing; không cộng brief vào đường trả kết quả này.

Fault matrix tối thiểu: ML down/slow/schema sai; policy không có; Redis down rồi restart; worker chết sau claim; LLM timeout/429/503/JSON sai; DB mất kết nối trước commit và sau commit; notification insert lỗi; decision trùng; policy đổi khi brief đang chạy. Kiểm tra invariants sau phục hồi, không chỉ HTTP status.

### Tầng 6 Giá trị với moderator

Đề Word yêu cầu so sánh làm thủ công và dùng SafeSpace. Cần thực nghiệm người dùng: case có quyết định tham chiếu, chia điều kiện/cân bằng thứ tự để tránh hiệu ứng đã đọc case; đo thời gian/ca, độ đúng quyết định, sai sót nghiêm trọng, workload và mức sửa/bác gợi ý AI. Có thể tự động thu log và thống kê; không thể suy ra giá trị người dùng từ pytest/F1 hoặc thời gian HTTP.

## 7. Tiêu chí báo cáo kết quả

| Yêu cầu | Điều kiện / bằng chứng cuối | Hiện trạng |
| --- | --- | --- |
| REQ-01 | Sáu nhãn, metrics đầy đủ, model tự train, so sánh baseline/giải pháp | Có pipeline và manifest baseline; chưa tái kiểm chứng; recall test đang dưới mục tiêu |
| REQ-02 | Recall any-toxic >=85% và review <=30% trên test chung; rare-label analysis | Manifest chỉ đạt điều kiện review rate; chưa xác minh protocol chung |
| REQ-03 | >=90% brief được người chấm xác nhận; không khẳng định quan trọng thiếu căn cứ | Chưa đánh giá LLM thật; validator có giới hạn đã tái hiện |
| REQ-04 | Mọi quyết định vĩnh viễn do người có quyền; appeal và re-review hoạt động | Source/test cơ bản có; cần kiểm tra role interpretation và tích hợp thực |
| REQ-05 | Controlled fallback, không mất comment đã commit, không coi lỗi ML là safe | Unit workflow có; fault injection distributed chưa chạy |
| REQ-06 | RBAC/ownership; actor/reason/content/model/threshold/policy truy vết được | Có nhiều test; thiếu hợp đồng version response và bằng chứng concurrency PostgreSQL |
| REQ-07 | p95 <=3 giây trong môi trường/tải chung; brief đo riêng | Chưa đo hợp lệ |
| Product value | Thời gian và lỗi quyết định manual vs assisted; workload | Chưa có nghiên cứu người dùng |

Các mốc recall/review/brief/latency là mục tiêu chất lượng theo tài liệu; human oversight, quyền và khả năng appeal là ràng buộc hành vi. Không tự đặt thêm ngưỡng F1 hoặc ngưỡng recall nhãn hiếm để tuyên bố do đề yêu cầu.

Mỗi kết quả dùng PASS / FAIL / NOT_RUN / BLOCKED, ghi rõ phạm vi. Không gộp 16 test xanh và nhiều hạng mục chưa chạy thành một phần trăm “chất lượng hệ thống”. Test pass rate, ML quality và LLM quality là các đại lượng khác nhau.

## 8. Thứ tự triển khai

1. Xử lý A01/A02/A03: khóa môi trường model, response contract và cấu hình provider; sửa E2E đã lệch UI.
2. Chốt policy/dataset/splits chung và environment evaluation riêng; giữ nguyên test set cuối.
3. Thêm tầng CI xác định: unit/API/contract/build và demo E2E.
4. Thêm evaluator offline chỉ đọc bundle/test; so sánh baseline và DistilBERT, xuất dự đoán từng mẫu và lát cắt.
5. Chạy tích hợp PostgreSQL/Redis/Celery thật với provider mock; fault injection và concurrent transactions.
6. Chạy batch brief provider thật có ngân sách, chấm rubric; đo latency và workload tách biệt.
7. Chạy nghiên cứu moderator và tổng hợp acceptance report; công bố mọi mục chưa đạt/chưa chạy.

Lệnh hiện có, sau khi chuẩn bị đúng môi trường:

```powershell
# Python của môi trường đánh giá riêng đã cài dependency tương thích bundle
python -m pytest -q --junitxml=logs/evaluation/pytest.xml
cd frontend
npm.cmd ci
npm.cmd run build
# Chỉ chạy sau khi sửa E2E và dựng stack demo đánh giá riêng
npm.cmd exec playwright -- test
```

Không chạy `training/train.py` mỗi lần CI để “đánh giá model phát hành”; test synthetic training hiện có chỉ kiểm tra pipeline. Không ghi đè `artifacts/current` hoặc dữ liệu split trong quá trình evaluation.

Đề xuất output mỗi lần đánh giá trong thư mục bỏ qua Git `logs/evaluation/<run_id>/`: `run.json` (commit/config/hardware/dependency/hash), `junit.xml`, `ml_metrics.json`, `predictions.csv`, `behavioral_results.csv`, `brief_checks.jsonl`, `human_ratings.csv`, `latency.json`, `fault_results.json`, và `acceptance.md`. Không đưa key/cookie hoặc dữ liệu cá nhân không cần thiết vào output. Gate trả mã lỗi cho kiểm thử bắt buộc thất bại; báo riêng mục tiêu chất lượng FAIL và kiểm tra chưa chạy.

## 9. Tài liệu kỹ thuật kiểm chứng thêm

- [scikit-learn model persistence](https://scikit-learn.org/stable/model_persistence.html): môi trường phục vụ cần tương thích môi trường train; khác phiên bản không được bảo đảm hỗ trợ. Phù hợp với lỗi A01 đã quan sát.
- [scikit-learn threshold tuning](https://scikit-learn.org/stable/modules/classification_threshold.html): tách việc học model và chọn ngưỡng; sử dụng tập validation phù hợp cho tuning.
- [Celery tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html): task idempotency, acknowledgment, retry và giới hạn thời gian cần được thiết kế/kiểm thử cùng nhau.
