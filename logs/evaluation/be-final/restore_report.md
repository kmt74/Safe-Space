# Báo Cáo Phục Hồi, Rollback & Parity (BE-04 / BE-06 / BE-03)

**Thời điểm thực hiện:** 14/11/2026  
**Môi trường:** Python 3.13.14 (Windows) & Docker Compose (PostgreSQL 16 Alpine cô lập, Redis 7 Alpine, Celery Worker, ML Service)  
**Tập artifact liên quan:** `logs/evaluation/be-final/parity.csv`, `logs/evaluation/be-final/smoke_pg.txt`, `logs/evaluation/be-final/smoke_pg_restored.txt`, `logs/evaluation/be-final/pg_roles_pytest.txt`, `logs/evaluation/be-final/rec06_rollback_code.txt`, `logs/evaluation/be-final/pg_races.txt`  
**Trạng thái Git:** Commit sạch `7fc3ea2` trên nhánh `main`

---

## 1. Bảng Tổng Hợp Kiểm Thử REC-01 Đến REC-07 (BE-04)

| Mã | Hạng mục | Tóm tắt kiểm tra | Lệnh thực hiện | Kết quả thực tế | Trạng thái |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **REC-01** | Fresh install | Khởi tạo mới schema từ đầu trên cả SQLite và PostgreSQL | `python scripts/init_db.py`<br>`alembic upgrade head` | Hoàn tất migration 003; 10 bảng khởi tạo đầy đủ; grants role áp thành công. | **PASS** |
| **REC-02** | Incremental upgrade | Nâng cấp tuần tự `001` → `002` → `003` trên database có sẵn dữ liệu | `python scripts/test_upgrade_path.py` | Áp dụng từng migration, chèn dữ liệu mốc; toàn bộ bản ghi người dùng, comment, case, like được giữ nguyên; **6 index** mới được tạo hợp lệ. | **PASS** |
| **REC-03** | Backup & Restore | Sao lưu và khôi phục trên cả SQLite (4 ca biên) và PostgreSQL (pg_dump/restore + role check + smoke) | `python scripts/test_sqlite_backup_cases.py`<br>`docker exec postgres pg_dump / pg_restore`<br>`pytest tests/integration/test_db_roles.py`<br>`python scripts/smoke_workflow.py` | - SQLite: cấm ghi đè output, phát hiện 1-byte hỏng, cô lập giao dịch RPO.<br>- PostgreSQL: dump/restore vào `safespace_restored`, bảo toàn quyền phân cột, `test_db_roles.py` đạt **6/6**, workflow smoke PASS (7.579s). | **PASS** |
| **REC-04** | Bundle hỏng / sai lệch | Phát hiện bundle ML bị can thiệp (4 ca: sửa threshold, giả mạo bytes model, file lạ, thiếu file) | `pytest tests/test_rec04_bundle_integrity.py` | **4 ca** đều bị chặn bởi `thresholds_sha256` và checksum trong `load_release()`, trả HTTP 503 trên `/health` và `/predict` (xác nhận qua TestClient). Ca 1: `Threshold checksum mismatch`. Ca 2: `Artifact checksum mismatch` (giả mạo bytes vào `model.joblib`). Ca 3 & 4: `Seal the complete model bundle`. Test hồi quy lưu riêng tại `logs/evaluation/be-final/rec04_regression.txt` (**4 passed**, 5.36s). *(Xác nhận trên baseline, lặp lại khi có bundle DistilBERT)*. | **PASS (trên baseline)** |
| **REC-05** | Offline–HTTP Parity | Đối chiếu điểm số dự đoán giữa code offline và endpoint HTTP `/predict` trên 50 câu mẫu đa dạng | `python scripts/parity_check.py --base-url http://localhost:8001 --file data/parity_samples_50.txt --output logs/evaluation/be-final/parity.csv` | Kiểm thử 50 câu (tiếng Việt/Anh, ngắn/dài, tục tĩu, đe dọa, obfuscation, sarcasm, identity). Sai số cực đại `max_abs_diff = 1.38e-17 <= 0.0001`. Cùng `release_id`. *(Xác nhận trên baseline; khi chuyển sang DistilBERT sai số sẽ khác 0 do float/padding)*. | **PASS (50 mẫu, baseline)** |
| **REC-06** | Rollback Code | Chạy code phiên bản cũ (`7baec88`) trên database đã ở schema revision `003` | `git worktree add ..\old-7baec88 7baec88`<br>`python scripts/test_rec06_old_code.py` | Khởi chạy API từ worktree commit `7baec88` trỏ vào DB revision 003. Endpoint `/api/health` trả 200 OK, đăng nhập tác giả 200 OK, đăng bình luận thành công 201 Created và khởi tạo case kiểm duyệt tương thích schema. Log lưu tại `logs/evaluation/be-final/rec06_rollback_code.txt`. **Giới hạn được ghi nhận:** (a) chạy trên SQLite (config mặc định của commit cũ), chưa thử với PostgreSQL + 3-role grants; (b) ML ở demo mode, không có brief/decision/notification đầy đủ. | **PASS (một phần: schema 003 tương thích; chưa kiểm chứng trên PG 3-role)** |
| **REC-07** | Rollback Model | Hoàn nguyên bundle model từ phiên bản B về A | `python scripts/test_model_rollback.py` | **Bundle A** `release_id: 4a4350c0…` — đây là release_id sau khi ML container được restart cùng manifest đã cập nhật `thresholds_sha256` (hash thay đổi so với `14e0e473` trước khi seal). **Bundle B** `release_id: b5496dcb…` — tạo qua `scripts/model_release.py prepare + seal`. Hoàn nguyên tức thời qua `MODEL_BUNDLE_DIR`; hash model, tokenizer và threshold khớp 100% bản A; parity và smoke sau rollback đạt PASS. *(Xác nhận trên baseline, lặp lại khi có bundle DistilBERT)*. | **PASS (trên baseline)** |

