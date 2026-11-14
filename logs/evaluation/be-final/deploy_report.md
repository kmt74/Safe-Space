# Báo Cáo Sẵn Sàng Triển Khai Sản Xuất (BE-05)

**Thời điểm đánh giá:** 14/11/2026  
**Phạm vi:** Kiểm tra các hạng mục DEP-01 đến DEP-07 theo yêu cầu BE-05  
**Điều kiện đầu vào cần thiết để DONE:** Máy chủ Docker (Linux), tên miền + DNS, chứng chỉ Let's Encrypt, kho lưu trữ backup off-site, nhân sự vận hành, ngân sách Gemini production  

> [!IMPORTANT]
> Chỉ đánh dấu **PASS** khi có bằng chứng thực tế trên môi trường đó. `PASS (local)` nghĩa là xác nhận trên stack Docker cục bộ, không phải production host.

---

## 1. Bảng Trạng Thái DEP-01 Đến DEP-07

| Mã | Hạng mục | Tiêu chuẩn tối thiểu | Hiện trạng & bằng chứng | Trạng thái |
| :--- | :--- | :--- | :--- | :---: |
| **DEP-01** | HTTPS, HTTP→HTTPS redirect, Secure Cookies | `curl -I https://domain` trả 200; `curl -I http://domain` trả 301; Set-Cookie có `Secure; HttpOnly; SameSite` | Caddyfile và Nginx đã cấu hình; `compose.production.yml config --quiet` không có lỗi. Chưa chạy trên host có domain thật. | **WAITING_INPUT** |
| **DEP-02** | Smoke workflow trên domain thật + 403 cho user thường vào route mod | `smoke_workflow.py --base-url https://domain` PASS; request từ tài khoản thường lên route moderator trả 403 | Script đã PASS trên localhost. Chưa có địa chỉ production. | **WAITING_INPUT** |
| **DEP-03** | Restart stack không mất dữ liệu, job pending không hỏng | `docker compose restart`; kiểm tra dữ liệu và job pending sau khởi động lại | Kiểm chứng trên stack local: volume PostgreSQL và Redis persistent bảo toàn sau restart. Chưa thực hiện trên production host. | **PASS (local only)** |
| **DEP-04** | Cron backup ra ngoài host + diễn tập restore | `pg_dump -Fc` định kỳ; transfer ra storage độc lập; `pg_restore --list` và restore thử trên DB mới | Quy trình `pg_dump`/`pg_restore` đã PASS trong REC-03 (xem `restore_report.md`). Cần cron host script và kho lưu trữ ngoài (S3, NFS...) do người vận hành cung cấp. | **WAITING_INPUT** |
| **DEP-05** | Rollback deploy theo runbook, smoke sau rollback | Checkout git tag cũ, restart, smoke PASS | Runbook 6 bước đã lập (xem Mục 2). Chưa thực hiện rollback trên deployment thật. Downgrade DB đã kiểm chứng trên bản sao local (REC-06). | **PASS (runbook, local DB downgrade only)** |
| **DEP-06** | Tắt demo seed, tắt đăng ký public | `DEMO_SEED=false`, `REGISTRATION_ENABLED=false`; `backend/seed.py` từ chối chạy khi `ENV=production` | Đã xác nhận trong `compose.production.yml` và code `backend/seed.py`. | **PASS** |
| **DEP-07** | Cảnh báo uptime/disk/lỗi worker, người vận hành được chỉ định | Webhook cảnh báo kích hoạt khi service down; đầu mối nhân sự rõ ràng | Endpoint `/health` và `/api/ops` sẵn sàng. Chưa cấu hình webhook cảnh báo thực tế và chưa chỉ định người vận hành. | **WAITING_INPUT** |

**Tổng kết:** 3 PASS / 4 WAITING_INPUT / 0 FAIL — BE-05 trạng thái **WAITING_INPUT**.

---

## 2. Runbook Triển Khai Production (Phiên Bản Đã Kiểm Chứng Cục Bộ)

### Bước 1: Chuẩn bị máy chủ
```bash
# Ubuntu 22.04 LTS / Debian 12 — Docker + Docker Compose v2
sudo ufw default deny incoming
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 80/tcp    # HTTP (Let's Encrypt ACME challenge)
sudo ufw allow 443/tcp   # HTTPS
sudo ufw enable
# Không mở 5432 (Postgres), 6379 (Redis), 8000 (API), 8001 (ML)
```

DNS: Tạo bản ghi A trỏ domain về IP host. Kiểm tra:
```bash
nslookup safespace.example.com
```

### Bước 2: Thiết lập `.env` trên host
```bash
# Tạo file và phân quyền chỉ owner đọc được
touch .env && chmod 600 .env
```

