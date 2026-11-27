import os
import sys
from pathlib import Path

# Test luôn chạy ở chế độ quy tắc, không gọi API thật; nhánh LLM được kiểm tra bằng LLM giả lập
os.environ["AGENT_MODE"] = "rule"
os.environ["LLM_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
