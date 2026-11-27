# Tối ưu Safe-Space: cách kiểm thử, lỗi phát hiện, xử lý và kết quả đo lại

Ngày tổng hợp: **28/11/2026**. Các mốc thời gian bên dưới dùng múi giờ **Asia/Bangkok (UTC+7)**.

**Kết quả:** sau sửa, hệ thống phục vụ được workload **100 phiên đăng nhập trong 10 phút qua Vercel thật**: **1.924/1.924 lượt đăng bài/trả lời thành công**, không có HTTP 429, 5xx hoặc lỗi kết nối. Thời gian từ gửi nội dung đến client quan sát được kết quả phân luồng có p95 giảm từ **33,86 giây xuống 2,34 giây**. Đây là kết quả của workload đã đo, chưa phải số người dùng tối đa của hệ thống.

Bản này trình bày quá trình xử lý theo thứ tự vấn đề → bằng chứng → cách sửa → kiểm chứng. [Báo cáo kỹ thuật gốc](load-vercel-100-2026-11-27.md) giữ các chi tiết điều tra bổ sung.

## 1. Mục tiêu và môi trường đo

Mục tiêu là kiểm tra luồng demo công khai khi nhiều người cùng đọc feed, đăng bài, bình luận và like, đồng thời xác định chậm ở mạng, API, database hay ML trước khi quyết định nâng phần cứng.

Đường đi thực tế:

```text
HTTP generator / trình duyệt Edge
  → https://thraeds.vercel.app
  → Vercel rewrite → Cloudflare Quick Tunnel → Nginx
  → FastAPI → PostgreSQL / Redis / MiniLM chạy bằng Docker trên PC
```

- Frontend được truy cập trên Vercel; backend và ML vẫn chạy trên máy người dùng.
- Docker được cấp 20 CPU logic, khoảng 15,46 GiB RAM; API chạy một process Uvicorn.
- Baseline source: `2743528`; database schema `010`; model `minilm-v1` với thresholds `minilm-v1-calibrated-thresholds`.
- Lượt hai giữ cùng máy, model, tunnel và frontend. Cập nhật image API/dispatcher/worker cùng cấu hình demo; không nâng phần cứng hoặc thay schema.
- Image backend sau sửa: `sha256:edcbea03958ac9431611e240ddee6b94f07b94360367fad96e8aaa683a09796a`.

## 2. Cách kiểm thử

### Mô phỏng hành vi người dùng

Tạo riêng **100 tài khoản synthetic**, mỗi tài khoản có session riêng; kiểm tra đủ 100 identity qua `/api/auth/me` bằng HTTPS thật trước khi chạy tải. Session được chuẩn bị trước, vì vậy lượt đo này **không kiểm tra năng lực đăng ký/đăng nhập đồng loạt**.

| Hành vi của mỗi tài khoản | Nhịp dự kiến | Tải dự kiến của 100 tài khoản |
|---|---|---|
| Đọc feed/conversation, thông báo, trạng thái kiểm duyệt tài khoản | 3 GET mỗi 15 giây | Khoảng 20 request/giây |
| Đăng bài | 1 lần/phút | 100 bài/phút |
| Trả lời | 1 lần/phút | 100 trả lời/phút |
| Like | 1 lần/phút | 100 like/phút |

Phát tải theo lịch cố định trong **600 giây**, rải thời điểm bắt đầu giữa các tài khoản. Sau đó chờ request đang chạy và việc quan sát phân luồng hoàn tất. Số thao tác thực tế thấp hơn một chút so với lý thuyết do thời điểm bắt đầu/kết thúc.

Nội dung tiếng Anh có marker duy nhất để không hưởng lợi từ cache ML. Request đi qua Vercel, không giả IP, không tắt limiter và không tự retry khi nhận 429. Một trình duyệt Edge thật kiểm tra frontend cùng lúc; 100 phiên tải chính là HTTP session mô phỏng, không phải 100 trình duyệt hay 100 người ở các mạng khác nhau.

### Chỉ số và điều kiện đạt

