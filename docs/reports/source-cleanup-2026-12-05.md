# Rà soát và dọn source ngày 05/12/2026

Nhánh `kmt`, base revision `3f4830166efbba76b9016693b01675aa05940353`. Kết quả dưới đây được chạy trên working tree đã chỉnh sửa, tại Windows/Python 3.12 và Docker Linux của máy phát triển. Đây là kiểm chứng local, không phải kết quả deploy hoặc một lượt GitHub Actions mới.

## Thay đổi

- Viết lại README và tách SETUP, ARCHITECTURE, TESTING, OPERATIONS cùng index tài liệu. Bỏ mô tả SMTP/email verification không còn hoạt động; revision kỳ vọng của monitor lấy từ migration head thay vì mặc định `010`.
- Gom lựa chọn provider/model/fallback vào `backend/llm_config.py`, dùng chung cho preflight, job và timeout/recovery. API không còn nhập helper private của worker để kiểm cấu hình fallback.
- Gom thứ tự nhãn vào `backend/labels.py` cho schema, data preparation và training. Không sửa artifact, thresholds, dataset hoặc migration history.
- Tách frontend thành entry, App, posts/conversation, API client và UI dùng chung; dialog spam dùng cùng hook bàn phím/focus với các dialog khác.
- Thống nhất runner integration/race bằng Python dùng được trên Windows/Linux; wrapper PowerShell chỉ chuyển tham số. Bổ sung matrix SQLite/PostgreSQL vào cấu hình CI và kiểm local doc links.
- Loại raw output/tmp và environment thật khỏi Git, build context và source package; giữ snapshot tổng hợp `docs/report/data/evidence.json` trong package. Kiểm cả trường hợp file riêng tư đã vô tình được Git theo dõi.
- Bỏ probe cố định schema `003` và cấu hình release/backup cá nhân không còn tham chiếu sử dụng; kế hoạch theo host/ngày được chuyển vào hồ sơ lịch sử, giữ kết luận và bằng chứng cũ.
- Sửa comparator ML: không thay prediction model thiếu bằng baseline, không chèn kết quả/nhận định cố định. Yêu cầu predictions/metrics cùng hash và thứ tự dataset, đối chiếu metric tổng hợp, bảo toàn output lịch sử và không tự xác nhận seal.

## Kiểm chứng

| Kiểm tra | Kết quả | Evidence/command |
| --- | --- | --- |
| Ruff lint/format | PASS | `python -m ruff check`, `python -m ruff format --check` |
| Python/PowerShell syntax | PASS | AST parse 129 Python source files; PowerShell parser cho các runner |
| Markdown links | PASS | `python scripts/check_docs.py`; audit bổ sung toàn bộ Markdown không còn relative link hỏng |
| Frontend format/TypeScript/Vite | PASS | `npm --prefix frontend run format:check`, `npm --prefix frontend run build` |
| Unit/API cuối | 375 passed; 11 subtests passed; 11 skipped; 283 deselected | `python -m pytest -q --junitxml=.cache/verification/unit-final.xml` |
| PostgreSQL roles | 11 passed | `python scripts/test_pg_roles.py`, container tạm đã dọn |
| SQLite integration/fault/recovery | 17 passed | `python scripts/test_stack.py`; `.cache/verification/integration.xml` |
| PostgreSQL races | 264 passed | `python scripts/test_stack.py --postgres`; `.cache/verification/pg-races.xml` |
| Product browser | 17 passed | Chromium, `playwright test e2e/product.spec.ts` |
| Accounts/moderation browser | 8 passed | `python scripts/test_accounts_e2e.py`, API/DB tạm thật |
| Baseline bundle seal | VERIFIED | `python scripts/model_release.py verify artifacts/current` |
| Baseline offline/HTTP parity | 50/50 PASS, max diff 0.0 | Service loopback tạm, `tests/fixtures/parity_samples_50.txt`; `.cache/verification/parity.csv` |
| Backend image | PASS | Build target `app`, import API/ML và xác nhận không có pytest/Ruff |
| Frontend image/Nginx | PASS | Docker build và `nginx -t` với upstream test |
| Source package | PASS | Gói source thật và kiểm member: không có secret/DB/output, có snapshot báo cáo và runner mới |
| Known private credential scan | PASS | So sánh các file thay đổi với credential đang cấu hình, không in giá trị secret |

Compose validation đạt cho SQLite, PostgreSQL, production, integration, PG races, transformer, demo và Vercel backend. Docker integration/race logs nằm ở `logs/evaluation/integration/` và `logs/evaluation/pg-races/`; runner đã dọn project/volume test. Raw artifacts ở các thư mục ignored, không đưa vào Git.

11 role tests bị skip trong collection unit vì không dùng DSN ứng dụng; đã chạy đạt riêng bằng runner PostgreSQL cô lập. Integration/race đã chạy riêng như bảng trên; live-provider vẫn được deselect. Lượt unit cuối còn một deprecation warning của dependency Starlette/HTTPX, không có test failure; không nâng dependency trong đợt dọn source này.

Chromium ban đầu thiếu revision tương ứng dependency đang cài nên browser tests chưa khởi động được; đã cài browser đúng revision và chạy lại cả hai bộ browser thành công.

## Giới hạn

Không gọi provider LLM thật, không huấn luyện/đổi model, không chạy quality benchmark/human study, không deploy HTTPS/domain và không thực hiện restore production/off-site trên dữ liệu người dùng. Các gate này vẫn cần nghiệm thu theo [PLAN](../PLAN.md) và [DB checklist](../DB_RELEASE_CHECKLIST.md).

Tại thời điểm lập bảng local, workflow CI mới đã kiểm cú pháp và chạy các lệnh tương ứng local, chưa push. Environment riêng tư, DB người dùng, bundle baseline, dependencies lock và migration history được giữ nguyên.

## Theo dõi CI sau khi push

Lượt CI đầu của [PR #15](https://github.com/kmt74/Safe-Space/pull/15) đạt checks, images và PostgreSQL races nhưng phát hiện hai giả định thời gian trong SQLite fault/recovery: suite chạy nhanh chạm budget LLM 10 calls/phút dùng chung, và timeout 40 giây ngắn hơn effective lease 45 giây. Test Compose dùng budget riêng cho mock provider; ca worker recovery lấy timeout từ effective lease cộng khoảng chờ dispatch/startup. Không thay giới hạn production hoặc bỏ assertion phục hồi. Trạng thái nghiệm thu cuối được ghi nhận trên PR và các workflow run tương ứng.
