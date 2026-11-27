# PROMPT BÀN GIAO DỰ ÁN: Trợ lý tìm trọ Hai Bà Trưng

> Cách dùng: mở cuộc trò chuyện mới, **đính kèm file zip mới nhất của dự án** (hoặc ít nhất các file cần sửa),
> dán toàn bộ nội dung dưới đường kẻ, rồi ghi yêu cầu vào mục cuối cùng.

---

Bạn sẽ tiếp tục phát triển một dự án mà chính bạn (Claude) đã xây dựng trong một cuộc trò chuyện trước. Bạn không còn nhớ gì, nên tài liệu này là bản bàn giao. Hãy đọc hết, rồi **mở và đọc trực tiếp các file liên quan trong bản zip đính kèm trước khi sửa**. Code thật luôn đúng hơn tài liệu này nếu hai bên mâu thuẫn.

## 1. Bối cảnh

- Người dùng là sinh viên Việt Nam, làm bài tập nhóm. Luôn trả lời bằng **tiếng Việt**, giải thích dễ hiểu, hướng dẫn từng bước khi cần chạy lệnh.
- Máy người dùng: **Windows, PowerShell, VS Code**. Thư mục dự án: `D:\University\Study\Junior\CĐTT\cdtt_nhom20_phongtro` (trước 26/11/2026 tên là `hbt-room-agent`). Môi trường ảo `.venv`. Đã từng gặp lỗi Execution Policy (đã xử lý bằng `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`).
- LLM người dùng đang dùng: **Google Gemini** qua endpoint tương thích OpenAI (`https://generativelanguage.googleapis.com/v1beta/openai/`), model `gemini-3.8-flash`, key nằm trong `.env`.
- Đề bài: xây MVP gồm tối thiểu **model, workflow agent, guardrails, call tool**; nâng cao có **RAG hoặc MCP tooling layer, observability và evals**. Phải nộp GitHub repo, slides, video giới thiệu và demo, thuyết trình kỹ thuật (kiến trúc, luồng xử lý, quyết định kỹ thuật chính). Dự án đáp ứng đủ cả phần nâng cao.
- Chủ đề: AI Agent giúp sinh viên tìm phòng trọ khu **Hai Bà Trưng, Hà Nội** (quanh ĐH Bách khoa, ĐH Xây dựng, ĐH Kinh tế Quốc dân), theo **tiêu chí riêng của từng sinh viên**.

## 2. Kiến trúc tóm tắt

Python 3.10+ (đã test trên 3.12), FastAPI, Pydantic v2, thư viện `openai` (bản 3.x), `mcp` (bản 2.x; code tương thích cả 1.x), `openpyxl`. Giao diện là một file HTML/JS thuần + Leaflet đóng gói sẵn. Không có cơ sở dữ liệu: dữ liệu là file JSON nạp vào bộ nhớ khi khởi động.

Luồng một tin nhắn (`app/agent.py`, mỗi bước là một span trong trace):

```
guard_input → understand (quy tắc + LLM, lai ghép) → guard_scope → update_profile (bộ nhớ hồ sơ theo phiên)
→ route [help | clarify | act] → act: LLM function calling ≤ MAX_TOOL_STEPS (hoặc planner quy tắc)
→ respond (LLM hoặc câu trả lời mẫu) → guard_output → lưu trace → trả JSON cho giao diện
```

Chạy: `python -m uvicorn app.main:app --reload`, mở http://localhost:8000. Không có API key thì chạy **chế độ quy tắc**. Có key mà LLM lỗi thì **tự lùi về quy tắc** và ghi lý do vào `trace.tags.fallback`.

## 3. Bản đồ file