| Chỉ số | Cách hiểu / ngưỡng đề xuất |
|---|---|
| HTTP p50/p95/p99 | Thời gian nhận response; p95 nghĩa là 95% quan sát nằm ở hoặc dưới mốc này |
| Routing quan sát từ client | Từ bắt đầu gửi đến quan sát được kết quả phân luồng; p95 < 3 giây |
| Routing audit phía server | Từ tạo nội dung đến hoàn tất phân luồng, đối chiếu trong database |
| Đọc | HTTP p95 < 1,5 giây |
| Độ tin cậy | Không có 429 ngoài dự kiến, 5xx hoặc lỗi kết nối với workload hợp lệ |
| ML và hàng đợi | Theo dõi primary/fallback/cache, pending, tuổi pending và drain cuối lượt |
| Tài nguyên | CPU, RAM, restart/OOM, log DB và các bước xử lý |

HTTP trả 201 chưa đủ chứng minh bài đã phân luồng xong; vì vậy đo riêng HTTP và routing. Probe theo dõi pending được thống kê riêng, không tính là hành vi của người dùng.

### Bảo vệ dữ liệu

Trước lượt đo có backup đã thử restore. Chỉ dùng tài khoản/nội dung synthetic, lưu dấu dữ liệu có trước để so sánh sau cleanup. Runner có giới hạn thời gian và dừng khi tỷ lệ lỗi đọc do transport/5xx vượt 20% trong cửa sổ gần nhất. Sau đo, tìm lại cả nội dung có thể đã được nhận dù client timeout, xóa qua API và thu hồi session test.

## 3. Lần một: baseline trước sửa

Request workload chạy **27/11/2026, 21:59:26–22:09:25**. Phát tải 600 giây; tổng thời gian gồm chờ hoàn tất khoảng **623,01 giây**.

| Thao tác | Request | Thành công | HTTP 429 | HTTP p95 |
|---|---:|---:|---:|---:|
| Đọc | 12.000 | 12.000 | 0 | 310,46 ms |
| Đăng bài | 983 | 598 | 385 | 439,01 ms |
| Trả lời | 938 | 537 | 401 | 563,87 ms |
| Like | 958 | 958 | 0 | 330,53 ms |

- Tổng workload: **14.879 request**, thêm **1.490 probe** theo dõi routing.
- Đăng/trả lời: chỉ **1.135/1.921** được nhận; **786 lượt bị 429, tương đương 40,92%**.
- Tỷ lệ lỗi chung chỉ 5,28%, nhưng con số này che mất mức lỗi lớn ở luồng ghi; cần xem từng loại thao tác.
- Không có 5xx hoặc lỗi kết nối. Generator không dừng sớm; scheduler lag p95 18,12 ms.
- 1.135 nội dung được nhận đều hoàn tất bằng model chính, không còn unresolved; **routing client p95 33.860,70 ms**.
- Toàn cohort gồm warmup và browser có 1.155 nội dung: routing audit server p95 **31.532,57 ms**, 168 nội dung vượt 3 giây; không có cache hit hoặc fallback.
- Edge kiểm tra 8 vòng: feed 8/8 thành công; đăng 5/8, trả lời 5/8 được nhận, các lượt còn lại 429; không lỗi JavaScript và không phát hiện tràn ngang mobile.

**Đánh giá lần một: phần đọc đạt, luồng đăng/trả lời cường độ cao không đạt.**

## 4. Vấn đề phát hiện và cách cô lập

### 4.1. Nhiều tài khoản bị gom vào quota theo IP

Lớp limiter cũ giới hạn ghi **40 request/phút/IP/đường dẫn**. Đăng bài và trả lời cùng dùng `POST /api/comments`, trong khi nhiều tài khoản có thể đi chung IP mạng/proxy.

786 response 429 trả thông báo `Thử lại sau một phút.` từ nhánh limiter trước endpoint. Các request này bị chặn trước khi xử lý DB/ML; vì vậy tăng CPU hoặc tốc độ model không giải quyết được lỗi này. 100 session cũng không đồng nghĩa với 100 IP công khai.

