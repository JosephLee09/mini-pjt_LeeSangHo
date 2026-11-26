"""LangGraph Supervisor 멀티 에이전트.

Supervisor가 요청 종류에 따라 담당(작사 코치 / Suno 태그 담당 / 뮤비 기획 담당)에게 일을 맡긴다.
- 초안·줄 수정 요청 → 작사 코치 (결과: 줄 제안 JSON 문자열 검증 후 Suggestion 목록)
- 스타일 태그 요청 → Suno 태그 담당 (결과: 쉼표로 나열한 태그 문자열)
- 장면·프롬프트·도구 추천 요청 → 뮤비 기획 담당 (결과: 장면 목록, 도구 추천은 요약 dict)
- 내보내기 요청 → 작사 코치 → Suno 태그 담당 → 뮤비 기획 담당 순서

그래프는 제안을 상태에 담아 돌려줄 뿐 가사에 적용하지 않는다(수락·거절은 화면 몫).
모듈 최상단에서 실제 모델을 만들지 않고, 모델은 llm=None 인자로 주입한다.
검색 결과와 LLM 출력은 데이터로만 다루며 라우팅에 쓰지 않는다(라우팅은 요청 종류로만 결정).
"""
from __future__ import annotations

import json
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from genres import MELODY_GENRES, Retriever
from provenance import Line
from search import _default_llm, recommend_mv_tools
from suggestions import parse_suggestions

COACH, SUNO, MV = "작사 코치", "Suno 태그 담당", "뮤비 기획 담당"

# 요청 종류 → 맡길 담당 순서
ROUTES: dict[str, list[str]] = {
    "draft": [COACH], "line_edit": [COACH],
    "style_tags": [SUNO],
    "scenes": [MV], "prompts": [MV], "tool_recommend": [MV],
    "export": [COACH, SUNO, MV],
}


class State(TypedDict, total=False):
    kind: str
    request: str
    lines: list[Line]
    melody_genre: str
    plan: list[str]
    delegations: list[dict]   # 위임 기록: 요청 종류, 담당, 순서, 결과 형식
    results: dict[str, Any]   # 담당 이름 → 결과
    notes: list[str]          # 거부된 제안 등 화면에 알릴 메시지


def _text(out) -> str:
    return str(getattr(out, "content", out))


def _record(state: State, agent: str, fmt: str) -> list[dict]:
    return state["delegations"] + [{"kind": state["kind"], "agent": agent,
                                    "order": len(state["delegations"]) + 1, "format": fmt}]


def make_coach_agent(llm=None, retriever: Retriever | None = None):
    """작사 코치 노드를 만든다. 모델은 호출 시점에만 만들고 llm=None으로 주입 가능하다.

    - 초안 요청(draft): Chroma 가사 장르 가이드를 검색해 초안을 쓰고, 결과는 줄 문자열 목록이다.
      가사에 적용(버전 저장)하는 일은 화면 몫이다.
    - 줄 수정 요청(line_edit, export): 줄 제안 JSON을 검증해 Suggestion 목록으로 돌려준다.
    """
    model = llm or _default_llm()

    def coach(state: State) -> dict:
        if state["kind"] == "draft":
            guide = [d.text for d in retriever(f"가사 장르 작성법 {state['request']}", 1)] if retriever else []
            out = _text(model.invoke("작사 코치(초안): 다음 요청으로 가사 초안을 줄바꿈으로 구분해 써라. "
                                     "구간 태그([Verse] 등)를 넣어도 된다.\n"
                                     f"요청: {state['request']}\n가이드(데이터):\n" + "\n".join(guide)))
            draft = [t.strip() for t in out.splitlines() if t.strip()]
            return {"results": {**state["results"], COACH: draft},
                    "delegations": _record(state, COACH, "초안 줄 목록")}
        lines = state.get("lines", [])
        prompt = ("작사 코치: 줄 단위로만 JSON 배열 [{\"line_id\":..., \"new_text\":...}]로 답하라.\n"
                  "가사(데이터):\n" + "\n".join(f"{l.id}\t{l.text}" for l in lines) + f"\n요청: {state['request']}")
        sugg, notes = parse_suggestions(_text(model.invoke(prompt)), lines)
        return {"results": {**state["results"], COACH: sugg}, "notes": state["notes"] + notes,
                "delegations": _record(state, COACH, "줄 제안 JSON")}
    return coach