Nội dung bắt buộc (xem `.env.example` để biết tên biến đầy đủ):
```env
ENV=production
PUBLIC_DOMAIN=safespace.example.com
ACME_EMAIL=admin@example.com
DEMO_SEED=false
REGISTRATION_ENABLED=false

# Mật khẩu DB — sinh bằng: openssl rand -hex 24
POSTGRES_DB=safespace
POSTGRES_USER=safespace
POSTGRES_PASSWORD=<bootstrap_password>
OWNER_DB_PASSWORD=<owner_password>
API_DB_PASSWORD=<api_password>
WORKER_DB_PASSWORD=<worker_password>

# Secret keys — sinh bằng: openssl rand -hex 32
SECRET_KEY=<jwt_secret>
ML_SERVICE_TOKEN=<ml_token>

# LLM API key thật, có giới hạn budget
GEMINI_API_KEY=<real_key>
GEMINI_MODEL=gemini-1.5-flash
```

### Bước 3: Khởi chạy lần đầu
```bash
# Kiểm tra cú pháp trước
docker compose -f compose.production.yml config --quiet

# Build và chạy
docker compose -f compose.production.yml up -d --build

# Theo dõi log 2 phút đầu
docker compose -f compose.production.yml logs -f --tail=100
```

### Bước 4: Khởi tạo tài khoản quản trị
Vì `DEMO_SEED=false` và `REGISTRATION_ENABLED=false`, tài khoản phải tạo thủ công:
```bash
docker compose -f compose.production.yml exec api python -m backend.create_admin
# Cấp moderator bổ sung
docker compose -f compose.production.yml exec api python -m backend.manage_user create-mod --email mod1@example.com
```

### Bước 5: Nghiệm thu sau deploy (DEP-01, DEP-02)
Chạy từ máy bên ngoài:
```bash
# DEP-01: HTTPS + redirect
curl -I https://safespace.example.com
curl -I http://safespace.example.com   # phải trả 301

# DEP-02: Smoke workflow
python scripts/smoke_workflow.py \
  --base-url https://safespace.example.com \
  --user test_author@example.com \
  --mod mod1@example.com
```

---

## 3. Runbook Rollback Deploy (DEP-05)

> [!WARNING]
> Không tự động chạy downgrade migration. Chỉ downgrade DB nếu release mới thay đổi schema không tương thích ngược và có backup đã được xác nhận.

```bash
# 1. Dừng tiếp nhận traffic
docker compose -f compose.production.yml stop api worker dispatcher

# 2. Backup khẩn cấp trước rollback
docker compose -f compose.production.yml exec postgres \
  pg_dump -U ss_owner -Fc safespace > /backups/pre_rollback_$(date +%Y%m%d_%H%M%S).dump

# 3. Checkout git tag release ổn định trước
git fetch origin
git checkout <previous_stable_tag>

# 4. Hạ cấp DB nếu cần (chỉ khi schema không tương thích ngược)
docker compose -f compose.production.yml run --rm api \
  python -m alembic downgrade <previous_revision>

# 5. Build và khởi động lại
docker compose -f compose.production.yml up -d --build

# 6. Kiểm tra hồi quy
python scripts/smoke_workflow.py --base-url https://safespace.example.com ...
```

---

## 4. Kế Hoạch Backup Tự Động Off-site (DEP-04 — Cần Cấu Hình)

Người vận hành cài đặt cron job trên host. Mẫu tham khảo:
```bash
# /etc/cron.d/safespace-backup
0 2 * * * root /opt/safespace/scripts/backup_pg.sh >> /var/log/safespace_backup.log 2>&1
```

Nội dung `/opt/safespace/scripts/backup_pg.sh`:
```bash
#!/bin/bash
set -e
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/var/backups/safespace"
mkdir -p "$BACKUP_DIR"

# Dump từ container postgres (chạy dưới quyền ss_owner)
docker compose -f /opt/safespace/compose.production.yml exec -T postgres \
  pg_dump -U ss_owner -Fc safespace > "$BACKUP_DIR/safespace_$DATE.dump"

# Giữ tối đa 14 bản
find "$BACKUP_DIR" -name "*.dump" -mtime +14 -delete

# Chuyển ra storage ngoài host (cấu hình theo môi trường thực tế)
# Ví dụ: rclone copy "$BACKUP_DIR/safespace_$DATE.dump" remote:bucket/safespace/
# Ví dụ: rsync -avz "$BACKUP_DIR/safespace_$DATE.dump" backup-server:/safespace/
```

**Yêu cầu hoàn tất DEP-04:** Chạy script trên host, xác nhận file `.dump` đến kho ngoài, thực hiện diễn tập restore vào database mới và verify bằng `psql -c "SELECT count(*) FROM comments"`.

---

## 5. Danh Mục Đầu Vào Còn Thiếu (Blocking DEP-01, DEP-02, DEP-04, DEP-07)

| Hạng mục cần | Người cung cấp | Mức độ ưu tiên |
| :--- | :--- | :---: |
| Máy chủ VPS/Cloud (Linux, Docker, IP public) | Người 1 / nhóm | Chặn |
| Tên miền + bản ghi DNS A trỏ về host | Người 1 / nhóm | Chặn |
| Ngân sách Gemini API có giới hạn chi phí | Người 1 | Chặn |
| Kho lưu trữ backup off-site (S3, NFS, SSH...) | Người 1 | Cao |
| Chỉ định đầu mối người vận hành (tên/email) | Nhóm | Cao |
| Kênh webhook cảnh báo (Slack, PagerDuty, email...) | Người 1 / Người 4 | Cao |
