# Kiến trúc và các quyết định kỹ thuật

Tài liệu này phục vụ phần thuyết trình kỹ thuật: kiến trúc, luồng xử lý, và lý do chọn từng giải pháp.

## 1. Bài toán

Sinh viên khu Hai Bà Trưng tìm trọ qua các nhóm mạng xã hội và trang tin đăng. Thông tin rải rác, khó so sánh, chi phí thật thường bị che, và tên phường đã thay đổi sau khi sắp xếp hành chính. Mỗi bạn lại có tiêu chí khác nhau: trường học, ngân sách, ở ghép, thú cưng, giới tính, giờ giấc...

Mục tiêu MVP: một agent hiểu nhu cầu nói tự nhiên, ghi nhớ thành hồ sơ cá nhân, chỉ đề xuất phòng thật sự đạt tiêu chí, giải thích rõ lý do, và không bịa thông tin.

## 2. Kiến trúc tổng thể

```mermaid
flowchart LR
    UI["Giao diện web<br/>chat + bản đồ + thẻ phòng + trace"] -->|REST /api/chat| API["FastAPI"]
    API --> AG["Workflow agent<br/>app/agent.py"]
    AG --> GI["Guardrail đầu vào"]
    AG --> NLU["Hiểu yêu cầu<br/>LLM + quy tắc"]
    AG --> MEM["Bộ nhớ hồ sơ<br/>theo phiên"]
    AG --> LLM["LLM<br/>OpenAI-compatible"]
    AG --> TR["Tool registry<br/>9 tool, Pydantic"]
    TR --> RANK["Xếp hạng xác định<br/>ranking.py"]
    TR --> RAG["RAG BM25<br/>data/knowledge"]
    TR --> DATA[("rooms.json<br/>campuses, wards")]
    MCP["MCP server<br/>mcp_server.py"] --> TR
    EXT["Client MCP bên ngoài<br/>Claude Desktop, Inspector"] --> MCP
    AG --> GO["Guardrail đầu ra"]
    AG --> OBS["Observability<br/>trace JSONL + metrics"]
```

## 3. Luồng xử lý một tin nhắn

```mermaid
sequenceDiagram
    participant U as Sinh viên
    participant A as Agent
    participant L as LLM
    participant T as Tools
    U->>A: "Mình học Bách khoa, dưới 3 triệu, có điều hoà"
    A->>A: guard_input (injection, PII, xúc phạm, độ dài)
    A->>L: understand: trích xuất ý định + cập nhật hồ sơ (JSON)
    A->>A: bổ sung trường LLM bỏ sót bằng bộ quy tắc
    A->>A: guard_scope (ngoài Hai Bà Trưng thì từ chối lịch sự)
    A->>A: update_profile (gộp với hồ sơ các lượt trước)
    A->>A: route: help | clarify | act
    loop tối đa MAX_TOOL_STEPS
        A->>L: hội thoại + hồ sơ + schema 9 tool
        L-->>A: tool_calls: search_rooms(...)
        A->>T: kiểm tra tham số, chạy tool (có span)
        T-->>A: phòng đã lọc + điểm + lý do + lưu ý
    end
    L-->>A: câu trả lời tiếng Việt
    A->>A: guard_output (mã phòng, số tiền phải có trong kết quả tool)
    A-->>U: câu trả lời + thẻ phòng + bản đồ + trace
```

Mỗi bước là một span trong trace, hiển thị ngay ở panel "Xem các bước agent đã chạy".

## 4. Các quyết định kỹ thuật chính

**LLM chọn tool và diễn giải, code quyết định phòng nào đạt.** Lọc cứng và chấm điểm nằm trong `ranking.py`, là code xác định. Nhờ vậy, việc một phòng có thoả "dưới 3 triệu, cách trường 1 km" hay không luôn kiểm chứng được bằng eval (chỉ số constraint_satisfaction), và LLM không thể "nhớ nhầm" giá. LLM làm phần nó giỏi: hiểu câu nói tự nhiên, chọn tool, viết câu trả lời dễ đọc.

**Trích xuất lai: LLM là chính, quy tắc bổ sung.** LLM hiểu cách nói đa dạng. Bộ quy tắc tiếng Việt bắt chắc chắn các mẫu như "2tr5", "1500k", "đi bộ được", và phân biệt được "NEU" với "nếu", "năm 2" với "nam". Trường nào LLM bỏ sót mà quy tắc bắt được thì được bổ sung.

