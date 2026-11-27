# Kiểm thử và sửa luồng demo Vercel ngày 27 tháng 11 năm 2026

Mục tiêu được giao: xác minh các giả thiết trong bản rà soát, ghi lỗi, sửa và ưu tiên luồng demo công khai trên Vercel. Làm trên `kmt`, kế thừa source `bff47eb`; giữ database demo hiện có.

## Lỗi và kế hoạch xử lý

| Giả thiết hoặc lỗi | Bằng chứng ban đầu | Xử lý và trạng thái |
| --- | --- | --- |
| Phản hồi tìm kiếm cũ ghi đè từ khóa mới | Regression fail trên bản cũ | Thêm abort/sequence/context guard, scope user/query/page; regression qua |
| Một lần chuyển tab gọi refresh hai lần và tải dữ liệu tab khác | Regression fail, probe cũ ghi 22 request | Một effect kích hoạt tải; chỉ fetch danh sách của tab đang xem và dữ liệu badge; regression qua |
| Popup tạo bài thiếu accessible name, trap focus và Esc | Regression fail trên bản cũ | Hook Dialog cho compose và report/appeal; khóa đóng khi đang gửi; regression qua |
| Feed/search dừng ở 50 kết quả | API có offset nhưng UI chưa dùng | Thêm pager và reset trang tìm kiếm khi đổi từ khóa; regression nhiều trang qua |
| Prettier fail | Hai file cũ sai format | Chuẩn hóa file sửa; chạy lại gate trước deploy |
| Race test không khởi tạo khi chạy cùng SQLite integration | Cổng 19001/19002/18000 bị kế thừa do Compose merge | Dùng `!override` cho ports, thêm kiểm tra cấu hình không còn kế thừa; 254 race cases qua |
| Public API 502 | Docker vừa bật, tunnel demo vẫn exited | Đã khởi động stack, tạo lại tunnel, cập nhật backend origin và deploy Vercel; health và browser live qua |
| Vercel chặn author của commit merge từ main | CLI JSON `TEAM_ACCESS_REQUIRED`; current HEAD author khác owner được dùng ở các deployment READY trước | Tạo commit chứa thay đổi bằng Git identity `kmt74` đã cấu hình sẵn; launcher giải thích lỗi mà không echo token. Không sửa author commit cũ hoặc membership |
| Content appeal thiếu browser E2E backend thật | Bộ cũ chỉ có account/spam appeal và content API/mocks | Thêm hai kịch bản UI content UPHELD/OVERTURNED, có dispatcher demo riêng trong runner SQLite |

## Các bước bảo toàn dữ liệu

Docker metadata xác nhận stack Vercel dùng project `safespace-demo`, cấu hình trong checkout D và volume `safespace-demo_production_postgres`. DB active là revision `010`, cùng source. SQLite `009` trong bản rà soát là DB native riêng, không phải DB Vercel.

Đã tạo dump PostgreSQL trước cập nhật, đọc archive, đối chiếu SHA-256 và restore vào container PostgreSQL tạm không có network. Bản restore có revision `010`, 10 users, 19 comments, 9 cases, 5 decisions, 53 audit; quyền API đọc comment và worker không đọc comment/không insert decision đúng. Container restore đã dọn; backup được giữ trong `backups/pre-vercel-20261127-123949-646458/`, hash `96dea8e4295f031152f94b8f0f1e8f42217cadf7736e8c4f92d9b9096845fbd8`.

Đây là backup/restore trước deploy trên cùng máy; không thay bằng chứng scheduler hoặc off-site restore. Không reset volume, đổi mật khẩu, chuyển DB hoặc tự nâng sang migration `011` của nhánh LLM chưa hợp nhất.

## Kiểm chứng

- PostgreSQL role tests: **10 passed** trên DB tạm.
- PostgreSQL race tests: **254 passed**, 739,67 giây; stack/volume test đã tự dọn. Bao gồm quyết định đồng thời, version policy, appeal trùng, RBAC, notification/audit, spam và owner deletion.
- Integration SQLite/Redis/Celery/fault: **17 passed**, 160,63 giây; stack test đã tự dọn.
- Product browser: 3 regression mới fail trước sửa; **13 passed** sau sửa, bao gồm pagination và phản hồi private cũ sau đổi user.
- Browser API thật + SQLite: **7 passed** trên source cuối; có hai vòng content appeal UPHELD/OVERTURNED, notification và visibility cuối. ML/brief trong bộ này là deterministic demo, tách biệt với smoke public.
- Deploy unit tests: **6 passed**, gồm regression thông báo author access và không rò CLI secrets.
- Backup/restore: **PASS**, counts và grants khớp.
- Ruff lint/format, Prettier, TypeScript/Vite build và cả 8 topology Compose: **PASS**. Bundle JS gzip 95,10 kB.
- Browser trên Vercel thật: **1 passed**, khoảng 1,2 phút; có primary MiniLM, Gemini, PostgreSQL và Celery thật. Một brief cần retry; xem chi tiết bên dưới.

