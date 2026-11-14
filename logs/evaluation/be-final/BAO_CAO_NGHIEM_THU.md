# BÁO CÁO NGHIỆM THU KỸ THUẬT BACKEND (Bản Hoàn Chỉnh)
## Dự án: Safe-Space — Hệ Thống Kiểm Duyệt Nội Dung Đa Tầng

**Phạm vi nghiệm thu:** BE-04 (Recovery/Rollback/Parity), BE-05 (Production Readiness), BE-06 (PostgreSQL Multi-Role Security), BE-03 (Concurrency)  
**Thời điểm nghiệm thu:** 14/11/2026  
**Môi trường thực thi:**
- Hệ điều hành: Windows 11, Python 3.13.14 (venv `.venv/python313`)
- Cơ sở dữ liệu: PostgreSQL 16 Alpine cô lập chạy trên Docker Compose (`compose.yml` + `compose.ports.yml`), volume riêng biệt, hoàn toàn tách biệt khỏi môi trường phát triển SQLite hay production.
- Services đi kèm: Redis 7 Alpine, Celery Worker, Fast ML Service (baseline), FastAPI REST Backend.
- Git Commit: `7fc3ea2` (nhánh `main`, trạng thái working tree: **CLEAN**, zero uncommitted changes).
- **Về nhánh làm việc:** Nhánh hiện tại là `main` do Pull Request #1 (`kmt74/ngot`) đã merge toàn bộ module ML vào `main` tại commit `b3bd053`. Nhánh `origin/kmt` (ở commit `5a80022`) là nhánh gốc trước khi merge.

---

## 1. Bảng Trạng Thái Ticket Theo Chuẩn Kế Hoạch

| Ticket | Trạng thái | Phạm vi đánh giá | Việc còn lại để hoàn tất |
| :--- | :---: | :--- | :--- |
| **BE-06** | **DONE (local PG)** | 3 role tách biệt theo `roles.sql`, phân quyền theo cột, test quyền 6/6 passed, smoke qua 3 role, quyền bảo toàn sau restore | Chưa kiểm chứng trên production host |
| **BE-04** | **REVIEW** | 7/7 ca REC đạt trên baseline; REC-06 đã chứng minh code commit cũ `7baec88` chạy tương thích trên DB 003; REC-05 mở rộng 50 câu mẫu | Chờ bundle DistilBERT (ML-04) từ Người 2 để lặp lại REC-04/05/07 |
| **BE-05** | **WAITING_INPUT** | 0/7 ca trên host đích; 3/7 ca kiểm chứng local (DEP-03, DEP-05, DEP-06); runbook deploy/rollback hoàn tất | Chờ máy chủ, domain, DNS, người vận hành, storage backup, webhook |
| **BE-03** | **DOING** | 4/7 ca RACE đã kiểm chứng trên PostgreSQL thật (RACE-01, RACE-04, RACE-05, RACE-07) | 3 ca còn lại (RACE-02, RACE-03, RACE-06) ghi nhận `NOT_RUN` |

---

## 2. Kết Quả Test Suite & Kiểm Tra Cảnh Báo

### 2.1. Toàn bộ test suite — 97 passed, 0 failed, 2 warnings
**Lệnh thực thi:**
```powershell
$env:SS_PG_OWNER_URL = "postgresql://ss_owner:<password>@127.0.0.1:5432/safespace"
$env:SS_PG_API_URL   = "postgresql://ss_api:<password>@127.0.0.1:5432/safespace"
$env:SS_PG_WORKER_URL= "postgresql://ss_worker:<password>@127.0.0.1:5432/safespace"
pytest -q
```
**Kết quả:** `97 passed, 2 warnings in 165.83s` (lưu tại `logs/evaluation/be-final/pytest_full.txt`).

**Phân tích 2 warnings ghi nhận:**
1. *Warning 1 (Thư viện ngoài):* `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated` phát sinh từ `fastapi/testclient.py`.
2. *Warning 2 (ML Comparator):* `UserWarning: This pattern is interpreted as a regular expression...` trong `scripts/compare_models.py:119` từ module ML.
*Không có bất kỳ cảnh báo nào từ mã nguồn xử lý backend lõi.*

