# Cố định hàng đợi và kiểm duyệt trực tiếp từ bài đăng — 27/11/2026

Làm trong checkout `D:/Workspace/Safe-Space`, nhánh `kmt`, sau bản demo `d543246`. Yêu cầu: giữ phần đầu hàng đợi khi cuộn, giữ nút Làm mới trên thanh điều khiển, cho mod/admin ẩn bài/bình luận và cấm tác giả ngay từ bài đăng, chỉ mở một menu ba chấm.

## Thay đổi

| Phần | Hành vi mới |
| --- | --- |
| Hàng đợi | Chỉ vùng danh sách cuộn; nhóm kiểm duyệt, tiêu đề, tìm kiếm, bộ lọc và pager đứng yên. Header bảng sticky. Desktop giữ Làm mới cùng dòng; mobile giữ cạnh Đang chờ/Đã xử lý, bộ lọc bố trí phía dưới |
| Menu ba chấm | Click sang bài khác đóng menu trước; click ra ngoài hoặc Escape đóng menu. Popup nằm bên trái nút để không che nút của bài tiếp theo. Escape trong menu phản hồi giữ hộp chi tiết bài đăng |
| Ẩn trực tiếp | Mod/admin chọn Ẩn nội dung từ bài hoặc phản hồi đang công khai; chọn mẫu theo policy hiện hành hoặc tự viết, sửa lý do và xác nhận. Có thông báo cho tác giả, audit/quyết định và quyền khiếu nại như luồng hàng đợi |
| Cấm trực tiếp | Menu Cấm tài khoản mở ngay tab quyết định của hồ sơ tác giả, mặc định BAN, chọn thời hạn 1/3/6/24 giờ, mẫu lý do có thể sửa và bước xác nhận. Không cần spam alert, ML flag hoặc LLM brief |

API mới `POST /api/comments/{id}/moderate` chỉ cho moderator/admin, chỉ chuyển nội dung PUBLISHED sang ẩn; không cho tự xử lý nội dung của mình. Khóa case theo thứ tự case → comment, CAS trạng thái nội dung và dùng chung hàm quyết định hiện có để tránh ghi hai quyết định hoặc hồi sinh nội dung đã xóa. `MODERATOR_DIRECT` phân biệt nguồn case với ML/report. Không thêm migration, không đổi thresholds/model/prompt.

Quyền cấm/gỡ cấm, expected moderation version, chống tự cấm và giới hạn xử lý mod/admin tiếp tục được kiểm tra ở API tài khoản hiện có. Tài khoản thường không có thao tác mod; API vẫn chặn yêu cầu giả mạo.

## Kiểm thử và lỗi tìm được

- Product browser: **15 passed**; gồm freeze sau khi cuộn 600px tại 1280/1920/950/390px, header bảng đứng yên, không tràn toolbar và menu độc quyền. Screenshot tại `logs/evaluation/direct-moderation-20261127/queue-fixed-*.png`.
- PostgreSQL: **10 ca direct-hide race passed**, 254 ca cũ deselected trong lượt này. Hai mod tranh chấp: đúng một quyết định; mod ẩn cùng lúc tác giả xóa: cuối cùng DELETED và case CLOSED nếu đã tạo. Không tạo brief.
- Backend workflow/spam hiện có: **37 passed**; 3 ca mới chạy riêng sau sửa fixture: **3 passed**, gồm post/reply không có prediction, ẩn → thông báo → appeal → phục hồi; quyền, thiếu lý do, self/duplicate/deleted handling. Lượt đầu fixture thiếu idempotency_key (NOT NULL) đã sửa; không thay schema để né lỗi test.
- Browser API thật: **7 luồng cũ qua** trong lượt chạy đầy đủ; sau sửa label/endpoint kiểm chứng trong test, **1 luồng mới qua** bằng `--grep 'moderator hides'` (23,4 giây). Kiểm tra chọn/sửa mẫu, ẩn phản hồi không có case ML, notification, appeal và BAN không có spam alert; API chặn tác giả đăng tiếp. Thêm aria-label ổn định cho textarea; test kiểm tra dữ liệu mod qua endpoint moderation, giữ nguyên ownership của endpoint dành cho tác giả.
- Lượt đầu menu cũ che nút ba chấm bài tiếp theo; sửa vị trí popup và regression qua. Một ca product chạy lúc Vite cập nhật source fail tạm; bộ source ổn định chạy lại 15/15 qua.
- Ruff, Prettier, TypeScript/Vite build, diff whitespace và 8 cấu hình Compose qua. Test ML/LLM demo trong runner SQLite là fixture deterministic; kiểm tra public tách riêng.