---

## 2. Chi Tiết Thực Hiện Các Ca Kiểm Thử

### 2.1. REC-02: Nâng Cấp Tuần Tự (001 → 002 → 003)
Script kiểm thử: `scripts/test_upgrade_path.py`
- Khởi tạo DB SQLite tạm thời tại `logs/evaluation/be-final/upgrade.db`.
- **Bước 1 (001):** `alembic upgrade 001`. Chèn 1 policy, 1 user, 1 comment, 1 case, 1 decision theo schema 001. Lưu snapshot `upgrade_001.db`.
- **Bước 2 (002):** `alembic upgrade 002`. Thêm bảng `comment_likes`. Chèn 1 bản ghi like. Lưu snapshot `upgrade_002.db`.
- **Bước 3 (003):** `alembic upgrade head`. Bổ sung **6 chỉ mục** phục vụ phân trang và query: `ix_comments_author_created`, `ix_cases_queue`, `ix_briefs_case_created`, `ix_notifications_owner_created`, `ix_audit_actor_created`, `ix_decisions_actor_created`.
- **Xác minh:** Kiểm tra số lượng dòng sau mỗi bước. Toàn bộ các bảng bảo toàn số dòng chính xác 100%, không phát sinh lỗi schema mismatch.

### 2.2. REC-03: Backup & Restore Toàn Diện

#### SQLite (4 ca kiểm thử biên):
Script thực hiện: `scripts/test_sqlite_backup_cases.py`
1. **Ca 1 (Sao lưu & khôi phục chuẩn):** Tạo backup `backup1.db`, khôi phục ra `restore1.db`. `PRAGMA integrity_check` trả về `ok`, số bản ghi khớp tuyệt đối.
2. **Ca 2 (Từ chối ghi đè):** Khôi phục trỏ vào file đã tồn tại không có cờ overwrite -> Ném `RuntimeError: Destination file already exists`.
3. **Ca 3 (Phát hiện backup bị hỏng):** Sửa ngẫu nhiên 1 byte trong file backup -> Lệnh restore phát hiện lỗi tính toàn vẹn, ném exception và từ chối áp dụng.
4. **Ca 4 (RPO & Cô lập giao dịch):** Chèn dữ liệu mới sau thời điểm snapshot. Khôi phục DB kiểm tra: chỉ chứa dữ liệu đến đúng thời điểm checkpoint, không rò rỉ dữ liệu dở dang.

