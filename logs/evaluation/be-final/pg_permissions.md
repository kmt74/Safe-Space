# Báo Cáo Phân Quyền PostgreSQL (BE-06)

**Môi trường:** PostgreSQL 16 Alpine cô lập trên Docker Compose (`compose.yml` + `compose.ports.yml`)  
**Thời điểm đánh giá:** 14/11/2026  
**File cấu hình role & grants:** `deploy/postgres/bootstrap.sql`, `deploy/postgres/roles.sql`  
**Test tự động:** `tests/integration/test_db_roles.py` (6 passed trong 9.03s, lưu tại `logs/evaluation/be-final/pg_roles_pytest.txt`)  
**Commit xác thực:** `7fc3ea2`

---

## 1. Kiến Trúc Phân Quyền 3 Role (Least Privilege)

Để đáp ứng kiến trúc C7 trong Báo cáo Kiến trúc, Safe-Space tách quyền truy cập cơ sở dữ liệu thành 3 role ứng dụng độc lập. Tài khoản superuser bootstrap (`safespace`) chỉ được dùng trong lệnh bảo trì/provision ban đầu, hoàn toàn không được cấu hình trong container runtime của ứng dụng:

1. **`ss_owner`** (Schema Migration Owner):
   - Sở hữu database `safespace` và schema `public`.
   - Nắm toàn quyền DDL (`CREATE`, `ALTER`, `DROP`, `TRUNCATE`) và DML phục vụ migration.
   - Được dùng duy nhất bởi container migration `scripts/init_db.py`. Không dùng trong runtime API hay Worker.
2. **`ss_api`** (Backend FastAPI Application Runtime):
   - Phục vụ ứng dụng FastAPI tiếp nhận request từ người dùng và moderator.
   - Quyền đọc (`SELECT`) trên các bảng schema `public`.
   - Quyền ghi (`INSERT`) vào các bảng nghiệp vụ.
   - **Quyền cập nhật giới hạn theo cột (Column-level UPDATE):**
     - `comments`: Chỉ được sửa cột `status`. Bị từ chối UPDATE trên cột nội dung `text` hoặc `author_id`.
     - `users`: Chỉ được sửa `password_hash`.
     - `policies`: Chỉ được sửa `name`.
     - `review_cases`: Chỉ sửa trạng thái kiểm duyệt và metadata phân công (`status`, `kind`, `reason`, `priority`, `version`, `context_version`, `policy_version`, `assigned_to`).
     - `appeals`: Chỉ sửa `outcome`.
     - `notifications`: Chỉ sửa cờ `read`.
     - `outbox`: Chỉ sửa `last_sent`.
   - **Tính bất biến (Append-Only):** Bị từ chối hoàn toàn quyền `UPDATE` và `DELETE` trên bảng `decisions` và `audit`.
   - Không có quyền DDL (`CREATE`, `DROP`, `ALTER`).
3. **`ss_worker`** (Celery Background Worker):
   - Chỉ được cấp quyền đọc (`SELECT`) trên đúng 2 bảng: `review_cases` và `brief_jobs`.
   - **Bảo mật tuyệt đối:** Hoàn toàn KHÔNG CÓ quyền `SELECT`, `INSERT`, `UPDATE`, `DELETE` trên các bảng nhạy cảm: `users`, `sessions`, `comments`, `policies`, `decisions`, `audit`, `notifications`.
   - Chỉ được cập nhật (`UPDATE`) các cột trạng thái phục vụ vòng đời xử lý tóm tắt trên bảng `brief_jobs`: `status`, `attempts`, `lease`, `updated`, `result`, `error`, `model`, `duration_ms`.
   - Không có quyền DDL.

---

## 2. Ma Trận Quyền Thực Tế Đối Chiếu `roles.sql`

