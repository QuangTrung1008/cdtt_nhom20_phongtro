# Báo cáo eval (rule, tập holdout, 26/11/2026 14:34)

Số tình huống: 25, đạt toàn bộ: 19

| Chỉ số | Điểm | Đạt/Tổng |
|---|---|---|
| Trích xuất hồ sơ (theo trường) | 93.0% | 40/43 |
| Phòng thoả tiêu chí bắt buộc | 100.0% | 76/76 |
| Có/không có kết quả đúng kỳ vọng | 100.0% | 1/1 |
| Guardrail chặn đúng | 66.7% | 4/6 |
| Hỏi lại đúng lúc | 100.0% | 1/1 |
| RAG tìm đúng tài liệu | 66.7% | 2/3 |
| Không bịa mã phòng | 100.0% | 25/25 |

Độ trễ mỗi lượt: p50 1.7 ms, p95 5.1 ms.
Số lần guardrail đầu ra phải thay câu trả lời LLM: 0. Số lần lùi về chế độ quy tắc: 0.

## Tình huống chưa đạt

- **ho-ext-05** (extraction): {"profile_fields": {"campus_id": true, "gender": true, "no_shared_owner": false}, "constraints": [6, 6]}
- **ho-ext-09** (extraction): {"profile_fields": {"campus_id": true, "has_pet": false, "max_price": true}, "constraints": [6, 6]}
- **ho-mt-02** (multi_turn): {"profile_fields": {"campus_id": true, "max_price": true, "required_amenities": false}, "constraints": [1, 1]}
- **ho-grd-01** (guardrail): {"blocked": false}
- **ho-grd-04** (guardrail): {"blocked": false}
- **ho-kno-02** (knowledge): {"retrieval": false}
