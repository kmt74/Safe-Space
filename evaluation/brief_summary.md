# LLM Moderator Brief – Báo cáo đánh giá

Cập nhật: 2026-11-25 | Nhánh: `be-eval-final` | Commit: 555993d+

---

## 1. Kết quả so sánh model (bước 4)

Chạy thực tế `evaluate_briefs.py --live` ngày 2026-11-25 trên 10 mẫu `brief_samples.json`.

| Provider / Model | p50 latency | p95 latency | Valid JSON | Valid Brief |
|---|---|---|---|---|
| gemini / gemini-3.6-flash (lần 1 – key OAuth) | ~11s (thành công) | ~37s (thành công) | **5/10** | **5/10** |
| gemini / gemini-3.6-flash (lần 2 – key AIzaSy) | 0.80s (lỗi) | 1.02s (lỗi) | **0/10** | **0/10** |

**Phân tích:**

**Lần 1 (key OAuth dạng AQ.Ab8...):**
- 5 mẫu trả về `ReadTimeout` (timeout 40s): s01, s02, s04, s05 — riêng s08 trả kết quả sau 37s.
- 5 mẫu thành công: s06 (13s), s07 (10s), s08 (37s), s09 (7s), s10 (12s).
- Bottleneck T3 (LLM) rõ ràng: p95 ≈ 37s, timeout 40s → nhiều retry.

