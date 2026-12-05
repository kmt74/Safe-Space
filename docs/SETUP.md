# Cài đặt và cấu hình

## Dependencies

Dùng Python **3.12**, Node.js **22**, Git; Docker Engine/Desktop và Compose cần cho các stack Docker. Các lệnh PowerShell chạy tại repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/windows.lock ruff==0.14.5
npm.cmd --prefix frontend ci
```

Linux: `.venv/bin/python`, `requirements/linux.lock`, `npm`/`npx`. Không ghi đè lock Linux bằng `pip freeze` từ Windows. [Chính sách dependencies](../requirements/README.md).

## Native local

```powershell
.\.venv\Scripts\python.exe scripts/local.py
```

Launcher tạo `.env` từ [mẫu](../config/.env.example) và sinh `ML_SERVICE_TOKEN` khi file chưa tồn tại, sau đó mở ML, migration/seed policy, API, dispatcher và Vite. `.env` hiện có được giữ nguyên. Các cổng 8000, 8001 và 5173 phải trống; `--stop` chỉ dừng tiến trình launcher đã ghi nhận.

Cấu hình baseline/offline:

```dotenv
APP_ENV=development
DATABASE_URL=sqlite:///./data/safespace.db
WORKER_DATABASE_URL=
JOB_MODE=local
RATE_LIMIT_BACKEND=memory
ML_MODE=baseline
MODEL_DIR=./artifacts/current
ML_FALLBACK_ENABLED=false
LLM_PROVIDER=demo
LLM_FALLBACK_PROVIDER=
LLM_FALLBACK_MODEL=
COOKIE_SECURE=false
ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Giữ service token ngẫu nhiên do launcher tạo. Nếu tự copy environment mẫu, thay placeholder `ML_SERVICE_TOKEN` bằng token riêng trước khi chạy. Không thay toàn bộ file cấu hình máy đang dùng bằng khối ví dụ trên.

Mở **http://localhost:5173**. `LLM_PROVIDER=demo` tạo brief minh họa; không gọi dịch vụ bên ngoài. `ML_MODE=demo` chỉ dành cho test/minh họa; baseline dùng model thật trong Git.

### Tài khoản

Tài khoản thường đăng ký trên giao diện khi `REGISTRATION_ENABLED=true`. Đăng ký hiện không yêu cầu xác minh email; không có luồng SMTP/reset password tự phục vụ đang hoạt động. Quản trị tài khoản dùng CLI:

```powershell
.\.venv\Scripts\python.exe -m backend.create_admin
.\.venv\Scripts\python.exe -m backend.manage_user --help
```

Environment mẫu bật `DEMO_SEED=true`, tạo `author@safespace.local`, `moderator@safespace.local`, `admin@safespace.local` với `DEMO_PASSWORD` cho local. Seed không đổi mật khẩu tài khoản đã có. Đặt `DEMO_SEED=false` khi dùng dữ liệu riêng hoặc môi trường public; tạo admin bằng CLI nhập mật khẩu tương tác.

## Model ML

Baseline TF-IDF + Logistic Regression nằm trong `artifacts/current/` và đã có manifest/checksum. Bundle Transformers như MiniLM nhận riêng, cùng tokenizer, thresholds và các file đã seal:

```powershell
.\.venv\Scripts\python.exe scripts/model_release.py verify artifacts/current
.\.venv\Scripts\python.exe scripts/model_release.py verify artifacts/minilm-v1/minilm-v1
```

Chỉ chạy lệnh thứ hai khi đã đặt đúng bundle. Chọn:

```dotenv
ML_MODE=transformer
MODEL_DIR=./artifacts/minilm-v1/minilm-v1
ML_FALLBACK_ENABLED=true
ML_FALLBACK_MODEL_DIR=./artifacts/current
```

Native cần PyTorch/Transformers tương thích bundle; [requirements/ml.txt](../requirements/ml.txt) là dependency bổ sung, không phải full lock của một release ML. Docker dùng target `transformer` qua overlay `deploy/compose/ml.yml`. Alias cũ `distilbert` vẫn được đọc để giữ tương thích; không chỉnh manifest đã seal chỉ để đổi tên mode.

## Provider LLM

Không có model thật được chọn mặc định. Chọn model ID tài khoản của mình được phép dùng và key tương ứng:

| `LLM_PROVIDER` | Model chính | API key |
| --- | --- | --- |
| `demo` | Template offline | Không cần |
| `gemini` | `GEMINI_MODEL` | `GEMINI_API_KEY` |
| `anthropic` | `ANTHROPIC_MODEL` | `ANTHROPIC_API_KEY` |
| `openrouter` | `LLM_MODEL` | `OPENROUTER_API_KEY` |

