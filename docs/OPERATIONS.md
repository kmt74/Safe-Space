# Vận hành và khôi phục

Hướng dẫn cho source hiện hành; chạy lệnh từ repository root bằng Python trong virtual environment. [SETUP](SETUP.md) dành cho cài đặt, [deploy](../deploy/README.md) mô tả topology. Các số đo của máy/lượt chạy cũ nằm ở [báo cáo lịch sử](reports/README.md).

## Xác định đúng môi trường

| Môi trường | Cấu hình | Nơi lưu dữ liệu |
| --- | --- | --- |
| Native | `.env`, `scripts/local.py` | SQLite theo `DATABASE_URL`, mặc định `data/safespace.db` |
| Docker SQLite | `.env`, `deploy/compose/sqlite.yml` | File DB bind mount theo Compose |
| Demo/Vercel | `.env.demo` và API key từ `.env`/shell | PostgreSQL volume của project `safespace-demo` |
| Server production | Environment riêng của server | PostgreSQL volume của project production |

Kiểm tra project, mount và revision trước khi thao tác. Native không tự có dữ liệu của demo/Vercel. Không xóa volume, thay mật khẩu DB hoặc copy file SQLite đang mở để giải quyết lỗi đăng nhập/cổng.

## Health và chẩn đoán

- `/api/health`: trạng thái API, ML mode/fallback và job mode; không chứng minh model chính đã suy luận thành công.
- ML `/health`: trạng thái bundle và `primary_available`; ML là dịch vụ private, kiểm tra qua đúng mạng/loopback của stack.
- `/api/ops`: admin xem backlog, lease, revision, kích thước DB và các bộ đếm vận hành.
- `X-Request-ID`: đối chiếu JSON performance log qua API, admission, ML, routing và dispatcher. Các span có thể lồng nhau, không cộng thành latency tổng.
- Admin alerts: lỗi credential, fallback đang dùng, job thất bại và guardrails không khả dụng. Theo dõi worker/dispatcher cùng API.

```powershell
.\.venv\Scripts\python.exe scripts/demo.py --status
docker compose --env-file .env -f deploy/compose/sqlite.yml logs --tail 100 api worker dispatcher ml
```

Chọn lệnh phù hợp stack; không dùng tên container/project mẫu để thao tác vào deployment khác. `scripts/check_ai.py --check-llm` thực hiện yêu cầu LLM thật, có dùng quota.

## Cập nhật code và schema

1. Xác nhận DB/project đang chạy, source/image/model hiện tại và người chịu trách nhiệm rollback.
2. Tạo backup mới, kiểm tra và restore thử vào DB riêng theo [checklist](DB_RELEASE_CHECKLIST.md).
3. Nâng schema trên bản sao của revision đang dùng, chạy test quyền và workflow trước khi nâng DB đích.
4. Khởi động source tương thích cùng phiên bản cho API, dispatcher và worker; build frontend khi UI thay đổi.
5. Kiểm tra health, login, submit, review/brief, decision, notification và appeal bằng tài khoản test.

Đọc migration head từ source thay vì ghi cố định số revision trong runbook:

```powershell
.\.venv\Scripts\python.exe -m alembic -c config/alembic.ini heads
.\.venv\Scripts\python.exe -m alembic -c config/alembic.ini current
```

`current` kết nối DB theo environment đang chọn. Native dùng `scripts/init_db.py` sau backup; Docker dùng service `init` của topology tương ứng. Công cụ này upgrade và cấp lại quyền PostgreSQL. Không chạy `alembic downgrade` tự động để rollback code.

Với native SQLite mặc định đã có DB:

```powershell
.\.venv\Scripts\python.exe scripts/local.py --stop
$localBackup = 'backups/local-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.db'
.\.venv\Scripts\python.exe scripts/sqlite_backup.py backup --source data/safespace.db --output $localBackup
if ($LASTEXITCODE -ne 0) { throw 'Backup thất bại; chưa khởi động bản mới.' }
.\.venv\Scripts\python.exe scripts/local.py
```

Thay đường dẫn nếu `DATABASE_URL` dùng file khác. `--stop` chỉ dừng tiến trình launcher ghi nhận. Với demo/Vercel, giữ `.env.demo` và volume, sao lưu PostgreSQL rồi chạy launcher đang dùng; [cấu hình AI](SETUP.md) có cơ chế sync riêng.

## Backup và restore

### SQLite

`scripts/sqlite_backup.py` dùng SQLite online backup, kiểm tra integrity/foreign keys và chỉ ghi vào file đích mới:

```powershell
.\.venv\Scripts\python.exe scripts/sqlite_backup.py backup --source data/safespace.db --output backups/snapshot-moi.db
.\.venv\Scripts\python.exe scripts/sqlite_backup.py restore --source backups/snapshot-moi.db --output data/restore-test-moi.db
```

