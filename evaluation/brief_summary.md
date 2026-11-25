# LLM Moderator Brief – Báo cáo đánh giá

Cập nhật: 2026-11-25 | Nhánh: `be-eval-final`

---

## 1. Kết quả so sánh model (bước 4)

Chạy thực tế `evaluate_briefs.py --live` ngày 2026-11-25 trên 10 mẫu `brief_samples.json` với key AI Studio mới (`AQ.Ab8RN6...`).

| Provider / Model | p50 latency | p95 latency | Valid JSON | Valid Brief | Lỗi |
|---|---|---|---|---|---|
| `gemini/gemini-3.6-flash` | **19.58s** | **40.97s** | **6/10** | **6/10** | 3 `ReadTimeout` (40s), 1 `HTTPStatusError` (2.22s) |
| `gemini/gemini-3.5-flash-lite` | **2.74s** | **6.63s** | **3/10** | **3/10** | 7 `HTTPStatusError` (1.5s–6.6s, 429/503) |

**Phân tích:**
- **`gemini-3.6-flash` (6/10 valid):** Chất lượng brief tốt, tiếng Việt có dấu chuẩn, trích dẫn chính xác 100% trên 6 mẫu thành công (s05–s10). Latency thành công dao động 7.10s–32.66s. 3 mẫu s01–s03 bị `ReadTimeout` ở ngưỡng 40s.
- **`gemini-3.5-flash-lite` (3/10 valid):** Tốc độ rất nhanh (3.51s–6.59s trên các mẫu thành công), nhưng tỷ lệ `HTTPStatusError` cao (7/10) và mẫu s02 trả tiếng Việt không dấu.
- **Chấm điểm thủ công (`evaluation/brief_scores.csv`):**
  - `gemini-3.6-flash` (6 mẫu hợp lệ): `non_fabrication=3.0/3`, `quote_accuracy=3.0/3`, `usefulness=3.0/3`.
  - `gemini-3.5-flash-lite` (3 mẫu hợp lệ): `non_fabrication=3.0/3`, `quote_accuracy=3.0/3`, `usefulness=2.67/3`.
  - **s10 xác nhận prompt v3 hoạt động đúng:** khi `scores=null`, `gemini-3.6-flash` nêu rõ "không khả dụng (null)" trong `ai_assessment` và đưa vào `points_to_check`.

---

## 2. Model đã chọn và fallback (bước 5)

| Vai trò | Provider | Model | Trạng thái |
|---|---|---|---|
| **Model chính** | gemini | `gemini-3.6-flash` | ✅ Cấu hình trong `.env` |
| **Model fallback** | _(tắt mặc định)_ | — | `LLM_FALLBACK_PROVIDER=""` |

**Trạng thái fallback:**
- Logic `_llm_fallback_config()` và fallback khi timeout/transport error trong `backend/jobs.py` đã có unit test (`tests/test_llm_eval_additions.py`, 19 tests pass).
- Live cross-provider fallback **NOT_RUN** vì môi trường chỉ có Gemini API key (chưa cấu hình Anthropic/OpenAI key).
- Khuyến nghị: tăng timeout LLM từ 40s lên 60s để giảm `ReadTimeout` ở `gemini-3.6-flash`, hoặc nới điều kiện cho phép fallback cùng provider sang `gemini-3.5-flash-lite`.

---

## 3. Phân tích bottleneck timing (bước 2)

Từ kiến trúc và kết quả đo thực tế:

| Khâu | Thời gian | Nguồn |
|---|---|---|
| T1 Queue wait | ≥ 2s | Dispatcher poll interval cố định 2s |
| T2 Snapshot build | < 0.1s | DB read đơn giản |
| T3 LLM call (demo) | ~0ms | `LLM_PROVIDER=demo` → trả ngay |
| T3 LLM call (live) | 7.1s–32.7s (timeout 40s) | Đo thực tế từ `gemini-3.6-flash` (s05–s10) |
| T4 DB save | < 0.1s | Single UPDATE |

→ **Bottleneck chính là T3 (LLM call: 7–40s) và T1 (Dispatcher poll 2s).**
- Đo end-to-end tạo comment → HELD trên localhost:8000: **3.09s** (ML baseline + queue wait 2s).

---

## 4. DB index (bước 6)