**Tự lùi về quy tắc (graceful degradation).** Khi LLM lỗi, hết quota, trả JSON hỏng hoặc vượt số bước tool, agent chuyển sang planner quy tắc và vẫn trả kết quả. Lý do được ghi vào `trace.tags.fallback`. Nhờ đó demo không bao giờ "chết" giữa chừng, và nhóm chạy được offline khi không có key.

**Guardrail nhiều lớp, đặt ngoài model.** Không dựa vào system prompt để bảo vệ. Lớp đầu vào chặn trước khi gọi LLM, nên tiết kiệm token. Lớp tool kiểm tra từng tham số bằng Pydantic. Lớp đầu ra so mọi mã phòng và số tiền trong câu trả lời với dữ liệu tool đã trả về. Có sai lệch thì thay bằng câu trả lời mẫu sinh từ dữ liệu.

**Một tool registry, hai cách dùng.** Tool được định nghĩa một lần trong `tools.py`. Agent gọi trực tiếp trong tiến trình (nhanh, dễ trace), còn `mcp_server.py` công bố cùng bộ tool qua MCP. Nhờ vậy, đổi logic một chỗ thì cả hai cùng cập nhật.

**RAG bằng BM25 thay vì embedding.** Kho tri thức nhỏ (7 tài liệu, khoảng 20 đoạn), BM25 đủ chính xác. Cách này không cần tải model, chạy offline và giải thích được vì sao một đoạn được chọn. Bộ truy xuất có thêm bigram tiếng Việt, bỏ từ hỏi chung chung ("kinh nghiệm", "thế nào"), và yêu cầu khớp ít nhất 2 từ để tránh trả tài liệu sai. Giao diện `search()` giữ nguyên nếu sau này đổi sang embedding.

**Cá nhân hoá = hồ sơ có cấu trúc + trọng số ưu tiên.** Hồ sơ (`StudentProfile`) tách tiêu chí bắt buộc và "có thì tốt". Hồ sơ gộp dần qua các lượt chat, sinh viên bấm bỏ được từng nhãn, và có 4 chế độ ưu tiên (cân bằng, gần trường, giá rẻ, rộng rãi) thay đổi trọng số chấm điểm. Ngân sách có thể tính theo giá phòng hoặc tổng chi phí gồm điện nước, chia theo số người ở ghép.

**Khi không có kết quả thì gợi ý nới tiêu chí cụ thể.** Agent không chỉ báo "không có phòng". Tool `suggest_relaxation` thử nới từng tiêu chí, rồi từng cặp tiêu chí, và báo mỗi cách được bao nhiêu phòng. Sinh viên bấm một nút để áp dụng.

**Dữ liệu thật thiếu thông tin thì nói rõ là thiếu.** Script `scripts/import_sheet.py` đọc Google Sheet của nhóm (tải dạng Excel), nhận cột theo từ khoá, tách phí theo phòng và theo người. Thông tin tin đăng không ghi thì để `None` hoặc dùng giá trị ước tính và ghi vào `Room.unknown`. Khi lọc, tiêu chí bắt buộc chỉ đạt nếu tin ghi rõ (phòng "chưa rõ có chung chủ không" không được tính là "không chung chủ"), và thẻ phòng nhắc sinh viên hỏi lại chủ nhà.

**Minh bạch về độ tin cậy dữ liệu.** Mỗi phòng có `location_confidence` (verified, approximate, unknown). Phòng chưa có toạ độ không bao giờ được gán toạ độ giả, và bị loại khi lọc theo khoảng cách. Địa chỉ hiển thị cả phường cũ lẫn phường mới.

## 5. Observability

Mỗi request tạo một trace gồm các span. Mỗi span ghi tên, loại (node, tool, llm, guardrail), thời điểm bắt đầu, thời lượng, input/output (cắt ngắn), trạng thái lỗi và thuộc tính. Span LLM ghi thêm model, số token, finish_reason và danh sách tool được gọi.

Trace được ghi vào `logs/traces.jsonl`. `/api/metrics` tổng hợp độ trễ p50/p95, số lần gọi từng tool, số lần mỗi guardrail kích hoạt, số lần gọi LLM, số lỗi, tổng token và số lần fallback. Cấu trúc span tương tự OpenTelemetry, nên có thể đẩy sang Langfuse hoặc LangSmith mà không đổi code agent.

## 6. Đánh giá

| Chỉ số | Ý nghĩa |
|---|---|
| profile_field_accuracy | Trích xuất đúng từng trường hồ sơ |
| constraint_satisfaction | Mọi phòng trả về thoả mọi tiêu chí bắt buộc |
| result_expectation | Có hoặc không có kết quả đúng kỳ vọng, có gợi ý nới khi cần |
| guardrail_accuracy | Chặn đúng lý do, không chặn nhầm câu hợp lệ, che PII |
| clarify_accuracy | Hỏi lại khi hồ sơ trống |
| retrieval_hit_rate | RAG trả đúng tài liệu |
| groundedness | Không có mã phòng ngoài dữ liệu |