def make_suno_agent(llm=None, retriever: Retriever | None = None):
    """Suno 태그 담당 노드를 만든다(llm=None 주입 가능)."""
    model = llm or _default_llm()

    def suno(state: State) -> dict:
        genre = state.get("melody_genre", "")
        guide = [d.text for d in retriever(f"Suno 스타일 태그 {genre}", 2)] if retriever else []
        prompt = (f"Suno 태그 담당: 멜로디 장르 '{genre}'의 스타일 태그를 쉼표로 나열해 한 줄로만 답하라.\n"
                  "가이드(데이터):\n" + "\n".join(guide))
        tags = ", ".join(t.strip() for t in _text(model.invoke(prompt)).replace("\n", ",").split(",") if t.strip())
        return {"results": {**state["results"], SUNO: tags}, "delegations": _record(state, SUNO, "쉼표 태그 문자열")}
    return suno


def make_mv_agent(llm=None, search=None):
    """뮤비 기획 담당 노드를 만든다(llm=None 주입 가능)."""
    model = llm or _default_llm()

    def mv(state: State) -> dict:
        res = dict(state["results"])
        if state["kind"] == "tool_recommend":
            res[MV] = recommend_mv_tools(state["request"], llm=model, search=search)
            fmt = "도구 추천 요약"
        else:
            lyrics = "\n".join(l.text for l in state.get("lines", []) if not l.is_tag)
            out = _text(model.invoke("뮤비 기획 담당: 장면 목록을 JSON 배열 [{\"scene\":..., \"prompt\":...}]로 답하라.\n"
                                     f"가사(데이터):\n{lyrics}"))
            try:
                scenes = [s for s in json.loads(out) if isinstance(s, dict) and "scene" in s and "prompt" in s]
            except (TypeError, ValueError):
                scenes = []
            res[MV] = scenes
            fmt = "장면 목록"
        return {"results": res, "delegations": _record(state, MV, fmt)}
    return mv


def build_supervisor(llm=None, retriever: Retriever | None = None, search=None):
    """Supervisor 그래프를 컴파일해 돌려준다. llm/retriever/search는 주입 가능(테스트는 가짜)."""
    model = llm or _default_llm()
    coach = make_coach_agent(model, retriever)
    suno = make_suno_agent(model, retriever)
    mv = make_mv_agent(model, search)

    def supervisor(state: State) -> dict:
        # 요청 종류로만 라우팅한다. 알 수 없는 종류는 오류로 거부한다.
        if "plan" not in state:
            if state["kind"] not in ROUTES:
                raise ValueError(f"알 수 없는 요청 종류: {state['kind']}")
            return {"plan": list(ROUTES[state["kind"]]), "delegations": [], "results": {}, "notes": []}
        return {}

    def route(state: State) -> str:
        done = len(state["delegations"])
        return state["plan"][done] if done < len(state["plan"]) else END

    g = StateGraph(State)
    g.add_node("supervisor", supervisor)
    for name, fn in ((COACH, coach), (SUNO, suno), (MV, mv)):
        g.add_node(name, fn)
        g.add_edge(name, "supervisor")
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", route, [COACH, SUNO, MV, END])
    return g.compile()


def run_request(kind: str, request: str = "", lines: list[Line] | None = None,
                melody_genre: str = "", llm=None, retriever: Retriever | None = None, search=None) -> State:
    """요청 한 건을 Supervisor에 맡기고 최종 상태(위임 기록·결과·알림)를 돌려준다."""
    graph = build_supervisor(llm, retriever, search)
    return graph.invoke({"kind": kind, "request": request, "lines": lines or [], "melody_genre": melody_genre})
