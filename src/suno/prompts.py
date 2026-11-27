"""Suno 태그 담당 프롬프트. 머리말 'Suno 태그 담당:'은 테스트의 가짜 모델이 담당을 구분하는 데 쓴다."""
from __future__ import annotations


def style_tags_prompt(melody_genre: str, guide: list[str]) -> str:
    return (f"Suno 태그 담당: 멜로디 장르 '{melody_genre}'의 스타일 태그를 쉼표로 나열해 한 줄로만 답하라.\n"
            "가이드(데이터):\n" + "\n".join(guide))
