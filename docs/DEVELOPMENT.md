# Quy ước phát triển và release

## Cấu trúc và thay đổi mã nguồn

Thư mục gốc chỉ giữ README, cấu hình công cụ chung và các dotfile cần thiết. Cấu hình service nằm ở `config/` hoặc `deploy/`; tài liệu ở `docs/`; dependencies ở `requirements/`. `.env` local vẫn nằm tại root để các launcher và Compose cùng đọc, được Git bỏ qua. Tạo từ `config/.env.example`, không commit secret thật.

Python dùng Ruff 0.14.5, cấu hình trong `pyproject.toml`, bao gồm cả `training/`; TypeScript/CSS dùng Prettier được pin trong frontend lockfile. TypeScript bật `noUnusedLocals` và `noUnusedParameters`, nên build cũng kiểm tra import/biến/tham số dư. Không dùng wildcard import, không ghép nhiều câu lệnh trên một dòng, không đổi API/schema trong một thay đổi chỉ định dạng nếu không có lý do và regression phù hợp.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements/windows.lock ruff==0.14.5
.\.venv\Scripts\python.exe -m ruff check
.\.venv\Scripts\python.exe -m ruff format
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run format
```

Linux thay lockfile bằng `requirements/linux.lock`. Thay đổi dependency phải cập nhật đúng lock, không tự nâng dependency của model nếu chưa có bàn giao tương thích.

## DB và migration

```powershell
.\.venv\Scripts\python.exe -m alembic -c config/alembic.ini current
# Chỉ upgrade sau khi đã backup và dừng code cũ khi cần:
.\.venv\Scripts\python.exe scripts/init_db.py
```

`init_db.py` chạy migration và cấp lại quyền PostgreSQL. Alembic xác định đường dẫn migration theo file config, không còn cần `alembic.ini` ở root. Không chạy upgrade, downgrade, seed hoặc phép thử destructive trên DB người dùng để kiểm tra một thay đổi. Test dùng DB tạm/stack riêng.

## Image và kiểm tra release

Backend image dùng `deploy/docker/backend.Dockerfile`, chạy bằng user không có quyền root và chỉ cài `requirements/production.lock`. Không copy test, huấn luyện, báo cáo, `.env`, backup hoặc dữ liệu local vào image. Frontend dùng build nhiều stage và chỉ đưa static bundle vào Nginx runtime.

```powershell
docker build --target app -f deploy/docker/backend.Dockerfile -t safespace-api:check .
docker build -t safespace-web:check frontend
.\.venv\Scripts\python.exe scripts/check_compose.py
.\.venv\Scripts\python.exe scripts/test_pg_roles.py
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run build
```

`check_compose.py` dùng cấu hình giả, không đọc `.env`/credential thật, không gọi Docker daemon hay khởi động container. Nó kiểm tra các topology, đường dẫn build/mount, cổng private của production và origin demo/Vercel chỉ bind loopback. `check_docs.py` kiểm local links trong tài liệu hiện hành; không truy cập mạng.

CI trong `.github/workflows/ci.yml` chạy lint/format/doc links, unit tests, PostgreSQL role tests trên DB tạm, build frontend, browser mock, account E2E với API/DB local thật, integration/race qua `scripts/test_stack.py` và build/smoke image. CI không tự deploy. Domain/HTTPS, restore/reboot trên host đích, provider thật và chất lượng nghiệp vụ vẫn cần nghiệm thu riêng; các test skip không được tính là PASS. Xem [TESTING](TESTING.md) để chạy đúng tầng kiểm thử.

Fixture người dùng tính bốn password hash PBKDF2 thật với salt riêng một lần cho mỗi pytest session, rồi dùng lại khi dựng lại DB cô lập cho từng test. Login vẫn chạy hàm kiểm tra mật khẩu thật; test đăng ký, nâng cấp hash cũ và xác thực không giảm số vòng PBKDF2. Cách này tránh tính lại cùng dữ liệu seed cho hàng trăm test.

## Báo cáo và dữ liệu sinh ra

Báo cáo đã bàn giao và các kế hoạch theo host/ngày được lưu trong [docs/reports/](reports/README.md), tách khỏi hướng dẫn hiện hành. `logs/`, `backups/`, `.cache/`, `output/`, `outputs/`, `tmp/`, DB local và output Playwright không commit hoặc đóng gói source. Baseline hiện có trong `artifacts/current` là artifact được bàn giao; không xóa hoặc thay bundle trong một lượt dọn source.

Probe rollback cố định schema 003 đã được bỏ khỏi `scripts/`; báo cáo cũ vẫn được giữ. Dùng regression migration/account, integrity và release/backup trong `tests/`; diễn tập rollback release đích theo [OPERATIONS](OPERATIONS.md). Nghiệm thu downgrade/full rollback trên topology production vẫn là gate riêng, không suy ra từ các test này.

`scripts/package_source.py` mặc định ghi ZIP mới trong `output/`, loại secret/dữ liệu máy kể cả khi vô tình đã được Git theo dõi. Dùng `--model` khi cần kèm bundle đã verify; không gửi raw output hoặc DB người dùng trong source package.

Release cần gắn source revision, image/model version, schema và môi trường; backup trước migration, giữ bản cũ tương thích và diễn tập restore/rollback theo [kế hoạch](PLAN.md). Các cấu hình hiện có chưa phải bằng chứng ứng dụng đã sẵn sàng phục vụ public.