### Lỗi production phát hiện trong bước dọn smoke

Luồng public đã qua ẩn trực tiếp, notification, appeal và BAN, nhưng LIFT trả 503. Đã tái hiện bằng role `ss_api` trên PostgreSQL tạm: code flush action trước rồi UPDATE `target_action_id`, trong khi cột liên kết lịch sử chỉ được INSERT, không được UPDATE. Sửa bằng cách đặt liên kết ngay trong constructor trước flush; không mở rộng grants. Regression trước sửa: 1 failed/10 passed; sau sửa: **11 passed**, bao gồm BAN → LIFT thực hiện bằng restricted role, kiểm chứng liên kết và quyền append-only.

Một lần chạy public trước đó bị `ECONNRESET` lúc đăng nhập, chưa tới các thao tác kiểm duyệt; giữ log riêng `live-network-reset.txt`. Không quy lỗi transport đó cho logic moderation. Lượt có LIFT 503 giữ tại `live-before-lift-fix.txt/json`; bài test đã soft-delete. Sau cập nhật, gỡ cấm cho đúng tài khoản synthetic cũ qua API, xác nhận lại restriction; không sửa tay dữ liệu hoặc quyền DB.

Logs trong `logs/evaluation/direct-moderation-20261127/`; PostgreSQL runner hỗ trợ `./scripts/test-pg-races.ps1 -TestFilter direct_hide` để tái kiểm tra bộ mới mà không chạy lại mọi ca lịch sử.

Runner browser hỗ trợ `scripts/test_accounts_e2e.py --grep 'moderator hides'`. Dùng Node chạy Playwright CLI trực tiếp để filter chứa khoảng trắng hoạt động trên Windows, tránh lỗi quoting của `cmd /c` với đường dẫn `Program Files`.

## Bảo toàn và cập nhật demo

Trước cập nhật đã dump/restore kiểm chứng PostgreSQL schema 010, 12 users, 30 comments, 16 cases, 7 decisions và 85 audit. Backup: `backups/pre-vercel-20261127-141625-5b79c9/`, SHA-256 `1f5fe657773633d1ad43e4b7af0e8d4c72a91de17c82d8f216aedd357c519a44`; grants API/worker đúng. Giữ image rollback của 5 service tại các tag `pre-direct-moderation-20261127`, metadata trong `rollback-images.json`.

Chỉ rebuild/recreate API/worker/dispatcher có source backend thay đổi và deploy React lên project Vercel hiện có. ML/model, DB volume và tunnel đang khỏe được giữ; Nginx restart để cập nhật địa chỉ container API. Không reset tài khoản, xóa dữ liệu thật hoặc tạo tunnel mới không cần thiết.

Frontend Vercel READY tại `https://thraeds.vercel.app`, deployment `thraeds-17y6p614l-ptu2.vercel.app`, commit `11f72207d0a321cdd76d0e1108c8e42402042122`. Backend bổ sung bản sửa LIFT `bed9b53`; đã rebuild/recreate và health khỏe. Frontend không thay đổi trong hotfix LIFT. Chưa push GitHub.

**Smoke HTTPS cuối: PASS**, 1 case/35,3 giây trên frontend thật và primary MiniLM/PostgreSQL/API role thật. Mod chọn mẫu/sửa lý do rồi ẩn phản hồi vốn PUBLISHED và chưa có case ML; không sinh brief LLM. Tác giả nhận notification và gửi được appeal. Mod BAN từ menu bài gốc khi không có spam alert; API chặn tác giả đăng tiếp. Cleanup LIFT trả 201, cả hai DELETE trả 200. Tài khoản synthetic từ lượt LIFT lỗi trước cũng đã được gỡ cấm qua API, có `recovered-cleanup.json`.

Evidence cuối: `live-final.txt`, `direct-moderation-live.json`, `direct-hide-live.png`, `direct-ban-live.png`, `roles-before-lift-fix.txt`, `roles-after-lift-fix.txt`, `final-cleanup-verification.json` trong thư mục log của đợt này. Ảnh popup live đã được kiểm tra trực quan. Khi mở tab Vercel cũ, tải lại trang để nhận bundle mới.

