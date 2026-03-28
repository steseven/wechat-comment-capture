"""
mitmproxy addon bootstrap for the wechat-comment-capture skill.

Uses importlib to load the legacy addon as a proper Python module,
avoiding exec/compile which chokes on BOM and mojibake characters.
Before importing, monkey-patches the path constants so the legacy
module writes to the correct output directories.
"""

import importlib.util
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR / "scripts"))

from skill_paths import CONFIG_PATH, LOG_DIR, LOG_FILE, OUTPUT_DIR, SIGNAL_FILE  # type: ignore

LEGACY_ADDON = SCRIPT_DIR / "_mitm_comment_capture_legacy.py"
if not LEGACY_ADDON.exists():
    raise RuntimeError("Missing _mitm_comment_capture_legacy.py")

# importlib 会让 Python 解释器自己处理编码（包括 BOM 和 coding 声明），
# 比 exec(compile(read_text())) 稳健得多。
spec = importlib.util.spec_from_file_location("_mitm_comment_capture_legacy", str(LEGACY_ADDON))
legacy_mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = legacy_mod
spec.loader.exec_module(legacy_mod)

# 覆盖路径常量为 skill_paths 提供的正确路径
legacy_mod.OUTPUT_DIR = OUTPUT_DIR
legacy_mod.LOG_DIR = LOG_DIR
legacy_mod.LOG_FILE = LOG_FILE
legacy_mod.CONFIG_PATH = CONFIG_PATH
legacy_mod.SIGNAL_FILE = SIGNAL_FILE

# 确保目录存在
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

addons = legacy_mod.addons