Fallback tùy chọn dùng `LLM_FALLBACK_PROVIDER` và `LLM_FALLBACK_MODEL` cùng key của provider đó. Cặp provider/model phải khác cặp chính; cùng provider được phép nếu model khác. Hai model cùng provider vẫn dùng chung gateway, quota và thông tin xác thực. Để hai biến fallback trống khi không dùng.

OpenRouter dùng `OPENROUTER_OUTPUT_MODE=json_schema` hoặc `tool` theo khả năng model; cả hai đều kiểm tra đầu ra tại server. `OPENROUTER_REASONING=default` giữ lựa chọn của provider. `GEMINI_THINKING_LEVEL=default` không gửi override; chỉ đặt level khác khi model hỗ trợ. [Mẫu đầy đủ](../config/.env.example) chứa timeout, ngân sách token và quota.

Sau khi thay đổi cấu hình, khởi động lại API/ML/dispatcher/worker liên quan. `scripts/check_ai.py` kiểm tra ML; thêm `--check-llm` sẽ gọi provider thật và dùng quota.

## Demo HTTPS

Cần Docker đang chạy, bundle ML thật, provider/model/key LLM hợp lệ trong `.env` hoặc shell:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py
.\.venv\Scripts\python.exe scripts/demo.py --status
.\.venv\Scripts\python.exe scripts/demo.py --stop
```

Launcher tạo project `safespace-demo`, PostgreSQL/Redis riêng, admin và URL Quick Tunnel. URL ở `logs/demo/url.txt`; thông tin admin ban đầu ở `logs/demo/admin.txt`, chỉ người vận hành được đọc. Dùng URL HTTPS để thử secure cookie; origin 18080 chỉ bind loopback.

`.env.demo` giữ mật khẩu DB/admin, service token, đường dẫn bundle và lựa chọn AI. **API key LLM được đọc từ `.env` riêng tư hoặc shell tại lúc chạy, không chép vào `.env.demo`.** Shell ưu tiên hơn file. Khi chạy Docker Compose trực tiếp với `.env.demo`, cần truyền API key qua shell.

Muốn cập nhật lựa chọn AI từ `.env` mà giữ mật khẩu/token/domain của stack:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py --sync-ai-env
```

Lệnh này chỉ cập nhật cấu hình; sau đó chạy lại launcher để áp dụng. Không xóa `.env.demo` hoặc volume để đổi model: PostgreSQL cần giữ mật khẩu tương ứng dữ liệu hiện có. Native SQLite và demo PostgreSQL là hai DB riêng, không tự chuyển tài khoản/bài viết.

## Frontend Vercel

Chọn project của mình, thay tên `thraeds-demo-cua-ban` ở các lệnh:

```powershell
npx.cmd --yes vercel@66.6.0 login
npx.cmd --yes vercel@66.6.0 project create thraeds-demo-cua-ban
npx.cmd --yes vercel@66.6.0 --cwd frontend link --yes --project thraeds-demo-cua-ban
.\.venv\Scripts\python.exe scripts/deploy_vercel.py --restart-backend
```

Vercel CLI được pin cùng phiên bản launcher. Bỏ qua `project create` khi project đã có. Frontend gọi `/api/*` cùng origin; Vercel proxy qua `BACKEND_ORIGIN`. Backend, DB, ML và key ở máy Docker, phải tiếp tục bật. URL ở `logs/vercel/url.txt`; `.vercel/` là liên kết riêng của máy và được ignore.

Dùng `scripts/deploy_vercel.py` khi chỉ deploy frontend và backend hiện vẫn chạy; thêm `--restart-backend` khi cần rebuild backend/tạo tunnel mới. Dừng bằng `scripts/demo.py --stop`, giữ dữ liệu. Không chạy demo thông thường khi đang duy trì chế độ backend cho Vercel.

## Cập nhật và xử lý lỗi

Sao lưu đúng DB trước migration; xem [vận hành](OPERATIONS.md). Native khởi động lại qua `scripts/local.py`; demo/Vercel dùng launcher tương ứng. Chỉ sửa `.env` không tự đổi cấu hình đã lưu trong `.env.demo`.

| Hiện tượng | Kiểm tra |
| --- | --- |
| Bundle thiếu hoặc sai mode | Thư mục có `manifest.json`, đúng release/checksum; không trỏ vào thư mục ZIP ngoài cùng |
| Vercel tải web nhưng API lỗi | Máy backend, Docker và tunnel; chạy lại launcher để cập nhật origin |
| Không đăng nhập được bằng tài khoản cũ | Xác nhận đúng SQLite/PostgreSQL và stack; giữ volume/mật khẩu DB |
| Brief chờ hoặc thất bại | Worker/dispatcher, model/key/quota; moderator vẫn quyết định thủ công |
| Cổng bận | Xác định đúng instance; không reset DB để sửa lỗi cổng |

Server với domain riêng, HTTPS và backup ngoài host: [hướng dẫn triển khai](../deploy/README.md).