Smoke public dùng tài khoản/nội dung synthetic riêng; sau test gỡ lệnh cấm của tài khoản thử và soft-delete bài thử bằng API ownership, giữ audit. Chạy lại:

```powershell
$env:PLAYWRIGHT_CHANNEL='msedge'
.\.venv\Scripts\python.exe scripts/test_vercel_demo.py --spec moderation-live
```

## Cách dùng

1. Đăng nhập mod/admin, mở bảng tin hoặc phần phản hồi của một bài.
2. Chọn ba chấm đúng bài/phản hồi → **Ẩn nội dung** → chọn mẫu, sửa lý do → **Xác nhận ẩn**. Tác giả xem lý do và gửi khiếu nại từ Trang cá nhân.
3. Hoặc ba chấm → **Cấm tài khoản** → chọn thời hạn/mẫu, sửa lý do, xác nhận đã xem bằng chứng → **Lưu quyết định tài khoản**. Đây là quyết định thủ công của mod, không yêu cầu AI gắn cờ.
4. Gỡ cấm sớm và xử lý khiếu nại trong hồ sơ tài khoản/hàng đợi như trước. Cấm tài khoản giới hạn đăng bài/phản hồi; ẩn nội dung là thao tác riêng.

Các khoảng trống chất lượng AI, load/soak và vận hành dài hạn giữ theo [báo cáo demo trước](vercel-demo-2026-11-27.md); thay đổi này không chứng nhận các mục đó.

## Theo dõi CI sau push

Đã push `kmt` và merge fast-forward vào `main` tại `29372c6`. Workflow GitHub Actions chạy Linux phát hiện một assertion inventory API chưa cập nhật: test kỳ vọng 45 operation nhưng endpoint kiểm duyệt trực tiếp làm tổng tăng thành 46. Lượt CI này có 215 passed, 11 skipped, 281 deselected và đúng một failure; job images đạt, các bước browser phía sau pytest chưa chạy.

Cập nhật inventory thành 46 và bổ sung endpoint `POST /api/comments/{comment_id}/moderate` vào bảng kiểm schema cụ thể, yêu cầu HTTP 200 trả `CaseResponse`. Giữ nguyên kiểm tra schema cho toàn bộ endpoint và toàn bộ các bước CI; không bỏ qua test lỗi. Thay đổi này chỉ sửa kiểm tra hợp đồng API, không thay runtime demo.

Lượt CI tiếp theo trên `kmt` (`45963059241`) qua 217 test Python, 11 test quyền PostgreSQL và 15 test product. Bước accounts browser có 7 passed/1 failed: test spam dùng selector toàn trang `Mở case`, nhưng ca direct-hide chạy trước để lại một appeal hợp lệ trong cùng DB tạm, nên có hai hàng cùng chứa nút này. Sửa selector để chọn hàng chứa đúng nội dung toxic do test spam tạo; giữ nguyên ca direct-hide/appeal và toàn bộ các assertion nghiệp vụ. Đây là lỗi chọn fixture khi chạy chung cả bộ, không thay UI hoặc dữ liệu production.

Lượt browser chạy chung trên Windows còn chạm cap đăng nhập 15 request/phút vì nhiều test dùng cùng loopback IP: màn đăng nhập trả đúng 429 `Thử lại sau một phút`. Server `tests/accounts_e2e_server.py` bổ sung endpoint reset bộ đếm in-memory chỉ cho fixture loopback, không xuất hiện trong OpenAPI; `beforeEach` gọi endpoint này để mỗi ca bắt đầu với bộ đếm mới. Không thêm endpoint vào backend production, không nới cap và không tự retry/bỏ qua assertion đăng nhập sai mật khẩu. Thêm `frontend/.gitattributes` giữ LF khi checkout trên Windows để Prettier nhất quán với Linux; không đổi logic frontend.

Endpoint fixture dùng `/api/__test__/reset-rate-limits` để đi qua đúng Vite API proxy; lượt thiết lập ban đầu đặt ngoài `/api` trả 404 đã sửa. Sau sửa, toàn bộ accounts browser trên Windows/Edge **8 passed (1,8 phút)** trong cùng một DB tạm, gồm cả direct-hide, spam, đăng nhập sai/đúng và hai kết quả appeal. Ruff/Prettier qua. Log CI giữ tại `logs/evaluation/ci-20261127/` (Git ignore).