| File | Vai trò |
|---|---|
| `app/main.py` | FastAPI: `/`, `/api/chat`, `/api/profile/{id}` (GET/PATCH), `/api/relax/{id}`, `/api/reset/{id}`, `/api/results/{id}`, `/api/health`, `/api/traces`, `/api/metrics`, `/api/rooms/{id}`, `/api/campuses` |
| `app/agent.py` | Workflow agent. `RoomAgent.handle()`, `_understand`, `_llm_agent`, `_rule_plan`, `_call_tool`, `_template_answer`, `_finish`; `Session`/`SessionStore` (bộ nhớ trong RAM); `apply_removals`; `_tool_call_dict` (giữ thought signature Gemini); `profile_chips`; `HELP_TEXT` |
| `app/llm.py` | `LLMClient.chat()` / `json_call()` (ghi span `llm` kèm token), `parse_json`, `LLMError` |
| `app/prompts.py` | `EXTRACT_SYSTEM`, `AGENT_SYSTEM` (có cụm **"QUY TẮC BẮT BUỘC"**), `extract_system()`, `agent_system()` chèn danh sách trường và ghi chú demo động |
| `app/nlp_vi.py` | Bộ phân tích tiếng Việt theo quy tắc: `extract()`, `parse_budget/distance/amenities/gender/occupants`, `AMENITY_SYNONYMS`, `OTHER_AREAS`, `KNOWLEDGE_KEYWORDS`, `INFO_QUESTION`, `SOFT_MARKERS`, `REMOVE_MARKERS` |
| `app/tools.py` | 9 tool + lớp tham số Pydantic: `search_rooms`, `get_room_detail`, `estimate_monthly_cost`, `distance_to_campus`, `normalize_location`, `list_campuses`, `search_knowledge`, `suggest_relaxation`, `compare_rooms`. `REGISTRY`, `execute_tool()`, `public_result()` (bỏ khoá bắt đầu bằng `_`), `compact_room()` |
| `app/ranking.py` | Code xác định, không LLM: `check_hard_constraints`, `score_room` + `WEIGHTS` (4 chế độ ưu tiên), `_explain` (lý do ✓ / lưu ý !), `rank_rooms`, `estimate_monthly_cost` + `DEFAULT_KWH_PER_PERSON=70` (+30 nếu có điều hoà), `suggest_relaxation`/`_relax`/`RELAX_LABELS`, `fmt_vnd`, `fmt_num` |
| `app/guardrails.py` | `check_input` (độ dài, injection, xúc phạm, gian lận, che SĐT/CCCD/email), `check_output` (mã phòng và số tiền phải có trong kết quả tool, che SĐT, chống lộ prompt) |
| `app/rag.py` | BM25 trên `data/knowledge/*.md`, chia đoạn theo `## `, bigram, stopword, yêu cầu khớp ≥ 2 từ, lọc đoạn yếu |
| `app/observability.py` | `Trace`/`Span`, `TraceStore.save()` ghi `logs/traces.jsonl`, `metrics()` |
| `app/models.py` | `StudentProfile` (+ `merge()`), `Room`, `Campus` (có `abbr`), `RankedRoom`, `AMENITIES`, `PRIORITY_LABELS`, `ChatRequest`, `ProfilePatch` |
| `app/data_store.py` | `DataStore` (nạp JSON, `is_demo`, `normalize_location`, `distance_km`), `haversine_km`, `strip_accents`, `get_store()` (cache) |
| `app/config.py` | `Settings` đọc `.env`: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `AGENT_MODE` (auto/rule), `MAX_TOOL_STEPS`, `LLM_TIMEOUT_S`, `MAX_INPUT_CHARS` |
| `mcp_server.py` | Công bố cùng 9 tool qua MCP (import `MCPServer` của mcp 2.x, lùi về `FastMCP` của 1.x) |
| `data/rooms.json` | 117 phòng THẬT (`is_demo: false`), mã `HBT-001..117`, sinh bởi `scripts/import_sheet.py` từ Google Sheet của nhóm (tải .xlsx). Không sửa tay |
| `data/campuses.json` | Trường: `hust` (BK), `neu` (KT), `huce` (XD). Thêm trường chỉ cần sửa file này |
| `data/wards.json` | `new_wards` (Bạch Mai, Hai Bà Trưng, Vĩnh Tuy ← các phường cũ) và 18 tuyến phố có toạ độ |
| `data/knowledge/` | 7 tài liệu RAG: checklist xem phòng, hợp đồng và đặt cọc, lừa đảo, tạm trú, chi phí, khu vực HBT, ở ghép |
| `data/mau_nhap_phong.xlsx` | Mẫu Excel nhập phòng thực tế (trang `Phong`, `Danh_muc`, `Huong_dan`) |
| `static/index.html` | Giao diện: chat, nhãn hồ sơ, bản đồ Leaflet (nền OpenStreetMap, dự phòng OSM France), thẻ phòng kiểu "biển số nhà", bảng chi phí, panel trace; sáng/tối; responsive |
| `scripts/rooms_data.py` | `template` / `import [--mode append\|replace] [--dry-run]` / `export` / `check`; kiểm tra từng ô, tự cấp mã, quy đổi phường, sao lưu vào `data/backups/` |
| `scripts/generate_rooms.py` | Sinh 96 phòng demo (seed 2026); từ chối ghi đè khi có phòng thật trừ khi `--force` |
| `scripts/mcp_client_demo.py` | Client MCP mẫu |
| `tests/` | 36 test (`test_core` 24, `test_agent` 9 có **FakeLLM** theo kịch bản, `test_api` 3 kể cả MCP qua stdio). `conftest.py` ép `AGENT_MODE=rule` |
| `evals/` | `dataset.jsonl` 35 tình huống (extraction, multi_turn, constraints, guardrail, clarify, knowledge, paging), `run_evals.py` chấm 8 chỉ số → `results/report-<mode>.md` |
| `docs/` | `ARCHITECTURE.md`, `DEMO_SCRIPT.md`, `Huong_dan_bo_sung_du_lieu.docx`, `Cau_truc_du_an.docx`, file này |

