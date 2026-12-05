# Báo cáo lịch sử

Các bản trong thư mục này là snapshot theo ngày/revision/môi trường, gồm cả giới hạn và phép thử chưa chạy. Không dùng cấu hình host, số lượng test hoặc migration trong báo cáo cũ làm hướng dẫn vận hành hiện hành.

| Hồ sơ | Phạm vi |
| --- | --- |
| [Dọn source 05/12](source-cleanup-2026-12-05.md) | Thay đổi cấu trúc/tài liệu, lỗi comparator và kết quả kiểm thử local |
| [Kế hoạch release 16/11](release-plan-2026-11-16.md) | Mục tiêu, phân công và gate tại thời điểm lập kế hoạch |
| [Rà soát database 23/11](database-review-2026-11-23.md) | Snapshot host/DB, backup và công việc database trước đây |
| [Rà soát yêu cầu 27–28/11](requirements-review-2026-11-27.md) | Phát hiện, ưu tiên, safety và kế hoạch kiểm chứng |
| [LLM safety 28/11](LLM_SAFETY_REVIEW_2026-11-28.md) | Kiểm tra redaction/injection/output trong phạm vi đã ghi |
| [Tối ưu tải 28/11](TOI_UU_HIEU_NANG_100_NGUOI_DUNG_2026-11-28.md) | Lượt đo 100 HTTP session và giới hạn suy luận |
| [Demo Vercel 27/11](vercel-demo-2026-11-27.md) | Smoke trên môi trường demo tại ngày ghi |

Các log/backend/race reports khác giữ nguyên để đối chiếu bằng chứng. Hướng dẫn mới: [SETUP](../SETUP.md), [TESTING](../TESTING.md), [OPERATIONS](../OPERATIONS.md) và [điều kiện nghiệm thu](../PLAN.md).
