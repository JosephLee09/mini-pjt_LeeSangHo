"""작사 스튜디오 워크플로: LangGraph Supervisor 멀티 에이전트(화면 앱이 쓴다).

Supervisor가 요청 종류에 따라 담당(작사 코치 / Suno 태그 담당 / 뮤비 기획 담당)에게 일을 맡긴다.
각 담당 노드는 해당 도메인의 실행 함수(coach.agent, suno.tags, mv.planning·search)를 부를 뿐이고,
프롬프트·스키마는 각 도메인 폴더에 있다. 이 파일은 상태·라우팅·위임 기록만 맡는다.

- 초안·줄 수정 요청 → 작사 코치 (결과: 초안 줄 목록 / 검증된 Suggestion 목록)
- 스타일 태그 요청 → Suno 태그 담당 (결과: 쉼표로 나열한 태그 문자열)
- 장면·프롬프트·도구 추천 요청 → 뮤비 기획 담당 (결과: 장면 목록, 도구 추천은 요약 dict)
- 장면 이미지 요청(cover) → 뮤비 기획 담당 (결과: 노래 제목이 들어간 SVG 문자열, 실패 시 빈 문자열)
- 내보내기 요청 → 작사 코치 → Suno 태그 담당 → 뮤비 기획 담당 순서

그래프는 제안을 상태에 담아 돌려줄 뿐 가사에 적용하지 않는다(수락·거절은 화면 몫).
모듈 최상단에서 실제 모델을 만들지 않고, 모델은 llm=None 인자로 주입한다(없으면 shared.llm.default_llm()).
검색 결과와 LLM 출력은 데이터로만 다루며 라우팅에 쓰지 않는다(라우팅은 요청 종류로만 결정).
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from coach.agent import suggest_lines, write_draft
from genres.schemas import Retriever
from lyrics.provenance import Line
from mv.planning import make_cover, make_scenes
from mv.search import recommend_mv_tools
from shared import llm as shared_llm
from suno.tags import make_style_tags

COACH, SUNO, MV = "작사 코치", "Suno 태그 담당", "뮤비 기획 담당"

# 요청 종류 → 맡길 담당 순서
ROUTES: dict[str, list[str]] = {
    "draft": [COACH], "line_edit": [COACH],
    "style_tags": [SUNO],
    "scenes": [MV], "prompts": [MV], "tool_recommend": [MV], "cover": [MV],
    "export": [COACH, SUNO, MV],
}


class State(TypedDict, total=False):
    kind: str
    request: str
    lines: list[Line]
    melody_genre: str
    context: str              # 곡 정보(노래 제목·가사 장르·멜로디 장르). 코치가 초안·제안 때 참고한다
    plan: list[str]
    delegations: list[dict]   # 위임 기록: 요청 종류, 담당, 순서, 결과 형식
    results: dict[str, Any]   # 담당 이름 → 결과
    notes: list[str]          # 거부된 제안 등 화면에 알릴 메시지


def _record(state: State, agent: str, fmt: str) -> list[dict]:
    return state["delegations"] + [{"kind": state["kind"], "agent": agent,
                                    "order": len(state["delegations"]) + 1, "format": fmt}]


def _lyrics(state: State) -> str:
    return "\n".join(l.text for l in state.get("lines", []) if not l.is_tag)


def make_coach_agent(llm=None, retriever: Retriever | None = None):
    """작사 코치 노드. 초안 요청이면 장르 가이드를 찾아 초안 줄 목록을, 그 밖에는 줄 제안을 돌려준다."""
    model = llm or shared_llm.default_llm()

    def coach(state: State) -> dict:
        if state["kind"] == "draft":
            query = f"가사 장르 작성법 {state.get('context') or state['request']}"
            guide = [d.text for d in retriever(query, 1)] if retriever else []
            draft = write_draft(model, state["request"], state.get("context", ""), guide)
            return {"results": {**state["results"], COACH: draft},
                    "delegations": _record(state, COACH, "초안 줄 목록")}
        sugg, notes = suggest_lines(model, state.get("lines", []), state["request"], state.get("context", ""))
        return {"results": {**state["results"], COACH: sugg}, "notes": state["notes"] + notes,
                "delegations": _record(state, COACH, "줄 제안 JSON")}
    return coach


def make_suno_agent(llm=None, retriever: Retriever | None = None):
    """Suno 태그 담당 노드: 멜로디 장르 가이드를 찾아 스타일 태그를 만든다."""
    model = llm or shared_llm.default_llm()

    def suno(state: State) -> dict:
        genre = state.get("melody_genre", "")
        guide = [d.text for d in retriever(f"Suno 스타일 태그 {genre}", 2)] if retriever else []
        tags = make_style_tags(model, genre, guide)
        return {"results": {**state["results"], SUNO: tags}, "delegations": _record(state, SUNO, "쉼표 태그 문자열")}
    return suno


def make_mv_agent(llm=None, search=None):
    """뮤비 기획 담당 노드: 도구 추천 / 장면 이미지 / 장면 목록."""
    model = llm or shared_llm.default_llm()

    def mv(state: State) -> dict:
        res = dict(state["results"])
        if state["kind"] == "tool_recommend":
            res[MV], fmt = recommend_mv_tools(state["request"], llm=model, search=search), "도구 추천 요약"
        elif state["kind"] == "cover":
            res[MV], fmt = make_cover(model, state["request"], _lyrics(state), state.get("context", "")), "장면 이미지 SVG"
        else:
            res[MV], fmt = make_scenes(model, _lyrics(state)), "장면 목록"
        return {"results": res, "delegations": _record(state, MV, fmt)}
    return mv


def build_supervisor(llm=None, retriever: Retriever | None = None, search=None):
    """Supervisor 그래프를 컴파일해 돌려준다. llm/retriever/search는 주입 가능(테스트는 가짜)."""
    model = llm or shared_llm.default_llm()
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
                melody_genre: str = "", llm=None, retriever: Retriever | None = None, search=None,
                context: str = "") -> State:
    """요청 한 건을 Supervisor에 맡기고 최종 상태(위임 기록·결과·알림)를 돌려준다."""
    graph = build_supervisor(llm, retriever, search)
    return graph.invoke({"kind": kind, "request": request, "lines": lines or [], "melody_genre": melody_genre,
                         "context": context})
