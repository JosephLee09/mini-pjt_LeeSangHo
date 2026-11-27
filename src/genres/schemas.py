"""장르 도메인의 입출력 타입."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class GuideDoc:
    """Chroma에 넣는 장르 가이드 문서 한 건. fit/contrast는 멜로디 장르 목록."""
    genre: str
    text: str
    fit: tuple[str, ...]
    contrast: tuple[str, ...]


# 장르 가이드 검색기: (질의, 개수) -> 가이드 문서 목록. 테스트는 가짜 함수를 넣는다.
Retriever = Callable[[str, int], list[GuideDoc]]
