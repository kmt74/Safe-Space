# Kiểm tra triển khai local ngày 30 tháng 10 năm 2026

- Backend: 15 kiểm thử pytest đã qua. DB kiểm thử tạm riêng; không dùng dữ liệu người dùng.
- Baseline: train/export/load được pipeline TF-IDF + Logistic Regression OvR trên dữ liệu tổng hợp kiểm thử; sáu đầu ra và manifest hợp lệ. Đây không phải đánh giá Jigsaw.
- Frontend: TypeScript typecheck và Vite production build thành công.
- Trình duyệt: Playwright trên Microsoft Edge chạy qua đăng nhập, tạo comment HELD, moderator mở case, nhận brief nền, HIDE và author appeal. Đã chạy với cả native mode và Docker mode.
- Đã xem ảnh desktop dashboard, review và màn hình mobile; mobile không tràn ngang ở chiều rộng 390px.
- Docker: PostgreSQL, Redis, ML, API báo healthy; Nginx, dispatcher và Celery worker hoạt động. Log worker xác nhận nhận và hoàn thành task tạo brief qua Redis.
- Quyền DB worker: `current_user = safespace_worker`; không có UPDATE trên comments, decisions, review_cases; có UPDATE trên brief_jobs.
- Đã chuẩn bị `.env.example`, launcher native, Alembic, Docker Compose, model mount và hướng dẫn domain/cloud.

Chưa xác minh: fine-tune/evaluate DistilBERT trên bộ Jigsaw thật, recall/review rate/F1 theo protocol BTL, chất lượng brief của Claude và chi phí/độ trễ API thật. Cần dataset/checkpoint và API key/model ID để kiểm tra các phần này. Điểm demo và template brief không dùng để kết luận đạt chỉ tiêu.

Các URL đang chạy local không phải triển khai public. Không có cloud resource nào được tạo, không dùng API trả phí trong lần triển khai này.