## 4. Nguyên tắc thiết kế: KHÔNG được phá vỡ

1. **LLM chọn tool và diễn giải, code quyết định.** Phòng nào đạt tiêu chí, điểm số, chi phí đều do `ranking.py` tính. Không để LLM tự lọc hay tự tính giá.
2. **Guardrail nằm ngoài model**, bằng code. Mọi mã phòng và số tiền trong câu trả lời phải đến từ kết quả tool. Nếu sai, `_finish` thay bằng `_template_answer`. Thêm số tiền mới vào câu trả lời thì phải đảm bảo nó nằm trong kết quả tool, hoặc được thêm vào tập `amounts` trong `_finish`.
3. **Một tool registry, hai cách dùng.** Thêm hoặc sửa tool trong `app/tools.py` thì phải cập nhật hàm tương ứng trong `mcp_server.py`.
4. **Luôn có đường lùi.** Mọi lời gọi LLM phải bắt được `LLMError`, lùi về quy tắc, và ghi `trace.tags["fallback"]`. Chế độ quy tắc phải chạy được đủ tính năng.
5. **Mọi bước quan trọng nằm trong `trace.span(...)`** với `kind` thuộc node/tool/llm/guardrail. Guardrail kích hoạt thì đặt `sp.attrs["triggered"] = True`.
6. **Không bịa dữ liệu.** Phòng không có toạ độ (`location_confidence: unknown`) không bao giờ được gán toạ độ giả, và bị loại khi lọc theo khoảng cách.
7. **Định dạng Việt Nam:** tiền dùng `fmt_vnd` (VD "1,6 triệu"), số thập phân dùng `fmt_num` (dấu phẩy). Câu chữ hiển thị viết tiếng Việt có dấu, giọng thân thiện, ngắn gọn.
8. **Các danh sách mẫu so khớp viết chữ thường KHÔNG dấu** (trừ `PROFANITY_RAW` và `parse_gender` dùng văn bản gốc có dấu). Văn bản được chuẩn hoá bằng `strip_accents`.
9. **Thêm trường dữ liệu mới phải có giá trị mặc định**, để `rooms.json` cũ vẫn hợp lệ.

## 5. Các bẫy đã gặp (đừng lặp lại)

- "NEU" (Kinh tế Quốc dân) trùng "nếu" khi bỏ dấu, nên phải xử lý riêng trong `DataStore.normalize_location`. "năm 2" (năm học) trùng "nam" (giới tính). "phường Bách Khoa" là phường, không phải trường.
- Số thập phân "1.5 triệu" làm tách câu sai, nên `_segments` chỉ tách ở dấu chấm/phẩy không nằm giữa hai chữ số.
- **Gemini 3.x** trả `extra_content.google.thought_signature` trong tool call. Bắt buộc gửi lại nguyên vẹn (`_tool_call_dict`), nếu không sẽ lỗi 400.
- `mcp` 2.x đổi `FastMCP` thành `MCPServer` (`mcp.server.mcpserver`).
- **CARTO basemap cần API key** (trả về ảnh "API KEY REQUIRED" với mã 200, nên không bắt được bằng `tileerror`). Chỉ dùng nền OpenStreetMap.
- `--reload` của uvicorn chỉ theo dõi file `.py`. Sửa `.json`, `.md`, nhập Excel xong thì phải **khởi động lại server**.
- `pkill -f "uvicorn app"` trong cùng lệnh bash sẽ tự kill chính shell đó. Hãy dừng server theo PID.
- Mã phòng giới hạn `HBT-\d{3}` (tối đa 999) ở `guardrails.ROOM_ID_RE` và pattern trong `tools.py`.
- Một số test và eval phụ thuộc dữ liệu demo (`test_ranking_respects_hard_constraints`, `test_budget_including_utilities_is_stricter`, `test_relaxation_when_no_result`, các test API/agent cần phòng gần BK < 3tr, gần XD ≤ 2,5tr). Khi người dùng chuyển sang dữ liệu thật mà các test này fail, sửa **kỳ vọng của test**, không sửa code.
- Bộ eval được viết cùng lúc với bộ quy tắc, nên điểm 100% ở chế độ quy tắc chưa khách quan. Khuyến khích thêm câu hỏi do người khác viết.