### 4.2. Retry đến hạn nhưng dispatcher chờ gần 30 giây

Khi thiếu slot ML, hệ thống đặt thời điểm thử lại sau 5 giây nhưng vẫn giữ `analysis_attempts = 0`. Dispatcher cũ chỉ lấy bài nếu đã có attempts hoặc bài đủ 30 giây tuổi. Retry đã đến hạn bị lọc ra như bài mới còn trong khoảng chờ an toàn.

Bằng chứng trên lượt thật: có pending đã đến hạn ở tuổi 21–28 giây trong khi budget ML chỉ dùng 15/120 hoặc 24/120. Với 168 nội dung routing chậm, đoạn phân tích có p95 **60,88 ms**, còn routing có p95 khoảng **32,15 giây**. Thời gian chờ trước phân tích chiếm phần lớn.

Để kiểm tra quan hệ nhân quả, dùng clone riêng cùng code/phần cứng, giữ hai lease ML rồi tạo hai nội dung:

1. Tại khoảng **5,91 giây**, retry đã đến hạn nhưng dispatcher cũ vẫn bỏ qua.
2. Gọi phân tích trực tiếp cho một nội dung: hoàn tất trong **313,12 ms**, published ở tuổi khoảng 6,22 giây.
3. Nội dung còn lại chỉ được dispatcher nhận sau mốc 30 giây: routing **30.249,54 ms**, đoạn phân tích chỉ **41 ms**.

Thực nghiệm dùng thời gian thật trên clone. Kết quả xác định được lỗi lịch recovery, không cần suy đoán từ CPU tổng.

### 4.3. Budget ML chưa khớp workload đích

Workload dự kiến tạo **200 nội dung mới/phút**, trong khi budget ML chỉ **120 lần/phút**. Khi sửa limiter để nhận đủ bài, cần đo model trước khi tăng budget.

Profile MiniLM đã warmup trên clone: mỗi cấu hình đo 40 request, không lỗi. Với nội dung 1.000 ký tự và concurrency 2, HTTP ML p95 **68,57 ms**, inference p95 **64,57 ms**, tốc độ quy đổi trong burst khoảng 1.972 lần/phút. Đây chỉ là microbenchmark, không phải sức chịu tải toàn hệ thống hoặc năng lực duy trì dài hạn.

### 4.4. Log cũ chưa đủ để chia nhỏ độ trễ

Access log chỉ cho biết endpoint/status, chưa giúp phân biệt chờ DB, quota, lease, HTTP tới ML, inference hoặc retry. Cần request ID và thời gian từng stage để nối log client–server.

### 4.5. Có phải hết phần cứng không?

Trong baseline, CPU cao nhất theo mẫu: API 165,24%, ML 189,67%, PostgreSQL 32,57%; 100% tương đương một core. Không thấy OOM/restart, cgroup CPU throttling hoặc pool timeout/deadlock trong log giữ lại của lượt đo.

Các bằng chứng trên ưu tiên lỗi limiter và lịch xử lý trước nâng máy. Chúng chưa loại trừ mọi giới hạn phần cứng vì không có đầy đủ chỉ số I/O/wait cho từng request lịch sử.

## 5. Phương hướng xử lý và những gì đã sửa

