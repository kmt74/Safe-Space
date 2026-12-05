# Điều kiện nghiệm thu và phát hành

Tài liệu này giữ các tiêu chí hiện hành, không suy ra PASS từ việc đã có code hoặc từ báo cáo cũ. [Kế hoạch phân công trước đây](reports/release-plan-2026-11-16.md) và [rà soát 27/11](reports/requirements-review-2026-11-27.md) là hồ sơ lịch sử.

## Chức năng và tính nhất quán

| Gate | Bằng chứng cần có trên release đích |
| --- | --- |
| Tài khoản/quyền | Register/login/logout; ownership và author/moderator/admin; session/cookie trên đúng origin |
| Nội dung | Submit idempotent, publish/hold/pending, tương tác, hội thoại, xóa và visibility đúng |
| Kiểm duyệt | Case, policy/version, brief, quyết định thủ công khi AI lỗi, audit/notification/appeal |
| Tài khoản bị xử lý | Spam evidence, cảnh cáo/cấm/gỡ cấm, thời hạn và khiếu nại không gỡ nhầm lệnh mới |
| Đồng thời/phục hồi | CAS, outbox, worker lease/retry, race tests và DB role boundaries |
| Tài liệu/cấu hình | README, mẫu env, source, migration, Compose và hướng dẫn khởi chạy khớp nhau |

Đăng ký hiện không yêu cầu xác minh email. SMTP/reset password tự phục vụ không phải chức năng đang được quảng bá hoặc bật trong source hiện hành. Nếu bổ sung sau này phải có yêu cầu, migration, UI và test riêng.

## Chất lượng ML và LLM

ML-02 / REQ-01/02 giữ mục tiêu any-toxic recall ≥85% và human-review rate ≤30% trên protocol đã chốt. **Thresholds must be frozen on validation; no tuning on test; FAIL must remain in the report.** Không so sánh thứ hạng giữa các split khác nhau hoặc dùng validation làm kết quả test cuối. Phải có provenance/bundle/checksum, nhãn/split và kiểm tra leakage.

REQ-03: mục tiêu brief phù hợp ≥90% cần người chấm độc lập, rubric đã chốt, case set, phiên bản prompt/policy/provider/model và phân xử. JSON hợp lệ/quote khớp không chứng minh nhận định đúng. Ghi cả lỗi delivery/schema/safety và các trường hợp thiếu dữ liệu; không đổi mẫu để che FAIL.

REQ-07: mục tiêu routing p95 ≤3 giây phải đo trên host, input mix và tải đã công bố. Tách routing khỏi LLM wait/review time; không suy capacity tối đa từ một lượt 100 session. User study cần đo thời gian và chất lượng quyết định manual/assisted bằng protocol riêng.

Biểu mẫu và protocol bổ sung nằm ở [nguồn báo cáo](report/README.txt), [evaluation](../evaluation/) và [ma trận nghiệm thu](../evaluation/acceptance.csv). Các trạng thái trong ma trận là bằng chứng theo lần ghi, phải cập nhật với run/revision mới khi nghiệm thu.

## Vận hành public

- HTTPS/domain và origin/cookie/RBAC được kiểm từ môi trường người dùng; PostgreSQL, Redis và ML không mở public.
- Secrets riêng, không demo accounts; quota và ngân sách provider được cấu hình. Giới hạn lượt/token của ứng dụng không thay ngân sách USD tại provider.
- [DB release checklist](DB_RELEASE_CHECKLIST.md) đạt: fresh backup, remote độc lập, restore/roles/workflow và rollback đã diễn tập. Mục tiêu RPO ≤24 giờ, RTO ≤60 phút cần số đo trên dữ liệu/topology đại diện.
- Theo dõi backlog, lease, health, backup-age và lỗi provider; alert có người nhận, có người vận hành và cửa sổ bảo trì.
- Source, image, bundle model, migration, prompt/policy, cấu hình và URL đích được ghi trong release manifest. Giữ phiên bản có thể rollback.

## Cách ghi kết quả

Dùng PASS/FAIL/SKIPPED/NOT_RUN kèm ngày, command, revision/dirty state, môi trường, tải/input và đường dẫn raw evidence. [Kiểm thử tự động](TESTING.md) không thay thế live-provider quality, capacity, HTTPS production hoặc restore off-site. Báo cáo chỉ đánh dấu hoàn tất khi gate tương ứng có bằng chứng; thiếu kết quả phải để rõ là thiếu.