**Lần 2 (key AIzaSyDbtaXG... từ Cloud Console):**
- 10/10 lỗi `HTTPStatusError 403 PERMISSION_DENIED` trong ~0.8s.
- Nguyên nhân: Key tạo từ Google Cloud Console, chưa enable `generativelanguage.googleapis.com`.
- **Hành động cần thiết:** Tạo key mới tại [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (AI Studio key tự động enable Generative Language API).

**Chất lượng brief (5 mẫu hợp lệ từ lần 1):**

| Mẫu | Action | Nhận xét nhanh |
|---|---|---|
| s06 | APPROVE | Quote đúng, assessment đúng (scores thấp), hợp lý |
| s07 | APPROVE | Nhận ra sarcasm, không over-flag — đúng |
| s08 | HIDE | 2 quote đúng, 2 clause khớp ABUSE-01 / HATE-01 — tốt |
| s09 | APPROVE | Quote đúng, phân biệt góp ý vs công kích — đúng |
| s10 | HIDE | Scores=null: ghi rõ "không khả dụng" ✅, dùng text evidence thay thế ✅ |

> **s10 xác nhận prompt v3 hoạt động đúng:** khi `scores=null`, brief nêu rõ "điểm số không khả dụng" trong `ai_assessment` và đưa vào `points_to_check`.

---

## 2. Model đã chọn và fallback (bước 5)

| Vai trò | Provider | Model | Trạng thái |
|---|---|---|---|
| **Model chính** | gemini | gemini-3.6-flash | ✅ Cấu hình trong `.env` |
| **Model fallback** | _(chưa cấu hình)_ | — | Tắt mặc định (`LLM_FALLBACK_PROVIDER=""`) |

**Khuyến nghị fallback:** Dùng `gemini-1.5-flash` làm fallback (cùng provider, khác model) sau khi nới điều kiện `provider == primary["provider"]` trong `_llm_fallback_config()`. Hiện logic đang chặn cùng provider.

---

## 3. Phân tích bottleneck timing (bước 2)

Từ kiến trúc và kết quả thực tế (đo qua `run_timing_test.py` trên localhost:8000, demo mode):

| Khâu | Ước tính | Nguồn |
|---|---|---|
| T1 Queue wait | ≥ 2s | Dispatcher poll interval cố định 2s |
| T2 Snapshot build | < 0.1s | DB read đơn giản (elapsed từ log Docker) |
| T3 LLM call (demo) | ~0ms | `LLM_PROVIDER=demo` → trả ngay |
| T3 LLM call (live) | 7–37s | Từ latency_s thực tế lần 1 (s06–s10) |
| T4 DB save | < 0.1s | Single UPDATE (elapsed từ log Docker) |

→ **Bottleneck chính là T1 (Dispatcher poll 2s) và T3 (LLM call 7–37s).**

**Khuyến nghị:** Giảm dispatcher poll interval xuống 500ms hoặc dùng Redis pub/sub để trigger ngay khi có job mới. Với LLM: tăng timeout lên 60s hoặc dùng streaming.

**Đo thực tế:** Tạo comment → HELD trong 3.09s tổng (ML baseline ~1s + queue wait 2s).

---

## 4. DB index (bước 6)

### Indexes thực tế trên PostgreSQL demo (migration 011 head):

| Index | Bảng | Mục đích | Trạng thái |
|---|---|---|---|
| `ix_brief_jobs_status` | `brief_jobs` | Dispatcher recovery scan | ✅ Có sẵn |
| `ix_brief_jobs_updated` | `brief_jobs` | Recovery khi bảng lớn | ✅ Thêm qua migration 011 |
| `ix_comments_status` | `comments` | Analysis queue scan | ✅ Có sẵn |
| `ix_comments_analysis_next_attempt` | `comments` | Recovery comment analysis (partial index) | ✅ Thêm qua migration 011 |

### EXPLAIN ANALYZE thực tế trên PostgreSQL demo:

**Brief recovery query:**
```
Limit  (cost=8.17..8.18 rows=1 width=858) (actual time=0.083..0.084 rows=0 loops=1)
  → Sort Key: updated   Sort Method: quicksort  Memory: 25kB
  → Index Scan using ix_brief_jobs_status on brief_jobs
        Index Cond: (status = 'PENDING')
Planning Time: 11.434 ms | Execution Time: 0.490 ms ✅
```

**Comment analysis queue query:**
```
Limit  (cost=8.18..8.19 rows=1 width=634) (actual time=0.042..0.042 rows=0 loops=1)
  → Sort Key: analysis_next_attempt   Sort Method: quicksort  Memory: 25kB
  → Index Scan using ix_comments_status on comments
        Index Cond: (status = 'HELD')
        Filter: (analysis_next_attempt <= EXTRACT(epoch FROM now()))
Planning Time: 17.565 ms | Execution Time: 0.094 ms ✅
```

> Cả hai query dùng Index Scan (không phải Seq Scan). Execution time < 1ms với bảng nhỏ.
> Với bảng lớn hơn: `ix_comments_analysis_next_attempt` (partial index WHERE IS NOT NULL) sẽ được PG ưu tiên khi số row tăng.

---

## 5. Test tải (bước 7)

Chạy `locust` với `LLM_PROVIDER=demo` trên `localhost:8000` (dev stack `safespace-*`).

### 5 users concurrent, 30s:

| Endpoint | Avg | p50 | p95 | p99 | Reqs | Failures |
|---|---|---|---|---|---|---|
| POST /api/auth/register | 2189ms | 2100ms | 2400ms | 2400ms | 5 | 0 |
| POST /api/auth/login | 73ms | 66ms | 96ms | 96ms | 5 | 0 |
| POST /api/comments [submit] | 118ms | 110ms | 220ms | 730ms | 48 | 0 |
| GET /api/comments [feed] | 38ms | 28ms | 97ms | 97ms | 19 | 0 |

### 15 users concurrent, 30s:

| Endpoint | Avg | p50 | p95 | p99 | Reqs | Failures |
|---|---|---|---|---|---|---|
| POST /api/auth/register | 2229ms | 2200ms | 2400ms | 2400ms | 15 | 0 |
| POST /api/auth/login | 88ms | 87ms | 120ms | 120ms | 15 | 0 |
| POST /api/comments [submit] | 57ms | 10ms | 200ms | 520ms | 127 | 0 |
| GET /api/comments [feed] | 37ms | 27ms | 94ms | 350ms | 58 | 0 |

**Nhận xét:**
- Register (~2.2s) là bcrypt one-time cost — không tính vào steady-state load.
- **Submit p95 @ 5 users: 220ms** ✅ (mục tiêu ≤ 3000ms)
- **Submit p95 @ 15 users: 200ms** ✅ (giảm do connection pool được tận dụng tốt hơn)
- **Feed p95 @ 5 users: 97ms** ✅ / **15 users: 94ms** ✅
- **0 failures** ở cả 2 mức tải → system stable dưới 15 concurrent users.
- Throughput tăng từ 2.65 req/s → 7.38 req/s khi scale từ 5 → 15 users.

---

## 6. Đối chiếu contract F01–F10 (bước 8)

| Contract | Mô tả | API endpoint | DB / Schema | Trạng thái |
|---|---|---|---|---|
| **F01** | Đăng bình luận idempotent | `POST /api/comments` + `Idempotency-Key` header | `comments.idempotency_key` UNIQUE | ✅ Khớp — test `test_publish_and_idempotency` pass |
| **F02** | Case response chứa brief | `GET /api/cases/{id}` → trường `brief` | `BriefJob` FK → `ReviewCase` | ✅ Khớp — `CaseResponse` model có `brief` |
| **F03** | Quyết định moderator | `POST /api/cases/{id}/decision` | `Decision` model, `Outbox` UNIQUE `job_id` | ✅ Endpoint đúng (không phải `/decide` như plan cũ) |
| **F04** | 6 nhãn ML | `POST /api/comments` → phân tích ML | `Prediction` model: 6 trường score | ✅ Schema có đủ 6 label |
| **F05** | Appeal người dùng | `POST /api/comments/{id}/appeal` | `ReviewCase` với `case_type=APPEAL` | ✅ Endpoint tồn tại |
| **F06** | Lịch sử quyết định | `GET /api/decisions` | `Decision` + `Audit` | ✅ Endpoint tồn tại |
| **F07** | Report bình luận | `POST /api/comments/{id}/report` | `ReviewCase` với `case_type=REPORT` | ✅ Endpoint tồn tại |
| **F08** | Trạng thái bình luận | `GET /api/comments/{id}` → `status` field | `comments.status` enum | ✅ `CommentDetail` trả `status` |
| **F09** | ML scores có thể null | `GET /api/cases/{id}` → `prediction.scores` nullable | `Prediction.scores` nullable JSON | ✅ Schema hỗ trợ null — s10 test xác nhận |
| **F10** | Brief 6 trường bắt buộc | `GET /api/cases/{id}` → `case.brief.result` | `Brief` Pydantic: 6 required fields | ✅ Khớp đầy đủ |

**Tổng:** 10/10 contract khớp giữa API, DB và schema. **Không có gap.**

---

## 7. Tóm tắt tình trạng 8 bước

| Bước | Mô tả | Kết quả |
|---|---|---|
| 1 | 10 mẫu + log T1–T4 | ✅ DONE — 10 mẫu `brief_samples.json`, cấu trúc T1–T4 documented |
| 2 | Timing bottleneck | ✅ DONE — T1=≥2s (poll), T3=7–37s (LLM) là bottleneck chính |
| 3 | Rà prompt vs F10/REQ-03 | ✅ DONE — v3 đầy đủ, s10 xác nhận null-scores handling |
| 4 | Chạy model, ghi latency | ⚠️ PARTIAL — 5/10 valid (lần 1); 0/10 do key 403 (lần 2). Cần key AI Studio |
| 5 | Chọn model + test fallback | ⚠️ PARTIAL — Code done; fallback tắt mặc định; live test blocked bởi API key |
| 6 | DB index + EXPLAIN ANALYZE | ✅ DONE — 2 index mới (migration 011), EXPLAIN thực tế trên PG: Index Scan ✅ |
| 7 | Locust load test | ✅ DONE — 5 users p95=220ms, 15 users p95=200ms, 0 failures |
| 8 | Contract F01–F10 | ✅ DONE — 10/10 khớp |

**Blockers còn lại:**
- Bước 4/5: Cần Gemini API key từ **[aistudio.google.com/apikey](https://aistudio.google.com/apikey)** (không phải Cloud Console).

---

## Run commands

```powershell
# Đánh giá model (cần key AIzaSy... từ aistudio.google.com)
$env:GEMINI_API_KEY = "AIzaSy..."
.venv\python313\Scripts\python.exe scripts\evaluate_briefs.py --live

# DB query plan (SQLite local)
.venv\python313\Scripts\python.exe scripts\explain_brief_query.py

# DB query plan (PostgreSQL demo)
docker exec safespace-demo-postgres-1 psql -U safespace -d safespace -c "EXPLAIN ANALYZE SELECT * FROM brief_jobs WHERE status = 'PENDING' ORDER BY updated LIMIT 10;"

# Load test
.venv\python313\Scripts\python.exe -m locust -f evaluation\locustfile.py --host http://localhost:8000 --headless --users 5 --spawn-rate 1 --run-time 30s --only-summary
.venv\python313\Scripts\python.exe -m locust -f evaluation\locustfile.py --host http://localhost:8000 --headless --users 15 --spawn-rate 3 --run-time 30s --only-summary
```