## 6. Cách làm việc khi người dùng yêu cầu sửa

1. **Đọc file thật trước.** Giải nén zip, đọc các file liên quan (dùng `grep` tìm mọi chỗ một tên xuất hiện). Không sửa dựa trên trí nhớ hay riêng tài liệu này.
2. **Sửa tối thiểu, đúng phong cách sẵn có:** tên biến tiếng Anh, chú thích và chuỗi hiển thị tiếng Việt, type hints, Pydantic cho dữ liệu vào.
3. **Thêm tiêu chí lọc mới** phải đi qua đủ các chỗ: `Room`, `StudentProfile`, `check_hard_constraints`, `_explain`, `RELAX_LABELS`, `nlp_vi.extract`, `SearchRoomsArgs`, `EXTRACT_SYSTEM`, `profile_chips`, `scripts/rooms_data.py` (COLUMNS, `row_to_room`, `cmd_export`), `mcp_server.search_rooms`. Mẹo: tìm mọi chỗ xuất hiện `free_hours`.
4. **Kiểm tra sau khi sửa:** `python -m pytest -q` (phải pass hết), `AGENT_MODE=rule python evals/run_evals.py`. Nếu sửa giao diện thì mở trình duyệt kiểm tra cả chế độ sáng, tối và màn hình điện thoại. Thêm test hoặc tình huống eval cho tính năng mới.
5. **Bàn giao:** đưa file đã sửa (hoặc zip mới), liệt kê file nào thay đổi và chép vào đâu, có cần `pip install` hay khởi động lại server không. Nói rõ những gì chưa kiểm chứng được (VD gọi LLM thật khi môi trường không có mạng).
6. **Trung thực:** nếu phát hiện lỗi do chính thiết kế trước đó gây ra, nói thẳng và sửa. Không khẳng định thông tin pháp lý, giá cả hay tên model mà chưa kiểm chứng. Tra cứu khi cần.
7. Cuối buổi, **cập nhật mục 8 (nhật ký thay đổi)** của file này để lần sau tiếp tục được.

## 7. Lệnh hay dùng

```powershell
.venv\Scripts\activate
python -m uvicorn app.main:app --reload
python -m pytest -q
python evals/run_evals.py
python scripts/rooms_data.py import data/mau_nhap_phong.xlsx --dry-run
python scripts/rooms_data.py export data/phong.xlsx
python scripts/mcp_client_demo.py
```

## 8. Nhật ký thay đổi

