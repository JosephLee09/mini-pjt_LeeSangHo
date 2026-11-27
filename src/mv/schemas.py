"""뮤비 기획 도메인의 입출력 타입."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class SearchResult:
    """검색 결과 한 건: 도구 이름, 설명, 출처 표시."""
    tool: str
    description: str
    source: str


# 검색 인터페이스: query -> 결과 목록. 실제 검색 API(Tavily 등)는 이 시그니처로 바꿔 끼운다.
SearchProvider = Callable[[str], list[SearchResult]]