| Vấn đề | Thay đổi đã áp dụng | Tiêu chí kiểm chứng |
|---|---|---|
| Retry đến hạn bị bỏ qua | Dispatcher nhận retry có marker lịch hẹn ngay khi đến hạn, kể cả attempts = 0; vẫn giữ khoảng chờ cho bài mới chưa có marker. Tick cấu hình 0,25 giây, giữ lease/CAS chống xử lý trùng | Hồi phục trước mốc 30 giây, không tạo prediction/audit trùng |
| Thiếu slot và hết budget bị xử lý giống nhau | Tách `lease_busy` và `budget_exhausted`; thiếu slot retry sau 0,5 giây; hết budget chờ Redis TTL thực + 1 giây; guard lỗi tiếp tục trì hoãn an toàn | Không retry bận hoặc gọi ML vượt giới hạn |
| Tài khoản chung mạng bị quota IP chặn | Quota ghi IP thành 600/phút/đường dẫn; thêm quota account xác thực 40/phút/route template | Nhiều account chung IP ghi được; đổi session không reset quota account |
| Nguy cơ nới quá tay lớp bảo vệ | Giữ auth IP 15/phút/đường dẫn; giữ submit 10/phút/user, 20/10 phút/user, 300/phút/global cùng pending/spam/ban checks | Cookie giả/hết hạn không tạo identity hợp lệ; header IP giả không vượt limiter |
| Không biết thời gian mất ở đâu | Thêm request ID do server tạo và log JSON cho auth, DB, admission/commit, ML, retry, routing; SQL ≥100 ms hoặc lỗi được ghi thời gian | Nối được request client–server; không log token/cookie/password/nội dung/IP thô/SQL parameters |
| Budget 120 thấp hơn mục tiêu 200 nội dung/phút | Sau profile, đặt **riêng demo** `ML_CALLS_PER_MINUTE=240`, giữ concurrency 2 | Lượt thật không hết budget, không đẩy sang fallback |

Source/default, Compose và env example vẫn giữ budget ML **120** cho máy chưa được đo. Không áp dụng 240 như một giá trị phù hợp cho mọi môi trường.

Các file chính: [dispatcher](../../backend/dispatcher.py), [services](../../backend/services.py), [guardrails](../../backend/guardrails.py), [API](../../backend/api.py), [auth](../../backend/auth.py), [DB](../../backend/db.py), [telemetry mới](../../backend/telemetry.py), [config](../../backend/config.py). Cấu hình và cách đọc log được ghi tại [hướng dẫn deploy](../../deploy/README.md).

**Không thêm cache mới trong đợt sửa này.** Cache ML có sẵn nhưng cả hai lượt dùng nội dung mới nên không có cache hit. Kết quả cải thiện đến từ sửa lịch recovery, limiter và budget phù hợp sau đo. SQL/JIT mới được chẩn đoán, chưa thay đổi runtime.

## 6. Kiểm chứng bản sửa trước khi đo lại

- Nhóm regression recovery/ML resilience/spam: **45 passed**, trong đó có 8 test recovery/limiter/log mới.
- Suite backend theo bộ chọn đã chạy: **232 passed, 11 skipped, 281 deselected**, 2 warnings; không coi các test skip/deselected là đã pass.
- PostgreSQL privilege tests: **11 passed** trên môi trường dùng một lần.
- Hai integration test được chọn cho budget/lease và global pending admission nguyên tử: **2 passed**.
- Harness metrics/target guard: **7 passed**; Ruff, format, 8 cấu hình Compose, kiểm tra cú pháp Node và `git diff --check` đạt.
- Clone thử recovery thật: 4 nội dung thoát pending trong khoảng **2,56–2,69 giây**.
- Clone thử chung IP: 45 account cùng loopback, **45/45 POST 201**, sau đó **45/45 DELETE 200**.

Các nhóm test có thể chồng lấn; không cộng tất cả thành một tổng test độc lập. Chi tiết regression ở [test recovery](../../tests/test_load_recovery.py) và [test metrics](../../tests/test_load_metrics.py).

## 7. Lần hai: kết quả sau sửa trên Vercel thật

Request workload chạy **27/11/2026 23:51:06 đến 28/11/2026 00:01:10**. Phát tải 600 giây; tổng thời gian gồm chờ hoàn tất khoảng **627,40 giây**.

### Kết quả HTTP

| Thao tác | Request | Thành công | HTTP 429 | HTTP p95 | HTTP p99 |
|---|---:|---:|---:|---:|---:|
| Đọc | 12.000 | 12.000 | 0 | 750,65 ms | 1.025,35 ms |
| Đăng bài | 983 | 983 | 0 | 939,81 ms | 1.921,55 ms |
| Trả lời | 941 | 941 | 0 | 1.285,36 ms | 2.041,03 ms |
| Like | 959 | 959 | 0 | 657,50 ms | 904,29 ms |