**Cơ cấu chi tiết 97 tests:**
- `tests/test_workflows.py`: 15 tests (luồng submit, case, brief, decision, appeal, audit)
- `tests/test_product_hardening.py`: 13 tests (lease, retry, dedupe, security headers)
- `tests/test_gemini.py`: 12 tests (adapter Gemini, schema validation, timeout, mock)
- `tests/test_evaluator.py`: 20 tests (evaluator ML từ PR #1)
- `tests/test_data_validator.py`: 18 tests (data validator ML từ PR #1)
- `tests/test_comparator.py`: 5 tests (so sánh baseline và DistilBERT từ PR #1)
- `tests/test_parity_check.py`: 3 tests (unit test script parity)
- `tests/test_training.py`: 1 test (pipeline training baseline)
- `tests/test_rec04_bundle_integrity.py`: **4 tests** (hồi quy 4 ca bundle hỏng: sửa threshold, giả mạo model bytes, file lạ, thiếu file)
- `tests/integration/test_db_roles.py`: **6 tests** (kiểm tra phân quyền 3 role PostgreSQL thật)

### 2.2. Kiểm tra mã nguồn (`git diff --check`)
- Lệnh: `git diff --check`
- Kết quả: Exit code 0 (không còn trailing whitespace hay conflict markers trên toàn bộ repo).

---

## 3. Phân Quyền Cơ Sở Dữ Liệu PostgreSQL (BE-06 — DONE trên local PG)

Chi tiết đối chiếu chính xác theo `deploy/postgres/roles.sql` (báo cáo đầy đủ tại `logs/evaluation/be-final/pg_permissions.md`):

| Role | Quyền cấp thực tế | Quyền bị từ chối (Least Privilege) |
| :--- | :--- | :--- |
| **`ss_owner`** | DDL đầy đủ, DML đầy đủ trên schema `public` | Chỉ dùng trong container migration, không dùng trong runtime |
| **`ss_api`** | SELECT tất cả bảng; INSERT trên các bảng nghiệp vụ; UPDATE giới hạn cột: `comments(status)`, `users(password_hash)`, `policies(name)`, `review_cases(status, version...)`, `appeals(outcome)`, `notifications(read)`, `outbox(last_sent)` | **CẤM UPDATE `comments.text` và `comments.author_id`**;<br>**CẤM UPDATE/DELETE trên `decisions` và `audit`** (bất biến);<br>**CẤM DDL**. |
| **`ss_worker`** | **CHỈ ĐƯỢC SELECT TRÊN 2 BẢNG:** `review_cases`, `brief_jobs`;<br>UPDATE trên `brief_jobs` (cột status, attempts, lease, updated, result, error, model, duration_ms) | **CẤM TRUY CẬP (không có SELECT/INSERT/UPDATE/DELETE) trên các bảng nhạy cảm:** `users`, `sessions`, `comments`, `policies`, `decisions`, `audit`, `notifications`;<br>**CẤM DDL**. |

**Bằng chứng kiểm tra quyền:**
- `tests/integration/test_db_roles.py`: Đạt **6 passed, 0 skipped** (lưu tại `logs/evaluation/be-final/pg_roles_pytest.txt`).
- Xác nhận sau khi backup và restore vào DB mới `safespace_restored`: Quyền phân cột vẫn được bảo toàn (`has_column_privilege` cho `comments.text` = `f`, `comments.status` = `t`), test quyền 6/6 passed, workflow smoke đạt PASS (7.579s).

---

## 4. Phục Hồi, Nâng Cấp & Rollback (BE-04 — REVIEW)

Báo cáo chi tiết từng lệnh và dữ liệu lưu tại `logs/evaluation/be-final/restore_report.md`:

| Mã | Hạng mục | Phương pháp & Bằng chứng thực tế | Trạng thái |
| :--- | :--- | :--- | :---: |
| **REC-01** | Fresh install | Schema `003` khởi tạo hoàn chỉnh trên cả SQLite và PostgreSQL | **PASS** |
| **REC-02** | Incremental upgrade 001→002→003 | Script `test_upgrade_path.py` nâng cấp tuần tự có chèn dữ liệu; 0 bản ghi bị mất, 6 chỉ mục mới được tạo đúng | **PASS** |
| **REC-03** | Backup & Restore | - SQLite: 4 ca biên PASS (chuẩn, từ chối đè, phát hiện 1-byte hỏng, cô lập RPO).<br>- PostgreSQL: dump/restore vào `safespace_restored`, bảo toàn phân quyền cột, test quyền 5/5, smoke PASS (7.579s). | **PASS** |
| **REC-04** | Chặn bundle ML hỏng / giả mạo | Vá `thresholds_sha256` trong `releases.py`. **4 ca kiểm thử** (1: sửa threshold, 2: giả mạo bytes model.joblib, 3: thêm file lạ, 4: xóa file model) đều bị chặn bởi `load_release()` và trả HTTP 503 trên `/health` và `/predict`. Test hồi quy lưu riêng tại `logs/evaluation/be-final/rec04_regression.txt`. | **PASS (baseline)** |
| **REC-05** | Offline–HTTP Parity | Script `parity_check.py` chạy trên **50 câu mẫu đa dạng** (`data/parity_samples_50.txt`: tục tĩu, đe dọa, obfuscation, sarcasm, identity, song ngữ). Sai số cực đại `max_abs_diff = 1.38e-17 <= 0.0001`. Lưu tại `logs/evaluation/be-final/parity.csv`. | **PASS (50 mẫu, baseline)** |
| **REC-06** | Rollback Code | Tạo worktree `old-7baec88` từ commit cũ `7baec88`. Chạy API cũ trỏ vào database schema revision `003`. Endpoint `/api/health` trả 200, đăng nhập 200, đăng bài 201 và tạo case tương thích schema. **Giới hạn được ghi nhận:** (a) API cũ chạy trên SQLite (config mặc định), chưa thử với PostgreSQL + 3-role grants; (b) ML ở demo mode, không có brief/decision/notification đầy đủ. Lưu tại `logs/evaluation/be-final/rec06_rollback_code.txt`. | **PASS (một phần: schema 003 tương thích; chưa kiểm chứng trên PG 3-role)** |
| **REC-07** | Rollback Model | Bundle A `release_id: 4a4350c0…` (sealed sau khi ML container restart cập nhật `thresholds_sha256` vào manifest; đây là release_id hiện tại và hợp lệ). Bundle B `release_id: b5496dcb…` (tạo qua `scripts/model_release.py prepare + seal`). Kích hoạt hoàn nguyên từ B về A; hash model, tokenizer và threshold khớp 100% bản A; smoke workflow chạy tốt sau rollback. | **PASS (baseline)** |

*Lưu ý:* Các hạng mục mô hình (REC-04, REC-05, REC-07) đạt chuẩn trên baseline và sẵn sàng lặp lại ngay khi Người 2 bàn giao bundle DistilBERT (ML-04).

---

## 5. Xử Lý Tranh Chấp Đồng Thời (BE-03 — DOING: 4/7 ca PASS)

Script kiểm thử: `scripts/test_pg_races.py` sử dụng `threading.Barrier` kết nối đồng thời qua HTTP tới FastAPI chạy trên PostgreSQL 16 cô lập (log lưu tại `logs/evaluation/be-final/pg_races.txt`):

| Mã | Ca kiểm thử đồng thời | Bằng chứng thực tế | Trạng thái |
| :--- | :--- | :--- | :---: |
| **RACE-01** | Decision – Decision (2 mod cùng quyết định 1 case) | 30/30 vòng: đúng 1 request HTTP 200 (thành công) và 1 request HTTP 409 (xung đột phiên bản). Đúng 1 bản ghi decision trong DB. | **PASS** |
| **RACE-02** | Policy update – Decision | Chưa thực hiện kịch bản song song | **NOT_RUN** |
| **RACE-03** | User report – Decision | Chưa thực hiện kịch bản song song | **NOT_RUN** |
| **RACE-04** | Appeal lặp (Tác giả bấm appeal đồng thời) | 30/30 vòng: đúng 1 request HTTP 200 và 1 request HTTP 409. Không tạo appeal trùng lặp. | **PASS** |
| **RACE-05** | Case closed & stale version rejection | 10/10 vòng: Cố tình gửi decision với expected_version cũ hoặc trên case đã CLOSED đều bị chặn với HTTP 409 Conflict. | **PASS** |
| **RACE-06** | Quyền / ownership / claim conflict | Chưa thực hiện kịch bản song song | **NOT_RUN** |
| **RACE-07** | Truy vết sau race (Audit, Notification, Decision) | 30/30 vòng: Với quyết định thắng ở RACE-01, kiểm tra có đúng 1 decision record, đúng 1 audit log `MODERATOR_DECISION`, và đúng 1 notification gửi tác giả. | **PASS** |

---

## 6. Sẵn Sàng Triển Khai Sản Xuất (BE-05 — WAITING_INPUT)

**Đánh giá tổng quát:** **0/7 ca trên host đích; 3/7 ca đã kiểm chứng cục bộ**. Chi tiết tại `logs/evaluation/be-final/deploy_report.md`:

| Mã | Hạng mục | Hiện trạng thực tế | Trạng thái |
| :--- | :--- | :--- | :---: |
| **DEP-01** | HTTPS, redirect 301, Secure Cookies | Caddyfile và Nginx đã cấu hình; `compose.production.yml` hợp lệ. Chưa có host và domain thật. | **WAITING_INPUT** |
| **DEP-02** | Smoke trên domain thật + 403 cho user thường | Script `smoke_workflow.py` đã PASS trên local. Chưa có domain production. | **WAITING_INPUT** |
| **DEP-03** | Restart stack không mất dữ liệu/job pending | Đã kiểm chứng trên stack local: Volume PostgreSQL và Redis persistent bảo toàn trạng thái sau restart. | **PASS (local only)** |
| **DEP-04** | Cron backup off-site + diễn tập restore | Quy trình pg_dump/restore đã PASS tại REC-03. Cần storage bucket và cron script trên host do người vận hành cấu hình. | **WAITING_INPUT** |
| **DEP-05** | Rollback deploy theo runbook | Runbook 6 bước hoàn nguyên git tag và downgrade DB đã sẵn sàng. Chưa diễn tập trên host production thật. | **PASS (runbook, local DB downgrade)** |
| **DEP-06** | Tắt demo seed, tắt đăng ký public | `DEMO_SEED=false`, `REGISTRATION_ENABLED=false` trong `compose.production.yml`. `backend/seed.py` ném `RuntimeError` nếu `ENV=production`. | **PASS (local config/code)** |
| **DEP-07** | Giám sát, cảnh báo, người vận hành | Endpoint `/health` và `/api/ops` sẵn sàng. Chưa cấu hình webhook và chưa chỉ định người vận hành. | **WAITING_INPUT** |

---

## 7. Danh Mục Hồ Sơ Bàn Giao (Artifacts)

Tất cả báo cáo và log kiểm thử được lưu trữ tập trung tại `logs/evaluation/be-final/`:

| Artifact | Đường dẫn tương đối | Mô tả nội dung |
| :--- | :--- | :--- |
| Báo cáo tổng thể | `logs/evaluation/be-final/BAO_CAO_NGHIEM_THU.md` | Bản báo cáo nghiệm thu kỹ thuật hoàn chỉnh |
| Ma trận quyền PostgreSQL | `logs/evaluation/be-final/pg_permissions.md` | Role × Bảng/Cột theo `roles.sql`; output `test_db_roles.py` |
| Báo cáo phục hồi & rollback | `logs/evaluation/be-final/restore_report.md` | REC-01..07; race tests; runbook rollback |
| Báo cáo triển khai sản xuất | `logs/evaluation/be-final/deploy_report.md` | DEP-01..07; runbook deploy; checklist WAITING_INPUT |
| Parity CSV (50 mẫu) | `logs/evaluation/be-final/parity.csv` | 50 câu kiểm thử đa dạng; `max_abs_diff = 1.38e-17` |
| Parity TXT log | `logs/evaluation/be-final/parity.txt` | JSON output `parity_check.py` |
| Test quyền PostgreSQL log | `logs/evaluation/be-final/pg_roles_pytest.txt` | 6/6 passed (9.03s) |
| Test hồi quy REC-04 log | `logs/evaluation/be-final/rec04_regression.txt` | 4/4 passed (5.36s) |
| Rollback code REC-06 log | `logs/evaluation/be-final/rec06_rollback_code.txt` | Smoke test trên worktree commit `7baec88` |
| Race tests log | `logs/evaluation/be-final/pg_races.txt` | RACE-01, 04, 05, 07 passed trên PostgreSQL thật |
| Rollback model REC-07 log | `logs/evaluation/be-final/rec07_rollback_model.txt` | Bundle A `4a4350c0…` / Bundle B `b5496dcb…`, PASS |
| Full pytest log | `logs/evaluation/be-final/pytest_full.txt` | 97/97 passed (165.83s) |
| Smoke PostgreSQL | `logs/evaluation/be-final/smoke_pg.txt` | PASS trong 9.962s |
| Smoke sau restore | `logs/evaluation/be-final/smoke_pg_restored.txt` | PASS trong 7.579s |
| Commit hash & status | `logs/evaluation/be-final/commit.txt` | Commit `7fc3ea2`, clean working tree |
| Kế hoạch dự án cập nhật | `PLAN.md` | Đồng bộ trạng thái các ticket Backend |
