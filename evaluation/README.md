# Protocol và hồ sơ đánh giá

| File | Vai trò |
| --- | --- |
| [data_protocol.json](data_protocol.json) | Split, loại trừ và hashes của protocol dữ liệu đã ghi nhận |
| [brief_samples.json](brief_samples.json) | Bộ mẫu tổng hợp cho các runner LLM |
| [fallback_criteria.md](fallback_criteria.md) | Tiêu chí đánh giá fallback |
| [acceptance.csv](acceptance.csv) | Ma trận yêu cầu/evidence, cập nhật theo lượt nghiệm thu |
| [acceptance-review-20261127.csv](acceptance-review-20261127.csv) | Snapshot rà soát ngày 27/11 |
| [ml_comparison_report.md](ml_comparison_report.md) | Báo cáo model theo split và dữ liệu được ghi trong bản đó |
| [fallback_followup_20261201.md](fallback_followup_20261201.md), [02/12](fallback_followup_20261202.md) | Kết quả/chẩn đoán fallback lịch sử |

Các số đo và trạng thái trên là evidence của lượt chạy đã ghi, không chứng nhận model/provider/release hiện tại. Không ghi đè kết quả cũ để che FAIL; lưu run mới với revision, phiên bản model/prompt/policy, cấu hình và command. Raw provider outputs, logs và dữ liệu người dùng ở ngoài Git; chỉ đưa dữ liệu tổng hợp đã rà soát vào báo cáo.

Pytest ghi kết quả fallback của lần chạy vào `.cache/pytest/fallback_results.csv`. Biến `FALLBACK_RESULTS_PATH` cho phép chọn file riêng khi chủ đích thu thập evidence. [TESTING](../docs/TESTING.md) phân biệt unit/mock, integration và live; [PLAN](../docs/PLAN.md) giữ các tiêu chí nghiệm thu.

`scripts/compare_models.py` yêu cầu metrics và predictions thực của cả hai model, cùng SHA-256 và thứ tự text/nhãn với `--test-csv`. Metric tổng hợp phải khớp predictions. Dùng `--candidate-dir`; tên cũ `--distilbert-dir` và JSON key `distilbert` được giữ cho các consumer cũ. Report mới sinh từ số đo, không tự xác nhận seal/training provenance hoặc ghi đè report lịch sử.