- **11/2026 – phiên bản hiện tại:** đủ 8 thành phần đề bài; 36 test pass; eval 32/32 ở chế độ quy tắc; Gemini 3.x thought signature đã xử lý; bản đồ dùng OpenStreetMap; công cụ nhập/xuất Excel; danh sách trường lấy từ dữ liệu; ghi chú "minh hoạ" tự ẩn khi hết phòng demo; hai tài liệu Word trong `docs/`.
- **19/11/2026:** sửa lỗi nhánh LLM bị crash (`prompts.agent_system` gọi `DataStore.is_demo` nhưng `data_store.py` trong zip chưa có, khiến 4 test LLM fail) và thêm `except Exception` trong `_act` để lỗi ngoài dự kiến vẫn lùi về quy tắc; thêm tập eval độc lập `evals/holdout.jsonl` (25 tình huống) và tham số `--dataset` cho `run_evals.py`; holdout phát hiện lỗi "không quá 2 cây số" bị đọc thành ngân sách 2 triệu, đã sửa trong `nlp_vi.py` (thêm "cay so", "ki lo" vào `_NOT_MONEY`, hiểu "3 triệu rưỡi"); thêm GitHub Actions CI; 38 test pass; eval 32/32 (chính), 19/25 (holdout, 6 ca trượt giữ nguyên có chủ đích). Viết lại `DEMO_SCRIPT.md` có lời thoại, thêm `docs/NOP_BAI.md`, làm slides thuyết trình.
- **Lưu ý:** bản zip gửi lên ngày 19/11 KHÔNG có `scripts/rooms_data.py`, `data/mau_nhap_phong.xlsx`, hai file `.docx` trong `docs/`, và `campuses.json` chưa có `abbr`, dù mục 3 có nhắc. Có thể zip là bản cũ hoặc trộn phiên bản. Lần sau nhớ zip đúng thư mục mới nhất.
- **19/11/2026 (2):** xoá 96 phòng demo, nhập 117 phòng thật từ Google Sheet bằng script mới `scripts/import_sheet.py` (đọc mọi trang có cột "Địa chỉ", nhận cột theo từ khoá, tách phí theo phòng/người, toạ độ ước lượng theo tuyến phố trong `HBT_STREETS`, cột tuỳ chọn Vĩ độ/Kinh độ/Link). `Room` thêm trường có mặc định: `water_price_per_m3`, `fees_per_person`, `unknown`, `source`, `room_number`, `available_from`; `area_m2`, `khep_kin`, `shared_owner`, `free_hours`, `pets_allowed`, `posted_days_ago` thành Optional (None = tin không ghi; tiêu chí bắt buộc chỉ đạt khi ghi rõ). Thẻ phòng hiện SĐT liên hệ; ghi chú "minh hoạ" tự ẩn (`/api/health` trả `is_demo`). `generate_rooms.py` từ chối ghi đè dữ liệu thật trừ khi `--force`. Sửa kỳ vọng 2 test và 4 tình huống eval theo dữ liệu mới. 45 test pass; eval 32/32, holdout 19/25. Hướng dẫn: `docs/CAP_NHAT_DU_LIEU.md`.
- **26/11/2026:** phân trang kết quả. `ranking.rank_all` + `page_slice`; `search_rooms` trả thêm `_all_ranked` (LLM vẫn chỉ thấy `limit` phòng); `Session` lưu `results`, `results_key`, `page`, `page_size`; API mới `GET /api/results/{session_id}`; lệnh chat "xem thêm"/"trang N"/"trang trước" qua `nlp_vi.parse_page_command` (span `page`, không gọi LLM); phản hồi `/api/chat` có trường `page`; giao diện có thanh chuyển trang, bản đồ vẽ marker của trang đang xem; sửa lỗi bản đồ Leaflet đè lên danh sách phòng (`isolation: isolate`, `min-height: 0`). Biến mới `RESULTS_PAGE_SIZE`. 67 test pass (thêm `tests/test_paging.py`); eval 35/35 (thêm 3 tình huống `pg-*`, chỉ số `paging_accuracy`), holdout 19/25.
- **26/11/2026 (2):** đổi tên dự án thành `cdtt_nhom20_phongtro` (thư mục, repo, tên MCP server). Viết lại README gọn hơn. Thêm tổng tiền ước tính mỗi tháng trên từng phòng: `estimate_monthly_cost` trả thêm `total_low`, `total_high`, `estimated_items`; `compact_room` có `monthly_total_range`; thẻ phòng có khối "Tổng ước tính mỗi tháng" (tổng, khoảng theo lượng điện, từng khoản, mỗi người, khoản tin không ghi); câu trả lời chat nêu tổng ước tính; prompt thêm yêu cầu nêu `monthly_total`. 72 test pass (thêm `tests/test_cost.py`); eval 35/35, holdout 19/25.
- Chưa làm:  eval ở chế độ LLM với key thật (người dùng tự chạy); dữ liệu phòng thật (nhóm đang thu thập); lưu hồ sơ bền vững (hiện mất khi khởi động lại server).

## 9. Yêu cầu của tôi lần này

(Ghi yêu cầu vào đây. Ví dụ: "Thêm tiêu chí 'có chỗ để ô tô'", "Đổi màu giao diện", "Sửa lỗi: [dán thông báo lỗi]", "Làm slide thuyết trình kỹ thuật".)