#### PostgreSQL (pg_dump, pg_restore, Phân Quyền & Smoke):
1. Xuất dump nhị phân nén bằng quyền migration owner:
   ```bash
   docker compose -f compose.yml -f compose.ports.yml exec -T postgres pg_dump -U ss_owner -Fc safespace -f /tmp/ss.dump
   ```
2. Khởi tạo database mới `safespace_restored` bằng tài khoản bootstrap `safespace` (vì `ss_owner` tuân thủ Least Privilege, không có quyền `CREATEDB`):
   ```bash
   docker compose -f compose.yml -f compose.ports.yml exec -T postgres createdb -U safespace -O ss_owner safespace_restored
   ```
   *Lưu ý bảo mật:* Tài khoản bootstrap `safespace` chỉ dùng trong thao tác quản trị hạ tầng, không bao giờ xuất hiện trong cấu hình runtime container của API hay Worker.
3. Khôi phục schema, dữ liệu và phân quyền:
   ```bash
   docker compose -f compose.yml -f compose.ports.yml exec -T postgres pg_restore -U ss_owner -d safespace_restored /tmp/ss.dump
   ```
4. Xác minh quyền cột sau khôi phục:
   ```sql
   SELECT has_column_privilege('ss_api', 'comments', 'text', 'UPDATE');    -- Trả về: 'f' (Chính xác)
   SELECT has_column_privilege('ss_api', 'comments', 'status', 'UPDATE');  -- Trả về: 't' (Chính xác)
   ```
5. Chạy test quyền DB trên database vừa khôi phục:
   ```powershell
   $env:SS_PG_OWNER_URL="postgresql://ss_owner:<password>@127.0.0.1:5432/safespace_restored"
   $env:SS_PG_API_URL="postgresql://ss_api:<password>@127.0.0.1:5432/safespace_restored"
   $env:SS_PG_WORKER_URL="postgresql://ss_worker:<password>@127.0.0.1:5432/safespace_restored"
   pytest -v tests/integration/test_db_roles.py
   # Kết quả: 6 passed, 0 skipped
   ```
6. Chuyển cấu hình API và Worker sang database khôi phục và chạy smoke workflow:
   ```powershell
   python scripts/smoke_workflow.py --base-url http://localhost:8000 --user author@safespace.local --mod admin@safespace.local
   # Output: {"status": "PASS", "checks": {"brief": "READY", "decision": "CLOSED", "decision_record": true, "notification": true, "audit": true}}
   # Lưu tại: logs/evaluation/be-final/smoke_pg_restored.txt (Thời gian chạy: 7.579s)
   ```

### 2.3. REC-04: Kiểm Tra Chặn Bundle Bị Hỏng / Giả Mạo
Đã chuyển hóa thành bộ test tự động trong repo tại `tests/test_rec04_bundle_integrity.py` (**4 test passed**, 5.36s, log lưu riêng tại `logs/evaluation/be-final/rec04_regression.txt`):
- **Kịch bản 1 (Sửa đổi threshold):** Thay đổi ngưỡng lọc trong `manifest.json`. `load_release()` phát hiện hash không khớp → Ném `ValueError: Threshold checksum mismatch: thresholds modified after sealing`. Endpoint ML trả HTTP 503 trên cả `/health` và `/predict`.
- **Kịch bản 2 (Giả mạo bytes model.joblib):** Thêm bytes rác vào cuối `model.joblib` → Ném `ValueError: Artifact checksum mismatch` (file bị can thiệp sau khi seal). Endpoint ML trả HTTP 503.
- **Kịch bản 3 (Thêm file lạ ngoài manifest):** Thêm file không thuộc seal manifest → Ném `ValueError: Seal the complete model bundle with scripts/model_release.py first`.
- **Kịch bản 4 (Thiếu file thành phần):** Xóa file `model.joblib` → Ném `ValueError: Seal the complete model bundle with scripts/model_release.py first`.