Log chi tiết tại `logs/evaluation/vercel-fix-20261127/`. Kết quả unit 211 của lượt rà soát trước giữ nguyên phạm vi; không cộng lẫn vào các bộ test mới.

## Tài liệu đối chiếu

- [React useEffect](https://react.dev/reference/react/useEffect): cleanup khi dependency thay đổi; bỏ qua response lỗi thời để tránh race trong fetch. Source dùng AbortController cùng sequence và scope user/view, regression cố tình đảo thứ tự response.
- [WAI-ARIA modal dialog](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/): accessible name, Tab/Shift+Tab trong popup, Escape và trả focus cho nút mở. Đã kiểm bằng bàn phím; chưa thay thế kiểm thử screen reader toàn diện.
- [Docker Compose merge](https://docs.docker.com/reference/compose-file/merge/): `!override` thay toàn bộ danh sách ports, cần Compose từ 2.24.4.
- [Vercel project collaboration](https://vercel.com/docs/deployments/troubleshoot-project-collaboration): commit author cần quyền tương ứng trong project/team; dùng commit mới của danh tính đã cấu hình và có lịch sử deploy READY, không tự giả metadata hoặc đổi quyền team.

## Kết quả public sau sửa

- **URL:** https://thraeds.vercel.app. Vercel deployment `thraeds-42vxl3khc-ptu2.vercel.app` READY, commit ứng dụng `d543246797dbe1ef56ff63a4d52e289be8bb706c` trên `kmt`. Chưa push GitHub trong lượt này.
- Backend giữ schema `010`, model chính `minilm-v1`, fallback `baseline-20261103-185321`, Celery, `gemini-3-flash-preview`, prompt `moderator-brief-v2`. Dữ liệu trước deploy 10 users/19 comments được giữ; không nhập DB SQLite khác.
- Hai browser context riêng chạy UI đăng ký, reload giữ session, compose bài thường PUBLISHED và bài công kích HELD, đăng nhập admin, tìm/mở case, Gemini READY, HIDE, notification, content appeal, Gemini READY và OVERTURNED. Kiểm tra public visibility 404 → 200 đúng thời điểm; mobile 390×844 không tràn ngang.
- Hai prediction dùng primary, `fallback_used=false`; thời gian ML ghi nhận 101,31 ms và 42,09 ms. Đây là hai mẫu routing phía server, **không phải p95/khả năng tải của hệ thống**.
- Brief đầu READY sau 1 attempt, attempt cuối 4.855,78 ms; tổng từ tạo job đến cập nhật cuối **5,62 giây**. Brief appeal READY sau 2 attempts, tổng **47,56 giây**; attempt đầu chạy khoảng 40,1 giây theo worker log, lần cuối 6.514,11 ms. Không dùng duration lần cuối để báo tổng thời gian chờ. Một lượt retry này không chứng minh chất lượng/availability 90%.
- Log không lưu đủ chi tiết đã lọc của attempt lỗi đầu để phân biệt provider/network. Thời lượng phù hợp timeout 40 giây là **suy luận**, không phải mã lỗi provider đã xác minh. Theo dõi LLM-01: ghi error code/status và elapsed từng attempt, giữ secret/content khỏi log, đánh giá deadline/fallback trên sample đủ lớn trước khi đổi cấu hình.
- `/api/health` HTTPS 200; cookie Secure/HttpOnly/SameSite=Lax; mutation Origin lạ 403; API `Cache-Control: private, no-store`. Đây là kiểm tra proxy/auth cụ thể, không thay thế security audit đầy đủ.
- Cuối smoke: một account synthetic được giữ, hai bài synthetic đều DELETED qua API ownership, case CLOSED. Đối chiếu DB vẫn có đúng **10 user và 19 comment không thuộc smoke**. Audit/quyết định được giữ.

Evidence được giữ tại `logs/evaluation/vercel-fix-20261127/`: `deploy-after.txt`, `live-demo.txt`, `public-verification.json`, `live-db-verification.json`, `live-brief-timing.json`, `worker-live.txt` và `demo-author-mobile.png`. Thông tin secret nằm ngoài Git; tài khoản admin vẫn ở file local cũ. Smoke được chạy từ máy backend qua URL HTTPS công khai; chưa có xác nhận thao tác từ một mạng vật lý khác.

Giữ máy backend, kết nối mạng và Docker bật khi demo. Nếu tunnel đã dừng hoặc PC khởi động lại, dùng lệnh `scripts/deploy_vercel.py --restart-backend` trong README để tạo tunnel và cập nhật origin Vercel. URL Vercel cố định; Quick Tunnel phía backend thay đổi sau lần tạo lại.

## Trình tự cập nhật demo

1. Chạy regression source, roles/integration/races và browser trên DB riêng; xử lý các lỗi có tác động demo.
2. Giữ image cũ cho rollback; backup đã restore kiểm chứng; build code mới với head `010`.
3. Khởi động lại backend/tunnel bằng launcher hiện có; cập nhật `BACKEND_ORIGIN` của project Vercel đã link và deploy frontend.
4. Kiểm tra qua HTTPS thật: đăng ký/đăng nhập, normal publish, ML hold, Gemini brief READY, moderator HIDE, thông báo, appeal và khôi phục; xóa nội dung test bằng API ownership.
5. Ghi URL, version, kết quả, hướng dẫn chạy lại và giới hạn máy/tunnel; giữ các khoảng trống ML/LLM quality và vận hành dài hạn tách khỏi việc demo hoạt động.

## Kịch bản trình diễn cho mọi người

1. Giữ Docker và máy backend chạy. Mở `https://thraeds.vercel.app`; người tham gia đăng ký tài khoản thường, không chia sẻ admin password. Người trình diễn dùng admin hiện có, xem thông tin đăng nhập ở `logs/demo/admin.txt` trên máy này.
2. Tác giả đăng câu tiếng Anh: `Thank you for your thoughtful explanation and helpful ideas.` Bài xuất hiện trên bảng tin. Có thể thử phản hồi, thích, lưu và tìm kiếm.
3. Tác giả đăng câu test có công kích: `You are an idiot and your ideas are stupid.` Nội dung được giữ chờ; tác giả theo dõi ở Trang cá nhân. Chỉ dùng nội dung tổng hợp để demo.
4. Moderator mở Kiểm duyệt, tìm bài, mở case; xem ML scores, policy, trạng thái và nội dung Gemini brief. Moderator tự đối chiếu bằng chứng và ghi lý do trước khi ẩn/cho phép. Nếu AI lỗi, có thể quyết định thủ công và thử tạo brief lại; không gọi dữ liệu demo là kết quả Gemini.
5. Tác giả vào Hoạt động để xem lý do, Trang cá nhân → Tùy chọn → Khiếu nại quyết định. Moderator mở lại case appeal, ghi lý do và chọn giữ hoặc chấp nhận khiếu nại. Tác giả nhận thông báo mới; nội dung công khai theo kết quả cuối.
6. Xóa bài test của chính mình sau buổi demo. Không reset DB/volume để dọn dữ liệu.

Smoke tự động `scripts/test_vercel_demo.py` chỉ chạy khi được gọi riêng; test mặc định skip file `demo-live.spec.ts`. Nó dùng hai browser context độc lập, primary ML (assert không fallback), hai job Gemini brief (retry có thể gọi thêm), kiểm tra notifications/visibility và mobile overflow. Chỉ soft-delete bài do tài khoản synthetic tạo; account và audit được giữ để truy vết. Các lần chạy tiếp theo lưu `public-demo-checks.json` trong output Playwright, gồm attempts/thời gian chờ và kết quả cleanup; lượt đầu được đối chiếu thêm bằng DB/worker log như trên.

## Phần còn lại sau đợt sửa demo

| Ưu tiên | Việc và tiêu chí xong | Liên hệ kế hoạch gốc |
| --- | --- | --- |
| P1 | Chốt release ML, dataset test độc lập và metrics trên cùng protocol; đồng thời recall >=85% và review <=30%, công bố FN/FPR theo slice | ML-01/02; FR-01/02/03, REQ-01/02 |
| P1 | Review nhánh LLM v3/fallback, deadline toàn job, chấm rubric có mẫu số bao gồm lỗi; hai brief live thành công không chứng minh suitability >=90% | REL-02, LLM-01/02; FR-05, REQ-03 |
| P1 trước buổi đông người | Đo tải nhiều account, routing p95, fallback/pending/429, hàng đợi và soak; chọn số người phù hợp máy, không suy capacity từ health hoặc một browser smoke | QA-05; REQ-07, PROD-04 |
| P1 nếu cần phục vụ liên tục | Backup ngoài host, scheduler và alert thực nhận, đo recovery; chạy thử rollback image + DB trên clone. Image cũ được giữ chưa có nghĩa rollback runtime đã thử | OPS-01/02; PROD-05/06/07 |
| P2 | Tách data hooks và màn hình lớn khỏi main.tsx theo từng bước, thêm query cache/dedup khi profile chứng minh cần; giữ regression race/session. Kiểm thử screen reader, focus report/appeal và nested popup sâu hơn | FE-03/04, DOC-01 |
| P1 nghiệm thu đầy đủ | Post-publish report/manual review khi AI lỗi, các boundary input, human study manual/assisted và đối chiếu yêu cầu/policy của nhóm | QA-01/03/06, DOC-01 |

FE-01, FE-02, phần format của REL-01 và các case QA-02 hiện có đã được kiểm chứng trong lượt này. FE-04/05 đã sửa phần demo (compose/report/appeal keyboard và feed/search pagination); chưa chứng nhận toàn bộ accessibility/UX. Ma trận CSV trong bản rà soát giữ snapshot ban đầu; dùng báo cáo này làm cập nhật tiếp theo, không đọc trạng thái historical 502/format fail như kết quả sau deploy.