Không chạy ứng dụng vào DB restore trước khi kiểm tra revision, counts và workflow. Tên file ví dụ phải chưa tồn tại; công cụ không ghi đè DB.

### PostgreSQL

Dùng `pg_dump -Fc`, kiểm tra `pg_restore --list` rồi restore vào database mới. Ví dụ project demo, xác minh đúng tên container trước khi chạy:

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
$backupName = 'safespace-demo-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.dump'
docker exec safespace-demo-postgres-1 pg_dump -U ss_owner -Fc -f "/tmp/$backupName" safespace
if ($LASTEXITCODE -ne 0) { throw 'pg_dump thất bại.' }
docker exec safespace-demo-postgres-1 pg_restore --list "/tmp/$backupName"
if ($LASTEXITCODE -ne 0) { throw 'Archive không đọc được.' }
docker cp "safespace-demo-postgres-1:/tmp/$backupName" "backups/$backupName"
```

Không dùng PowerShell `>` để xuất dump nhị phân. Archive đọc được chưa chứng minh restore/role/API workflow đạt. Dùng environment/roles đúng deployment và [DB release checklist](DB_RELEASE_CHECKLIST.md) để ghi evidence.

### Backup mã hóa ngoài host

`scripts/backup_postgres.py` và `scripts/backup_sqlite.py` mã hóa bằng `age`, giải mã đối chiếu hash, upload/verify qua `rclone` và quản lý retention theo prefix riêng. Cần remote riêng của DB, `AGE_RECIPIENT`, `AGE_IDENTITY_FILE`, rclone config và quyền file phù hợp; identity không nằm trong repo hoặc remote backup.

```powershell
.\.venv\Scripts\python.exe scripts/backup_postgres.py --help
.\.venv\Scripts\python.exe scripts/backup_sqlite.py --help
```

Nguồn PostgreSQL chọn bằng `--compose-file`, `--env-file`, `--project`; SQLite dùng `--source`. Cả hai nhận `--output-dir`, `--remote` và `--retention-days`. Không trỏ remote vào thư mục dùng chung. Lưu một bản cấu hình bí mật ở nơi quản trị riêng, không đưa vào source package.

## Giám sát và scheduler

`scripts/db_ops_check.py` kiểm health, backup-age/hash, tùy chọn remote và authenticated `/api/ops`. Dùng `DB_MONITOR_ADMIN_EMAIL`/`DB_MONITOR_ADMIN_PASSWORD` qua HTTPS hoặc `--ops-snapshot` đã lọc; bật `--require-ops --require-remote` khi vận hành. Webhook chỉ cấu hình sau khi có người nhận alert.

```powershell
.\.venv\Scripts\python.exe scripts/db_ops_check.py --help
```

Mặc định revision kỳ vọng lấy từ migration head của source đang triển khai, không kết nối DB để suy ra giá trị kỳ vọng. `--expected-revision` cho phép pin release riêng. Scheduler chỉ truyền override khi `SAFE_SPACE_EXPECTED_REVISION` có giá trị. Source checkout dùng để monitor phải cùng release đang phục vụ.

Runner [run_db_maintenance.py](../scripts/run_db_maintenance.py) thực hiện backup/remote verification, retention khi opt-in, rồi operations check. Mẫu [ops.env.example](../deploy/ops/ops.env.example), [systemd service](../deploy/ops/systemd/safespace-db-maintenance.service) và [timer](../deploy/ops/systemd/safespace-db-maintenance.timer) dành cho Linux; timer chạy 12:00 Asia/Bangkok, jitter tối đa 10 phút.

Trước khi enable: cấu hình account `safespace`, Docker/age/rclone, secret environment ngoài Git và remote độc lập host; chạy thủ công và restore thử. `SAFE_SPACE_RETENTION_ENABLED=false` là mặc định. Các ngưỡng DB/connection trong mẫu phải chỉnh theo host/pool thực tế; mẫu không xác nhận scheduler đã được cài trên máy nào.

## Retention và rollback

`backend/retention.py` giữ audit theo cửa sổ một năm; nội dung đã xóa đủ 30 ngày được redaction cùng các bản sao liên quan trong case/report/appeal/decision/brief/notification. Job đáng tin cậy mới được chạy retention; xem code và test trước khi áp dụng chính sách vào dữ liệu thật. Backup phải hoàn tất trước retention theo scheduler.

Rollback code giữ nguyên schema trừ khi có kế hoạch migration tương thích đã kiểm. Dừng tiến trình ghi, backup mới, chọn source/image cũ đã xác minh tương thích và chạy smoke. Nếu không tương thích, restore backup vào DB mới rồi chuyển stack sau kiểm chứng; không ghi đè DB hiện tại.

Rollback model chọn lại thư mục bundle bất biến và checksum tương ứng, restart API/ML/worker liên quan và kiểm tra parity/workflow. Không copy đè file trong bundle đang chạy. Ghi source/image/model/prompt/policy/schema, môi trường và command cho mỗi lần release hoặc diễn tập.
