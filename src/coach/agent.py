"""작사 코치 실행 로직: 초안 쓰기, 줄 단위 제안 받기. 모델은 인자로 받는다(만들지 않음)."""
from __future__ import annotations

from coach.prompts import draft_prompt, line_edit_prompt
from coach.schemas import Suggestion
from coach.suggestions import parse_suggestions
from lyrics.provenance import Line
from shared.llm import text_of


def write_draft(model, request: str, context: str = "", guide: list[str] | None = None) -> list[str]:
    """곡 정보·요청·가이드로 가사 초안을 쓰고 줄 목록을 돌려준다(가사에 적용은 화면 몫)."""
    out = text_of(model.invoke(draft_prompt(request, context, guide or [])))
    # 모델이 붙이는 Markdown 제목(#)·코드 블록 표시(```)는 가사가 아니므로 뺀다.
    return [t.strip() for t in out.splitlines() if t.strip() and not t.strip().startswith(("#", "```"))]


def suggest_lines(model, lines: list[Line], request: str, context: str = "") -> tuple[list[Suggestion], list[str]]:
    """곡 정보와 전체 가사를 보고 줄 단위 제안을 받는다. (정상 제안, 거부 알림)."""
    return parse_suggestions(text_of(model.invoke(line_edit_prompt(lines, request, context))), lines)