### 2.4. REC-05: Parity Offline vs HTTP Trên 50 Mẫu Đa Dạng
Script kiểm thử: `scripts/parity_check.py`  
Tập dữ liệu: `data/parity_samples_50.txt` (50 câu đa dạng ngữ cảnh)  
Output lưu tại: `logs/evaluation/be-final/parity.csv` và `logs/evaluation/be-final/parity.txt`
```json
{
  "status": "PASS",
  "release_id": "4a4350c09ffdc2d5709cbc53088afa8a821a6f87d7321decf020a22ce2895430",
  "tolerance": 0.0001,
  "max_abs_diff": 1.3877787807814457e-17,
  "rows": 50
}
```
*Ghi chú kỹ thuật:* Sai số tuyệt đối `1.38e-17` (machine epsilon) đạt được do mô hình baseline là LogisticRegression + TF-IDF scikit-learn deterministic. Khi kiểm thử trên DistilBERT (ML-04), sai số sẽ khác 0 do tính toán dấu phẩy động (float32/bfloat16) và cơ chế padding batch của PyTorch/HuggingFace.

### 2.5. REC-06: Rollback Code Thật & Kiểm Tra Tương Thích Schema 003
Script thực hiện: `scripts/test_rec06_old_code.py`  
Worktree kiểm thử: `..\old-7baec88` (checkout từ commit `7baec88`)  
Log kết quả: `logs/evaluation/be-final/rec06_rollback_code.txt`

1. Tạo worktree độc lập trỏ về commit cũ: `git worktree add ..\old-7baec88 7baec88`.
2. Chạy test suite của commit cũ: `pytest` đạt **41 passed, 1 warning** trong 65.57s.
3. Cung cấp cơ sở dữ liệu đã ở schema revision `003` cho ứng dụng cũ.
4. Khởi chạy tiến trình API cũ trên port 8010.
5. Kiểm tra tương thích:
   - `GET /api/health` trả HTTP 200 OK: `{'status': 'ok', 'ml_mode': 'demo', 'llm_provider': 'demo', 'job_mode': 'local', 'registration_enabled': True}`.
   - `POST /api/auth/login` đăng nhập tác giả trả HTTP 200 OK kèm session cookie.
   - `POST /api/comments` gửi bình luận trả HTTP 201 Created, khởi tạo thành công case kiểm duyệt.
6. **Giới hạn được ghi nhận:** (a) API cũ chạy trên **SQLite** (config mặc định `sqlite:///./data/safespace.db` của commit `7baec88`), chưa kiểm chứng với PostgreSQL + 3-role grants; (b) ML ở demo mode (`ml_mode: demo`), không tạo brief/decision/notification. Đây là rủi ro rollback thật ở production cần lưu ý.
7. **Kết luận:** Code release cũ `7baec88` tương thích schema database revision `003`. Chưa kiểm chứng đầy đủ với stack PostgreSQL 3-role.

### 2.6. REC-07: Quy Trình Rollback Model
Script kiểm thử: `scripts/test_model_rollback.py`

**Lý do release_id thay đổi:** `release_id` ban đầu là `14e0e473…` trước khi `thresholds_sha256` được thêm vào `manifest.json` và manifest được re-seal. Sau khi ML container restart với manifest mới, `release_id` cập nhật thành `4a4350c0…`. Đây là release_id hiện tại và hợp lệ.

- **Bundle A** `release_id: 4a4350c09ffdc2d5709cbc53088afa8a821a6f87d7321decf020a22ce2895430` (baseline sealed, là version hiện tại trong stack).
- **Bundle B** `release_id: b5496dcb60577e5cfab3e24cad987a4191961f1bb928cbea2dbaf26d483f2d97` (tạo qua `scripts/model_release.py prepare + seal`).
- Cấu hình trỏ sang B, sau đó kích hoạt hoàn nguyên về A bằng việc chuyển biến môi trường `MODEL_BUNDLE_DIR` về thư mục bundle A.
- Script đối chiếu kiểm tra:
  - Hash file `model.joblib`: Trùng khớp bundle A.
  - Hash file `tokenizer`: Trùng khớp bundle A.
  - Ngưỡng cấu hình phân loại: Khớp chính xác bundle A.
