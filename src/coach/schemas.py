"""작사 코치 도메인의 입출력 타입: 줄 단위 제안과 상태."""
from __future__ import annotations

from dataclasses import dataclass

PENDING, ACCEPTED, REJECTED, INVALID = "대기", "수락", "거절", "무효"


@dataclass
class Suggestion:
    """코치의 줄 단위 제안. 제안 당시 원래 내용을 함께 저장해 수락 시점에 바뀌었으면 무효 처리한다."""
    line_id: str
    original: str   # 제안 당시 원래 내용
    new_text: str
    status: str = PENDING