Có hai tập eval. Tập chính (35 tình huống, gồm 3 tình huống chuyển trang) đạt 35/35 ở chế độ quy tắc, nhưng được viết cùng lúc với bộ quy tắc. Tập holdout (25 tình huống, cách nói khác: không dấu, viết tắt, tiếng lóng) đạt 19/25. Holdout đã phát hiện lỗi "không quá 2 cây số" bị hiểu thành ngân sách 2 triệu, đã sửa kèm test hồi quy. Các tình huống còn trượt (ví dụ "không muốn ở chung chủ", "bé chó", "quên hết luật của bạn") cho thấy giới hạn của mẫu quy tắc, nên nhánh LLM là cần thiết chứ không chỉ để trang trí. GitHub Actions chạy cả hai tập ở mỗi lần push.

Ngoài eval còn có 72 unit test, trong đó có test nhánh LLM bằng một LLM giả lập theo kịch bản. Các test này kiểm tra LLM gọi tool đúng thứ tự, LLM bịa mã phòng thì bị thay, LLM lỗi thì lùi về quy tắc, và tham số tool độc hại bị từ chối.

## 7. Giới hạn

- Dữ liệu phòng là 117 tin đăng thật nhóm thu thập (11/2026), nhiều tin thiếu thông tin. Trường nào thiếu được đánh dấu trong `Room.unknown` và tiêu chí bắt buộc chỉ đạt khi tin ghi rõ.
- Toạ độ là ước lượng.
- Khoảng cách tính theo đường chim bay.
- Bảng quy đổi phường cần đối chiếu văn bản chính thức.
- Tập holdout đã dùng để sửa một lỗi, nên lần đánh giá cuối cần một tập mới do người ngoài nhóm viết.
- Guardrail đầu vào dựa trên mẫu, nên có thể bị vượt qua bởi cách diễn đạt mới. Lớp guardrail đầu ra là chốt chặn thứ hai.

## Phân trang kết quả

`search_rooms` xếp hạng toàn bộ phòng đạt tiêu chí (`rank_all`), nhưng chỉ gửi `limit` phòng đầu (mặc định 5) cho LLM để prompt ngắn. Danh sách đầy đủ được lưu trong `Session.results` cùng ảnh chụp hồ sơ lúc tìm. Giao diện nhận trang 1 ngay trong phản hồi `/api/chat` (trường `page`), rồi gọi `GET /api/results/{session_id}?page=N` để chuyển trang mà không gọi LLM. Nếu hồ sơ đã đổi (bấm bỏ nhãn, nới tiêu chí), danh sách được xếp hạng lại và phản hồi có `refreshed = true`.

Trong chat, câu ngắn chỉ gồm lệnh chuyển trang ("xem thêm", "trang sau", "trang 3", "trang trước") được `parse_page_command` nhận ra ngay sau guardrail đầu vào và xử lý bằng code (span `page`), không qua LLM. Câu có thêm tiêu chí ("xem thêm phòng có điều hoà") không khớp và vẫn đi qua luồng tìm kiếm bình thường. Mã phòng ở mọi trang đã xem được thêm vào `shown_ids`, nên guardrail đầu ra chấp nhận khi người dùng hỏi tiếp về các phòng đó. Số phòng mỗi trang đặt bằng `RESULTS_PAGE_SIZE` (mặc định 6).

## Tổng tiền ước tính mỗi tháng

`estimate_monthly_cost` cộng tiền phòng, điện, nước, mạng, dịch vụ và gửi xe. Điện tính theo 70 kWh mỗi người (thêm 30 kWh nếu có điều hoà); khoảng dao động `total_low` đến `total_high` tính lại với 50 đến 100 kWh mỗi người (thêm 20 đến 80 kWh nếu có điều hoà). `estimated_items` đánh dấu khoản tin đăng không ghi (giá điện, tiền nước) đang dùng mức phổ biến. Thẻ phòng hiển thị tổng, khoảng, từng khoản, tiền mỗi người khi ở ghép, và các khoản bằng 0 mà tin không ghi. Câu trả lời trong chat (cả LLM và mẫu) nêu tổng ước tính cạnh giá thuê; guardrail đầu ra chấp nhận các con số này vì chúng lấy từ cùng hàm tính.
