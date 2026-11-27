"""프로젝트 경로. src/ 아래 어느 폴더에서 불러도 같은 data/를 가리킨다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # MiniPjt/
DATA_DIR = ROOT / "data"
