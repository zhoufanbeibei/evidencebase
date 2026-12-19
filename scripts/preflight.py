import os
import sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(".env")
if sys.version_info[:2] != (3, 11):
    sys.exit("Activate Python 3.11")
for name in ("DASHSCOPE_API_KEY", "QWEN_BASE_URL", "QWEN_CHAT_MODEL", "QWEN_EMBEDDING_MODEL"):
    if not os.getenv(name):
        sys.exit(f"Missing {name} in environment or .env")
for path in ("data/chunks/initial.jsonl", "data/evidencebase_milvus.db"):
    if not Path(path).exists():
        sys.exit(f"Missing {path}. Run bootstrap_data.py and sync first.")
print("Local configuration ready")
