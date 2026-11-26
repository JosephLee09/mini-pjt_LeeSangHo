"""코치 줄 단위 제안 모듈 ('줄 ID + 새 문장' JSON).

화면·에이전트와 분리된 순수 파이썬 모듈이다. 에이전트는 제안을 만들어 돌려줄 뿐
가사에 직접 적용하지 않고, 수락·거절은 화면이 이 모듈로 처리한다.
- 제안은 마지막으로 저장된 버전(store.latest()) 기준으로 만든다.
- 없는 줄 ID, 구간 태그 줄 대상, 형식 오류는 거부하고 알림 메시지를 돌려준다.
- 수락 시점에 줄 내용이 제안 당시 원래 내용과 다르면 '무효' 처리한다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from provenance import COACH, Line, edit_line
from versions import LyricError, VersionStore

PENDING, ACCEPTED, REJECTED, INVALID = "대기", "수락", "거절", "무효"


@dataclass
class Suggestion:
    line_id: str
    original: str   # 제안 당시 원래 내용
    new_text: str
    status: str = PENDING


def parse_suggestions(raw: str, lines: list[Line]) -> tuple[list[Suggestion], list[str]]:
    """LLM 응답 JSON([{"line_id","new_text"}...])을 검증한다. (정상 제안, 알림 메시지) 반환.

    LLM 출력은 데이터로만 취급한다: 형식에 맞는 필드만 읽고 그 외 내용은 무시한다.
    """
    try:
        data = json.loads(raw)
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


def propose(store: VersionStore, request: str, llm=None) -> tuple[list[Suggestion], list[str]]:
    """마지막 저장 버전을 기준으로 코치(llm)에게 줄 단위 제안을 받는다. llm은 주입한다."""
    lines = store.latest()
    prompt = ("줄 단위로만 수정 제안을 JSON 배열 [{\"line_id\":..., \"new_text\":...}]로 답하세요.\n"
              "가사(데이터):\n" + "\n".join(f"{l.id}\t{l.text}" for l in lines) + f"\n요청: {request}")
    reply = llm.invoke(prompt)
    return parse_suggestions(getattr(reply, "content", reply), lines)


def accept(s: Suggestion, store: VersionStore) -> tuple[bool, str]:
    """제안을 수락한다. 해당 줄 ID에만 적용하고 버전을 저장한다. (성공 여부, 알림 메시지)."""
    if s.status != PENDING:
        return False, f"이미 {s.status} 처리된 제안입니다."
    lines = store.latest()
    target = next((l for l in lines if l.id == s.line_id), None)
    if target is None or target.is_tag or target.text != s.original:
        s.status = INVALID
        return False, "줄 내용이 이미 바뀌어 제안을 무효 처리했습니다."
    after = [edit_line(l, s.new_text, COACH) if l.id == s.line_id else l for l in lines]
    try:
        store.save(lines, after, COACH, "제안 수락", [s.line_id])
    except LyricError as e:
        return False, str(e)
    s.status = ACCEPTED
    return True, "제안을 적용했습니다."


def reject(s: Suggestion) -> None:
    """제안을 거절한다(가사는 바뀌지 않는다)."""
    if s.status == PENDING:
        s.status = REJECTED