Tổng workload **14.883 request**, thêm **194 probe**, tổng quan sát **15.077 request**. Không lỗi kết nối/5xx, tỷ lệ lỗi workload **0%**, không dừng sớm; scheduler lag p95 **17,90 ms**.

### So sánh trước và sau

| Chỉ số | Lần một | Lần hai |
|---|---:|---:|
| Số phiên / thời gian phát tải | 100 / 600 giây | 100 / 600 giây |
| Đăng + trả lời được nhận | 1.135/1.921 | **1.924/1.924** |
| Đăng + trả lời bị 429 | 786 — 40,92% | **0 — 0%** |
| Lỗi transport/5xx | 0 | 0 |
| Đọc HTTP p95 | 310,46 ms | 750,65 ms |
| Routing client p95, main workload | 33.860,70 ms | **2.338,04 ms** |
| Routing audit server p95, toàn cohort | 31.532,57 ms | **805,56 ms** |
| Primary / cache hit / fallback, toàn cohort | 1.155 / 0 / 0 | 1.936 / 0 / 0 |
| Main workload còn unresolved cuối lượt | 0 | 0 |

Toàn cohort lần hai có **1.936 nội dung = 10 warmup + 2 browser preflight + 1.924 main**. Routing server p95 của riêng main cũng là 805,56 ms; p99 **1.647,78 ms**, lớn nhất **3.786,10 ms**. Có **6/1.924 nội dung vượt 3 giây**, nên đạt SLO p95 không đồng nghĩa mọi nội dung đều dưới 3 giây.

Pending lớn nhất trong các mẫu quan sát là 10, tuổi lớn nhất 3,28 giây; cuối lượt bằng 0. Do chỉ lấy 20 mẫu, khoảng 30 giây/mẫu, đây không phải đỉnh liên tục được bảo đảm. Không dùng fallback hoặc LLM brief jobs.

### Log cho biết thời gian đang ở đâu?

Đối chiếu được **15.077/15.077 request ID** giữa client và server.

| Stage sau sửa | p95 | Giới hạn diễn giải |
|---|---:|---|
| `db_connect` | 26,61 ms | Gồm checkout, pre-ping và bắt đầu transaction; không phải pool wait thuần |
| `auth` | 31,92 ms | Các lần dependency auth bắt buộc được đo |
| `submission_admission` | 221,23 ms | Gồm kiểm tra DB/quota/spam |
| `submission_commit` | 20,19 ms | Commit nội dung |
| `ml_http` | 80,80 ms | 1.771 lần gọi inline, gồm tạo HTTP client và mạng |
| ML inference | 52,11 ms | 1.936 quan sát runtime, gồm background/warmup/preflight |
| SQL chậm | 573,57 ms | p95 của **3.999 query ≥100 ms**, không phải p95 toàn bộ SQL |

Không cộng các p95 này thành p95 tổng vì mẫu và thời điểm khác nhau. Có 153 nội dung main được nhận rồi trì hoãn do thiếu lease; đây là chờ nội bộ được recovery xử lý, không phải HTTP lỗi. Không có từ chối HTTP do limiter hoặc hết budget ML trong lượt hai.

CPU đỉnh theo mẫu: API **222,52%**, ML **143,48%**, PostgreSQL **562,63%**. RAM đỉnh theo mẫu tương ứng khoảng **362,7 / 747,3 / 462,6 MiB**. Không OOM/restart hoặc CPU throttling được ghi nhận. Các đỉnh lấy ở thời điểm khác nhau, không cộng thành tổng CPU đồng thời.

### Những khác biệt phải giữ khi đọc so sánh

