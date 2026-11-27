"""Suno 스타일 입력란 태그 만들기. 결과는 쉼표로 나열한 한 줄 문자열이다."""
from __future__ import annotations

from shared.llm import text_of
from suno.prompts import style_tags_prompt


def make_style_tags(model, melody_genre: str, guide: list[str] | None = None) -> str:
    """멜로디 장르와 가이드로 스타일 태그를 만든다. 줄바꿈·빈 항목을 정리해 'a, b, c' 형태로 돌려준다."""
    out = text_of(model.invoke(style_tags_prompt(melody_genre, guide or [])))
    return ", ".join(t.strip() for t in out.replace("\n", ",").split(",") if t.strip())