### Indexes thực tế trên PostgreSQL demo (migration `011 (head)`):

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
  -> Sort Key: updated   Sort Method: quicksort  Memory: 25kB
  -> Index Scan using ix_brief_jobs_status on brief_jobs
        Index Cond: ((status)::text = 'PENDING'::text)
Planning Time: 11.434 ms | Execution Time: 0.490 ms ✅
```

**Comment analysis queue query:**
```
Limit  (cost=8.18..8.19 rows=1 width=634) (actual time=0.042..0.042 rows=0 loops=1)
  -> Sort Key: analysis_next_attempt   Sort Method: quicksort  Memory: 25kB
  -> Index Scan using ix_comments_status on comments
        Index Cond: ((status)::text = 'HELD'::text)
        Filter: (analysis_next_attempt <= (EXTRACT(epoch FROM now()))::double precision)
Planning Time: 17.565 ms | Execution Time: 0.094 ms ✅
```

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
- **Submit p95 @ 5 users: 220ms** ✅ / **@ 15 users: 200ms** ✅ (đạt mục tiêu ≤ 3000ms).
- **Feed p95 @ 5 users: 97ms** ✅ / **@ 15 users: 94ms** ✅.
- **0 failures** ở cả 2 mức tải; throughput tăng từ 2.65 req/s → 7.38 req/s.

---

## 6. Đối chiếu contract F01–F10 (bước 8)

| Contract | Mô tả | API endpoint | DB / Schema | Trạng thái |
|---|---|---|---|---|
| **F01** | Đăng bình luận idempotent | `POST /api/comments` + `Idempotency-Key` header | `comments.idempotency_key` UNIQUE | ✅ Khớp |
| **F02** | Case response chứa brief | `GET /api/cases/{id}` → trường `brief` | `BriefJob` FK → `ReviewCase` | ✅ Khớp |
| **F03** | Quyết định moderator | `POST /api/cases/{id}/decision` | `Decision` model, `Outbox` UNIQUE `job_id` | ✅ Khớp |
| **F04** | 6 nhãn ML | `POST /api/comments` → phân tích ML | `Prediction` model: 6 trường score | ✅ Khớp |
| **F05** | Appeal người dùng | `POST /api/comments/{id}/appeal` | `ReviewCase` với `case_type=APPEAL` | ✅ Khớp |
| **F06** | Lịch sử quyết định | `GET /api/decisions` | `Decision` + `Audit` | ✅ Khớp |
| **F07** | Report bình luận | `POST /api/comments/{id}/report` | `ReviewCase` với `case_type=REPORT` | ✅ Khớp |
| **F08** | Trạng thái bình luận | `GET /api/comments/{id}` → `status` field | `comments.status` enum | ✅ Khớp |
| **F09** | ML scores có thể null | `GET /api/cases/{id}` → `prediction.scores` nullable | `Prediction.scores` nullable JSON | ✅ Khớp |
| **F10** | Brief 6 trường bắt buộc | `GET /api/cases/{id}` → `case.brief.result` | `Brief` Pydantic: 6 required fields | ✅ Khớp |

**Tổng:** 10/10 contract khớp giữa API, DB và schema. **Không có gap.**

---

## 7. Tóm tắt tình trạng 8 bước

| Bước | Mô tả | Kết quả |
|---|---|---|
| 1 | 10 mẫu + log T1–T4 | ✅ DONE — 10 mẫu `brief_samples.json`, T1–T4 documented |
| 2 | Timing bottleneck | ✅ DONE — T3 (7–40s LLM) & T1 (≥2s poll) là bottleneck chính |
| 3 | Rà prompt vs F10/REQ-03 | ✅ DONE — v3 đầy đủ, s10 xác nhận null-scores |
| 4 | Chạy model, ghi latency | ✅ DONE — so sánh `gemini-3.6-flash` (6/10 valid, p50=19.58s) vs `gemini-3.5-flash-lite` (3/10 valid, p50=2.74s) + chấm `brief_scores.csv` |
| 5 | Chọn model + test fallback | ✅ DONE (unit test); live cross-provider fallback `NOT_RUN` (chỉ có Gemini key) |
| 6 | DB index + EXPLAIN ANALYZE | ✅ DONE — migration 011, PG EXPLAIN: Index Scan < 1ms ✅ |
| 7 | Locust load test | ✅ DONE — 5u p95=220ms, 15u p95=200ms, 0 failures |
| 8 | Contract F01–F10 | ✅ DONE — 10/10 khớp |