- **Đọc chậm hơn:** p95 tăng từ 310,46 lên 750,65 ms, vẫn dưới mục tiêu 1.500 ms. Lần hai nhận nhiều lượt ghi hơn và database chứa thêm lịch sử soft-delete; chưa tách riêng mức đóng góp của từng yếu tố.
- HTTP p95 đăng/trả lời lần một chứa nhiều 429 trả về nhanh, vì vậy không thể dùng nó để kết luận tốc độ xử lý bài thành công giảm sau sửa.
- Browser lần một gửi thêm 16 yêu cầu ghi, dùng chung account với generator. Lần hai chỉ tạo 1 bài + 1 reply preflight trước tải, chờ hơn 60 giây rồi chạy browser **chỉ đọc** trong main để tránh thêm thao tác vào quota account. Main browser có 9 lượt feed và 9 kiểm tra mobile thành công, không lỗi JavaScript.
- Database không reset giữa hai lượt: trước baseline có 34 comment; trước lượt hai có 1.189 comment, gồm lịch sử baseline đã soft-delete. Hai lượt cùng workload chính dự kiến nhưng không phải thí nghiệm A/B chỉ đổi một biến.

**Đánh giá lần hai: đạt các SLO đã nêu cho workload 100 phiên/10 phút.**

## 8. Cleanup và trạng thái sau đo

Sau lượt hai:

- **1.936/1.936 nội dung synthetic được DELETE qua HTTPS thành công**; visible/pending của cohort bằng 0.
- Thu hồi **100 session test**; kiểm tra token cũ nhận 401.
- Dấu dữ liệu có trước lượt hai không đổi: 115 user và 1.189 comment nằm ngoài cohort mới; nhóm này có cả tài khoản/lịch sử test cũ. Người dùng và nội dung thật không bị sửa bởi cleanup.
- Synthetic account, comment soft-delete và audit vẫn được giữ theo cơ chế ứng dụng; không tuyên bố đã xóa vật lý toàn bộ bản ghi test.
- Frontend/API health trả 200; dừng generator/monitor, dừng clone và dọn môi trường integration dùng một lần.

Backup trước lượt hai đã restore kiểm chứng schema/counts/roles, không chỉ kiểm tra file dump tồn tại. Backup, fixture chứa session và log riêng không được đưa vào tài liệu hoặc Git.

## 9. Việc còn lại và hướng tối ưu tiếp

### P1: truy vấn feed/visibility và PostgreSQL JIT

Log lần hai chỉ ra SQL là phần cần điều tra tiếp. Sau khi dừng tải, chạy EXPLAIN chỉ đọc với cùng query/parameters, buffer đã warm, luân phiên JIT on/off **trong transaction chẩn đoán riêng**:

| Chế độ chẩn đoán | Execution time hai lượt | JIT time |
|---|---|---|
| JIT on | 445,24 / 436,96 ms | 242,45 / 217,69 ms |
| JIT off | 194,94 / 208,90 ms | Không biên dịch JIT |