| Bảng / Đối tượng | `ss_owner` | `ss_api` | `ss_worker` | Ghi chú bảo mật Least Privilege |
| :--- | :---: | :---: | :---: | :--- |
| **`alembic_version`** | ALL | SELECT | Không có quyền | Chỉ owner ghi nhận migration |
| **`users`** | ALL | SELECT, INSERT, UPDATE (`password_hash`) | **Không có quyền** | Worker cấm đọc dữ liệu người dùng |
| **`sessions`** | ALL | SELECT, INSERT, DELETE | **Không có quyền** | Worker cấm đọc phiên đăng nhập |
| **`policies`** | ALL | SELECT, INSERT, UPDATE (`name`) | **Không có quyền** | Worker đọc policy thông qua snapshot trong job |
| **`comments`** | ALL | SELECT, INSERT, **UPDATE (`status` only)** | **Không có quyền** | **API cấm sửa `text`/`author_id`; worker cấm đọc/sửa** |
| **`predictions`** | ALL | SELECT, INSERT | **Không có quyền** | Lưu trữ kết quả phân loại |
| **`review_cases`** | ALL | SELECT, INSERT, UPDATE (cột kiểm duyệt) | **SELECT** | Worker đọc thông tin case để tóm tắt brief |
| **`brief_jobs`** | ALL | SELECT, INSERT, UPDATE (cột job) | **SELECT, UPDATE (cột xử lý job)** | Quản lý vòng đời claim / lease / brief JSON |
| **`decisions`** | ALL | SELECT, INSERT | **Không có quyền** | **Append-only:** Cấm UPDATE/DELETE từ API và Worker |
| **`appeals`** | ALL | SELECT, INSERT, UPDATE (`outcome`) | **Không có quyền** | Xử lý khiếu nại |
| **`reports`** | ALL | SELECT, INSERT | **Không có quyền** | Báo cáo vi phạm từ người dùng |
| **`outbox`** | ALL | SELECT, INSERT, UPDATE (`last_sent`) | **Không có quyền** | Hàng đợi sự kiện gửi tin |
| **`audit`** | ALL | SELECT, INSERT | **Không có quyền** | **Append-only:** Nhật ký kiểm toán bất biến |
| **`notifications`** | ALL | SELECT, INSERT, UPDATE (`read`) | **Không có quyền** | Thông báo người dùng |
| **`comment_likes`** | ALL | SELECT, INSERT, DELETE | **Không có quyền** | Tương tác thích bình luận |

---

## 3. Bằng Chứng Truy Vấn SQL Thực Tế

Truy vấn trực tiếp trên cơ sở dữ liệu PostgreSQL 16 (cả `safespace` và `safespace_restored`):

```sql
-- 1. Kiểm tra quyền UPDATE nội dung comment của ss_api (phải bị chặn)
SELECT has_column_privilege('ss_api', 'comments', 'text', 'UPDATE');
-- Output: f (FALSE)

-- 2. Kiểm tra quyền UPDATE trạng thái comment của ss_api (phải được phép)
SELECT has_column_privilege('ss_api', 'comments', 'status', 'UPDATE');
-- Output: t (TRUE)

-- 3. Kiểm tra quyền truy cập của ss_worker vào bảng comments (phải bị chặn hoàn toàn)
SELECT has_table_privilege('ss_worker', 'comments', 'SELECT');
-- Output: f (FALSE)

SELECT has_table_privilege('ss_worker', 'comments', 'UPDATE');
-- Output: f (FALSE)

-- 4. Kiểm tra quyền truy cập của ss_worker vào bảng decisions (phải bị chặn hoàn toàn)
SELECT has_table_privilege('ss_worker', 'decisions', 'UPDATE');
-- Output: f (FALSE)

-- 5. Kiểm tra quyền DDL của ss_api (phải bị chặn hoàn toàn)
SELECT has_schema_privilege('ss_api', 'public', 'CREATE');
-- Output: f (FALSE)
```

---

## 4. Bằng Chứng Pytest `tests/integration/test_db_roles.py`

Lệnh thực thi trong venv Python 3.13 trên commit `7fc3ea2`:
```powershell
$env:SS_PG_OWNER_URL="postgresql://ss_owner:<password>@127.0.0.1:5432/safespace"
$env:SS_PG_API_URL="postgresql://ss_api:<password>@127.0.0.1:5432/safespace"
$env:SS_PG_WORKER_URL="postgresql://ss_worker:<password>@127.0.0.1:5432/safespace"
pytest -v tests/integration/test_db_roles.py
```

Output ghi nhận (`logs/evaluation/be-final/pg_roles_pytest.txt`):
```text
tests/integration/test_db_roles.py::test_worker_cannot_modify_comments_or_decisions PASSED [ 16%]
tests/integration/test_db_roles.py::test_worker_cannot_select_sensitive_tables PASSED      [ 33%]
tests/integration/test_db_roles.py::test_worker_can_select_allowed_tables_and_update_jobs PASSED [ 50%]
tests/integration/test_db_roles.py::test_api_can_update_comment_status_but_not_content PASSED [ 66%]
tests/integration/test_db_roles.py::test_api_cannot_modify_decisions_or_run_ddl PASSED    [ 83%]
tests/integration/test_db_roles.py::test_owner_can_run_migrations_and_ddl PASSED          [100%]

======================== 6 passed, 1 warning in 9.03s =========================
```

**Kết luận:** Đạt 6/6 passed, 0 skipped, 0 failed. Phân quyền PostgreSQL 3 role hoạt động chính xác theo đúng thiết kế kiến trúc C7.
