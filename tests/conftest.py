import sys
from pathlib import Path

# MiniPjt 루트를 import 경로에 추가해 provenance 등 모듈을 불러온다.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