- Chạy smoke workflow sau rollback: Luồng suy luận và gắn nhãn hoàn tất bình thường (**PASS**).

---

## 3. Kiểm Thử Đồng Thời Trên PostgreSQL (BE-03)

Script kiểm thử: `scripts/test_pg_races.py`  
Sử dụng kết nối HTTP đồng thời tới API trên PostgreSQL 16 cô lập, đồng bộ thời điểm bắn request bằng `threading.Barrier(timeout=5)`.  
Log ghi nhận: `logs/evaluation/be-final/pg_races.txt`

### Bảng trạng thái chuẩn hóa danh mục RACE-01 đến RACE-07:

| Mã | Ca kiểm thử đồng thời | Phương pháp | Kết quả thực tế | Trạng thái |
| :--- | :--- | :--- | :--- | :---: |
| **RACE-01** | Decision – Decision (2 mod cùng quyết định 1 case) | 30 vòng barrier | 30/30 vòng: đúng 1 HTTP 200, đúng 1 HTTP 409, đúng 1 bản ghi decision. | **PASS** |
| **RACE-02** | Policy update – Decision | Chưa chạy | Chưa thực thi kịch bản cập nhật policy song song với quyết định | **NOT_RUN** |
| **RACE-03** | User report – Decision | Chưa chạy | Kịch bản concurrency giữa report và decision cần chuẩn hóa endpoint query | **NOT_RUN** |
| **RACE-04** | Appeal lặp (Tác giả bấm appeal đồng thời) | 30 vòng barrier | 30/30 vòng: đúng 1 HTTP 200, đúng 1 HTTP 409, không tạo appeal trùng. | **PASS** |
| **RACE-05** | Case closed & stale version conflict | 10 vòng | 10/10 vòng: Cố tình gửi decision với expected_version cũ hoặc trên case đã CLOSED đều bị chặn với HTTP 409 Conflict. | **PASS** |
| **RACE-06** | Quyền / ownership / claim conflict | Chưa chạy | Chưa kiểm thử tranh chấp gán claim giữa mod và admin | **NOT_RUN** |
| **RACE-07** | Truy vết sau race (Audit, Notification, Decision) | 30 vòng (trong RACE-01) | 30/30 vòng: Với quyết định thắng, kiểm tra chính xác có đúng 1 decision record, đúng 1 audit log `MODERATOR_DECISION`, và đúng 1 notification cho tác giả. | **PASS** |

**Đánh giá tổng thể BE-03:** **DOING (4/7 ca đã đạt trên PostgreSQL thật: RACE-01, RACE-04, RACE-05, RACE-07)**.

---

## 4. Kết Luận Nghiệm Thu Theo Ticket

1. **BE-06 (PostgreSQL Multi-Role Security):** **DONE (local PG)**. 3 role tách biệt theo `roles.sql`, quyền theo cột, bảo toàn sau restore, workflow chạy qua 3 roles, test quyền **6/6 passed**. Chưa kiểm chứng trên production host.
2. **BE-04 (Recovery, Rollback & Parity):** **REVIEW (đạt trên baseline)**. 7/7 ca kiểm thử (REC-01..07); trong đó REC-04 đạt với 4 ca tự động, REC-06 đạt một phần (schema 003 tương thích; giới hạn: SQLite + ML demo mode), REC-04/05/07 cần lặp lại khi có bundle DistilBERT (ML-04) từ Người 2.
3. **BE-03 (Concurrency / Race Conditions):** **DOING (4/7 ca PASS)**. Đã chứng minh RACE-01 (decision race), RACE-04 (appeal race), RACE-05 (closed case / stale version), RACE-07 (traceability audit/notification). Còn 3 ca (RACE-02, RACE-03, RACE-06) ghi nhận `NOT_RUN`.
