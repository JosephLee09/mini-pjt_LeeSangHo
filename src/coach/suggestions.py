"""코치 줄 단위 제안 처리 ('줄 ID + 새 문장' JSON): 검증, 받기, 수락·거절.

에이전트는 제안을 만들어 돌려줄 뿐 가사에 직접 적용하지 않고, 수락·거절은 화면이 이 모듈로 처리한다.
- 제안은 저장된 행 내용(store.current(song_id)) 기준으로 만든다. 화면에서 저장 안 한 편집은 보지 않는다.
- 프롬프트에 행 번호(1행, 2행 …)를 함께 넣어 '2행 개선해줘' 같은 요청을 줄 ID로 연결한다.
- 없는 줄 ID, 구간 태그 줄 대상, 형식 오류는 거부하고 알림 메시지를 돌려준다.
- 수락 시점에 줄 내용이 제안 당시 원래 내용과 다르면 '무효' 처리한다.
"""
from __future__ import annotations

from coach.prompts import propose_prompt
from coach.schemas import ACCEPTED, INVALID, PENDING, REJECTED, Suggestion
from lyrics.provenance import COACH, Line
from lyrics.versions import LyricError, SongStore
from shared.llm_json import load_llm_json

__all__ = ["ACCEPTED", "INVALID", "PENDING", "REJECTED", "Suggestion", "accept", "parse_suggestions", "propose",
           "reject"]


def parse_suggestions(raw: str, lines: list[Line]) -> tuple[list[Suggestion], list[str]]:
    """LLM 응답 JSON([{"line_id","new_text"}...])을 검증한다. (정상 제안, 알림 메시지) 반환.

    LLM 출력은 데이터로만 취급한다: 형식에 맞는 필드만 읽고 그 외 내용은 무시한다.
    """
    try:
        data = load_llm_json(raw)
    except (TypeError, ValueError):
        return [], ["코치 응답 형식이 올바르지 않아 거부했습니다."]
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return [], ["코치 응답 형식이 올바르지 않아 거부했습니다."]
    by_id = {l.id: l for l in lines}
    ok: list[Suggestion] = []
    notes: list[str] = []
    for item in data:
        lid = item.get("line_id") if isinstance(item, dict) else None
        new = item.get("new_text") if isinstance(item, dict) else None
        if not isinstance(lid, str) or not isinstance(new, str) or not new.strip():
            notes.append("형식이 틀린 제안을 거부했습니다.")
        elif lid not in by_id:
            notes.append(f"없는 줄 ID({lid})를 대상으로 한 제안을 거부했습니다.")
        elif by_id[lid].is_tag:
            notes.append(f"구간 태그 줄({lid})은 수정을 제안할 수 없어 거부했습니다.")
        else:
            ok.append(Suggestion(lid, by_id[lid].text, new))
    return ok, notes


def propose(lines: list[Line], request: str, llm=None) -> tuple[list[Suggestion], list[str]]:
    """저장된 행(lines) 기준으로 코치(llm)에게 줄 단위 제안을 받는다. llm은 주입한다."""
    reply = llm.invoke(propose_prompt(lines, request))
    return parse_suggestions(getattr(reply, "content", reply), lines)


def accept(s: Suggestion, store: SongStore, song_id: int) -> tuple[bool, str]:
    """제안을 수락한다. 해당 줄 ID에만 적용하고 그 행의 버전을 남긴다. (성공 여부, 알림 메시지)."""
    if s.status != PENDING:
        return False, f"이미 {s.status} 처리된 제안입니다."
    target = next((l for l in store.current(song_id) if l.id == s.line_id), None)
    if target is None or target.is_tag or target.text != s.original:
        s.status = INVALID
        return False, "줄 내용이 이미 바뀌어 제안을 무효 처리했습니다."
    try:
        store.save_line(song_id, s.line_id, s.new_text, COACH, "제안 수락")
    except LyricError as e:
        return False, str(e)
    s.status = ACCEPTED
    return True, "제안을 적용했습니다."


def reject(s: Suggestion) -> None:
    """제안을 거절한다(가사는 바뀌지 않는다)."""
    if s.status == PENDING:
        s.status = REJECTED
