"""pytest 共享配置：把 src 加入导入路径，并定位仓库目录。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

EXAMPLES = ROOT / "examples" / "sites"
REPLAY = ROOT / "examples" / "replay"

PROFILE_A01 = EXAMPLES / "site-a01-standard.yaml"
PROFILE_B02 = EXAMPLES / "site-b02-cross-border.yaml"
PROFILE_C03 = EXAMPLES / "site-c03-lightweight.yaml"
EXPECTED_STANDARD = REPLAY / "expected-standard.txt"
EXPECTED_CROSS_BORDER = REPLAY / "expected-cross-border.txt"
EXPECTED_LIGHTWEIGHT = REPLAY / "expected-lightweight.txt"
