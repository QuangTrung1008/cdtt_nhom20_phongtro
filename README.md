# cdtt_nhom20_phongtro: Trợ lý tìm trọ Hai Bà Trưng

![CI](https://github.com/QuangTrung1008/cdtt_nhom20_phongtro/actions/workflows/ci.yml/badge.svg)

AI Agent giúp sinh viên tìm phòng trọ quanh ĐH Bách khoa, ĐH Xây dựng và ĐH Kinh tế Quốc dân (Hà Nội). Sinh viên nói nhu cầu bằng tiếng Việt tự nhiên; agent ghi nhớ thành hồ sơ qua nhiều lượt chat, lọc trong 117 tin đăng thật, giải thích vì sao từng phòng phù hợp và cảnh báo điểm cần hỏi lại chủ nhà.

| Bài nộp | Link |
|---|---|
| Slides | [link slides] |
| Video giới thiệu và demo | https://drive.google.com/file/d/1-8vOLjNdaUeklyIM7lkNDoRRUpanj-ha/view?usp=sharing |
| Thuyết trình kỹ thuật | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |

## Mục lục

1. [Chạy thử trong 5 phút](#chạy-thử-trong-5-phút)
2. [Bật LLM](#bật-llm)
3. [Cách dùng](#cách-dùng)
4. [Thành phần theo đề bài](#thành-phần-theo-đề-bài)
5. [Kiểm thử và đánh giá](#kiểm-thử-và-đánh-giá)
6. [API](#api)
7. [Cấu trúc thư mục](#cấu-trúc-thư-mục)
8. [Giới hạn](#giới-hạn)

## Chạy thử trong 5 phút

Cần Python 3.10 trở lên.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux

pip install -r requirements.txt
copy .env.example .env            # macOS / Linux: cp .env.example .env
python -m uvicorn app.main:app --reload
```

Mở http://localhost:8000. Chưa có API key thì agent chạy ở **chế độ quy tắc**: vẫn đủ luồng, chỉ thay LLM bằng bộ phân tích tiếng Việt viết sẵn.

## Bật LLM

Điền 3 dòng trong `.env` theo một nhà cung cấp bất kỳ có API tương thích OpenAI, rồi **khởi động lại máy chủ** (`.env` chỉ được đọc lúc khởi động).

| Nhà cung cấp | `LLM_BASE_URL` | Lấy key ở |
|---|---|---|
| Google Gemini (có gói miễn phí) | `https://generativelanguage.googleapis.com/v1beta/openai/` | aistudio.google.com |
| Groq (có gói miễn phí) | `https://api.groq.com/openai/v1` | console.groq.com |
| OpenAI | `https://api.openai.com/v1` | platform.openai.com |
| Ollama (chạy trên máy, không cần key) | `http://localhost:11434/v1` | |

```
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_API_KEY=key-cua-ban
LLM_MODEL=ten-model
```

`LLM_MODEL` lấy đúng tên trên trang của nhà cung cấp; model phải hỗ trợ function calling. Bật thành công khi http://localhost:8000/api/health trả `"mode": "llm"`. Nếu LLM lỗi (sai key, hết quota, mất mạng), agent tự lùi về chế độ quy tắc và ghi lý do vào trace.

Không commit file `.env` lên GitHub.

## Cách dùng

Gõ nhu cầu như nói chuyện bình thường, ví dụ:

- "Mình học Bách khoa, tìm phòng dưới 3 triệu, đi bộ được, có điều hoà và không chung chủ"
- "Em là nữ, học Kinh tế Quốc dân, ở ghép 2 người, tổng chi phí tính cả điện nước tầm 5 triệu"
- "Đặt cọc phòng trọ thế nào để không bị lừa?"

Kết quả hiện trên bản đồ và thành thẻ phòng, mỗi trang 6 phòng. Mỗi thẻ có **tổng tiền ước tính mỗi tháng** (phòng, điện, nước, mạng, dịch vụ, gửi xe), khoảng dao động theo lượng điện dùng, số tiền mỗi người khi ở ghép, và các khoản tin đăng chưa ghi cần hỏi chủ nhà. Chuyển trang bằng thanh dưới danh sách, hoặc gõ "xem thêm", "trang 3", "trang trước". Bấm × trên nhãn hồ sơ để bỏ một tiêu chí. Panel "Xem các bước agent đã chạy" ở cuối trang hiện trace của từng lượt.

## Thành phần theo đề bài

| Yêu cầu | Cách làm | File chính |
|---|---|---|
| Model | LLM qua API tương thích OpenAI; chế độ quy tắc khi không có key | `app/llm.py`, `app/prompts.py` |
| Workflow agent | Luồng nhiều bước có định tuyến, bộ nhớ hồ sơ, vòng gọi tool tối đa 5 bước, tự lùi về quy tắc khi LLM lỗi | `app/agent.py` |
| Guardrails | Đầu vào (injection, xúc phạm, gian lận, che PII, phạm vi); tham số tool (Pydantic); đầu ra (chống bịa mã phòng và số tiền) | `app/guardrails.py`, `app/tools.py` |
| Call tool | 9 tool: tìm phòng, chi tiết, so sánh, chi phí, khoảng cách, quy đổi phường, tra cứu kiến thức, gợi ý nới tiêu chí | `app/tools.py`, `app/ranking.py` |
| MCP | Cùng bộ tool công bố qua MCP server | `mcp_server.py` |
| RAG | 7 tài liệu kinh nghiệm thuê trọ, truy xuất BM25 tiếng Việt, luôn ghi nguồn | `app/rag.py`, `data/knowledge/` |
| Observability | Trace theo span, ghi `logs/traces.jsonl`, API metrics, panel trace trên giao diện | `app/observability.py` |
| Evals | Tập chính 35 tình huống + holdout 25 tình huống, 8 chỉ số, chạy trên GitHub Actions | `evals/` |

Kiến trúc, luồng xử lý và các quyết định kỹ thuật: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Kiểm thử và đánh giá

```bash
python -m pytest -q                            # 72 unit test
python evals/run_evals.py                      # tập chính -> evals/results/report-<mode>.md
python evals/run_evals.py --dataset holdout    # tập holdout -> report-<mode>-holdout.md
```

Kết quả ở chế độ quy tắc, ngày 26/11/2026:

| Chỉ số | Tập chính (35) | Holdout (25) |
|---|---|---|
| Trích xuất hồ sơ | 100% | 93,0% |
| Phòng thoả tiêu chí bắt buộc | 100% | 100% |
| Guardrail chặn đúng | 100% | 66,7% |
| RAG tìm đúng tài liệu | 100% | 66,7% |
| Không bịa mã phòng | 100% | 100% |
| Chuyển trang đúng | 100% | chưa có tình huống |
| **Đạt toàn bộ** | **35/35** | **19/25** |

Tập chính được viết cùng bộ quy tắc nên 100% là đương nhiên; tập holdout dùng cách nói khác (không dấu, viết tắt, "3 củ") và cho thấy giới hạn thật. Phân tích 6 tình huống trượt có trong [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## API

| Phương thức | Đường dẫn | Việc làm |
|---|---|---|
| POST | `/api/chat` | Gửi `{session_id, message}`, nhận câu trả lời, trang phòng đầu tiên, hồ sơ, trace |
| GET | `/api/results/{session_id}?page=2` | Một trang kết quả, không gọi LLM |
| GET, PATCH | `/api/profile/{session_id}` | Xem hoặc sửa hồ sơ |
| POST | `/api/relax/{session_id}` | Áp dụng gợi ý nới tiêu chí |
| POST | `/api/reset/{session_id}` | Xoá hồ sơ và lịch sử chat |
| GET | `/api/traces`, `/api/metrics` | Trace gần nhất, chỉ số tổng hợp |
| GET | `/api/rooms/{id}`, `/api/campuses`, `/api/health` | Tra cứu |

Gọi thử từng API trên trình duyệt: http://localhost:8000/docs

<details>
<summary>Dùng bộ tool qua MCP</summary>

```bash
python scripts/mcp_client_demo.py                          # client mẫu: liệt kê và gọi tool
npx @modelcontextprotocol/inspector python mcp_server.py   # MCP Inspector (cần Node.js)
```

Claude Desktop: thêm vào `claude_desktop_config.json`, dùng đường dẫn tuyệt đối (macOS: `.venv/bin/python`):

```json
{
  "mcpServers": {
    "cdtt_nhom20_phongtro": {
      "command": "C:/duong-dan/cdtt_nhom20_phongtro/.venv/Scripts/python.exe",
      "args": ["C:/duong-dan/cdtt_nhom20_phongtro/mcp_server.py"]
    }
  }
}
```

</details>

## Cấu trúc thư mục

```
app/            mã nguồn agent: agent.py (điều phối), tools.py, ranking.py, rag.py,
                guardrails.py, observability.py, nlp_vi.py, llm.py, main.py (API)
data/           rooms.json (117 phòng), campuses.json, wards.json, knowledge/ (RAG)
static/         giao diện web (HTML/JS, bản đồ Leaflet)
tests/          unit test
evals/          tập eval, script chấm điểm, báo cáo
scripts/        nhập dữ liệu từ Google Sheet, client MCP mẫu
docs/           kiến trúc, kịch bản demo, hướng dẫn cập nhật dữ liệu
mcp_server.py   MCP server
```

Cập nhật dữ liệu phòng: [`docs/CAP_NHAT_DU_LIEU.md`](docs/CAP_NHAT_DU_LIEU.md). Kịch bản quay demo: [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md).

## Giới hạn

- Dữ liệu thu thập thủ công (11/2026): nhiều tin thiếu giá điện nước hoặc quy định chung chủ; giá có thể đã đổi.
- Toạ độ phần lớn ước lượng theo tuyến phố; khoảng cách tính theo đường chim bay.
- Hồ sơ lưu trong bộ nhớ, mất khi khởi động lại máy chủ.
- Guardrail đầu vào dựa trên mẫu câu, có thể bị vượt qua bằng cách diễn đạt mới.

## Ghi nhận

Ý tưởng giao diện tham khảo dự án AI Rental Copilot (github.com/PromptSmithX/ai-rental-agent); toàn bộ mã nguồn được viết mới. Bản đồ dùng Leaflet (BSD-2) và dữ liệu OpenStreetMap.
