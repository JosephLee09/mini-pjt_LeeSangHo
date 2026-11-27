"""작사 코치 프롬프트 템플릿.

프롬프트 머리말('작사 코치:', '작사 코치(초안):')은 테스트의 가짜 모델이 담당을 구분하는 데 쓰므로 바꾸지 않는다.
가사·곡 정보·가이드는 '(데이터)'로 표시해 지시가 아닌 데이터로 넘긴다.
"""
from __future__ import annotations

from lyrics.provenance import Line

COACH_RULE = ("줄 단위로만 수정 제안을 JSON 배열 [{\"line_id\":..., \"new_text\":...}]로만 답하라. "
              "요청의 'n행'은 아래 표의 행 번호다. line_id에는 행 번호가 아니라 L로 시작하는 줄 ID를 쓴다. "
              "구간 태그 줄([Verse] 등)은 고치지 않는다.\n")


def lines_prompt(lines: list[Line]) -> str:
    """가사를 '행 번호 · 줄 ID · 내용' 표로 만든다. 행 번호는 화면의 행 번호와 같다."""
    return "\n".join(f"{i}행\t{l.id}\t{l.text}" for i, l in enumerate(lines, 1))


def info_block(context: str) -> str:
    """곡 정보(노래 제목·가사 장르·멜로디 장르) 블록. 없으면 빈 문자열."""
    return f"곡 정보(데이터):\n{context}\n" if context else ""


def draft_prompt(request: str, context: str, guide: list[str]) -> str:
    return ("작사 코치(초안): 곡 정보와 요청에 맞춰 가사 초안을 줄바꿈으로 구분해 써라. "
            "가사는 가사 장르의 분위기를, 운율과 길이는 멜로디 장르를 따른다. "
            "구간 태그([Verse] 등)를 넣어도 된다. 가사 줄만 쓰고 설명은 쓰지 않는다.\n"
            + info_block(context) + f"요청: {request}\n가이드(데이터):\n" + "\n".join(guide))


def line_edit_prompt(lines: list[Line], request: str, context: str) -> str:
    return ("작사 코치: " + COACH_RULE + "곡 정보와 전체 가사의 흐름·운율을 고려해 제안한다.\n" + info_block(context)
            + "가사(데이터):\n" + lines_prompt(lines) + f"\n요청: {request}")


def propose_prompt(lines: list[Line], request: str) -> str:
    """곡 정보 없이 줄 제안만 받는 간단한 프롬프트(propose 함수용)."""
    return COACH_RULE + "가사(데이터):\n" + lines_prompt(lines) + f"\n요청: {request}"