Cả hai trả 50 dòng. Điều này gợi ý chi phí biên dịch JIT đáng kể với query đang đo; [tài liệu PostgreSQL 16](https://www.postgresql.org/docs/16/jit-decision.html) giải thích quyết định JIT dựa trên estimated cost và overhead biên dịch. **Chưa tắt JIT cho production và chưa sửa SQL** từ thử nghiệm này.

Kế hoạch tiếp theo:

1. Đo cùng snapshot DB và tập query feed/conversation/saved/repost đại diện, giữ nguyên workload để so A/B.
2. Xem `public_comments()` và visibility CTE/`NOT IN`; thử giảm tính lặp hoặc anti-join, chỉ thêm index khi execution plan chứng minh có lợi.
3. Regression quyền xem nội dung và ancestor bị ẩn trên feed, conversation, saved/repost, like và số reply.
4. So sánh query mới và lựa chọn JIT theo session/transaction bằng số đo; chỉ triển khai cấu hình thắng và không làm sai quyền.
5. Chạy lại 100 phiên và soak dài hơn; theo dõi p99, sáu nội dung routing >3 giây, queue, RAM và tăng trưởng DB.

### Cache và những phạm vi chưa đo

Chưa cần thêm cache để giải quyết hai lỗi gốc đã xác định. Nếu tối ưu tiếp, đo trước các dữ liệu dùng chung như cấu hình/policy; cache phải có TTL/invalidation khi mod đổi trạng thái. Feed phụ thuộc người xem và quyền kiểm duyệt cần cache key phù hợp và xóa cache đúng lúc, tránh trả nội dung đã bị ẩn.

Chưa kiểm chứng: trần người dùng tối đa, 100 IP độc lập/100 trình duyệt đầy đủ, burst login/register, upload lớn, workload chủ yếu nội dung dài hoặc vi phạm, năng lực LLM/Gemini, soak nhiều giờ và database lớn. Kết quả hiện tại đủ làm bằng chứng cho workload demo đã thống nhất, không bao phủ các trường hợp này.

## 10. Cách chạy lại và nơi lưu bằng chứng

Harness chính: [load_live.py](../../scripts/load_live.py). Mỗi lượt phải dùng **thư mục artifact mới** dưới `logs/evaluation/`, backup mới đã restore kiểm chứng, và kiểm tra frontend/API/model health trước khi tạo tải.

Harness yêu cầu `backup-verification.json` có `status=PASS` và đúng `source_container=safespace-demo-postgres-1`. File này phải đến từ kết quả kiểm chứng backup thật; không tự tạo PASS để vượt điều kiện. Các lệnh dưới đây chạy từ repo root trong PowerShell, sau khi đã hoàn tất prerequisite đó:

```powershell
# Thay ten-luot-moi bằng tên duy nhất; không dùng lại fixture cũ.
$loadReportDir = 'logs/evaluation/ten-luot-moi'
.\.venv\Scripts\python.exe scripts/load_live.py prepare --directory $loadReportDir --live
.\.venv\Scripts\python.exe scripts/load_live.py warmup --directory $loadReportDir --live

# Chờ hơn 60 giây sau warmup/preflight trước khi chạy main.
.\.venv\Scripts\python.exe -u scripts/load_live.py run --directory $loadReportDir --seconds 600 --live

# Luôn cleanup, kể cả khi run lỗi hoặc bị dừng.
.\.venv\Scripts\python.exe -u scripts/load_live.py cleanup --directory $loadReportDir --live
```

Nếu kiểm tra UI cùng tải, dùng [live_load_browser.mjs](../../scripts/live_load_browser.mjs) với chế độ chỉ đọc để giữ browser ngoài tải ghi của account:

```powershell
$env:DEMO_LIVE_LOAD = '1'
$env:DEMO_LIVE_READ_ONLY = '1'
node scripts/live_load_browser.mjs $loadReportDir 540
```

Browser cần Edge và dependencies Playwright của dự án; khởi chạy trong terminal riêng khi main đang chạy. Lệnh `cleanup` thu hồi token, vì vậy không tái sử dụng session của lượt đã kết thúc.

| Bằng chứng trên workspace | Nội dung |
|---|---|
| `logs/evaluation/live-load-20261127/result.json` | Tổng hợp baseline |
| `logs/evaluation/live-load-fix-20261127/result.json` | Tổng hợp lượt hai |
| `requests.jsonl` trong từng thư mục lượt đo | Request/status/latency để tính lại chỉ số |
| `logs/evaluation/live-load-fix-20261127/server-routing.json` | Routing main/cohort, model/cache và tail latency |
| `logs/evaluation/live-load-fix-20261127/timing-summary.json` và `performance.jsonl` | Tổng hợp stage và log hiệu năng có request ID |
| `logs/evaluation/live-load-fix-20261127/feed-query-diagnostic.json` | Thử nghiệm chỉ đọc SQL/JIT |
| `cleanup.json` trong từng thư mục lượt đo | Kết quả xóa nội dung, thu hồi session và kiểm tra dữ liệu cũ |
| `logs/evaluation/load-fix-20261127/ml-profile.json` | Profile model trên clone |
| `logs/evaluation/load-fix-20261127/pytest.txt` và `pytest.xml` | Kết quả suite backend |

Các artifact là bằng chứng local và có thể bị Git ignore. Tài liệu này chỉ tổng hợp số liệu; không sao chép credential/session hoặc nội dung riêng của log vào `docs`.
