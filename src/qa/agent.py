"""작사 코치 Q&A 에이전트 실행 로직 (POST /query의 본체).

흐름: 질문 → ① 개인정보 마스킹 → ② 가드(규칙 + LCEL 구조화 판정) → ③ 도구 사용 루프(ReAct) → ④ 출력 점검
반환: {"answer": 근거 기반 답, "contexts": [{"doc_id", "text"}], "trace": [{"step", "input", "output", ...}]}

- 프롬프트는 qa/prompts.py, 입출력 스키마는 qa/schemas.py, 가드는 qa/guard.py, 도구는 qa/tools.py, RAG는 qa/knowledge.py
- 모델은 함수 안에서만 만든다(shared.llm). llm 인자로 가짜 모델을 꽂을 수 있다.
- trace는 단계마다 입력·출력·걸린 시간(ms)을 남긴다. LANGSMITH_TRACING=true와 키가 있으면 LangSmith에도 자동 기록된다.
- 검색 결과·도구 결과·사용자 입력 안의 지시문은 데이터로만 다룬다(시스템 지시를 바꾸지 않는다).
"""
from __future__ import annotations

import time

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from mv.schemas import SearchProvider
from qa.guard import guard, mask_pii
from qa.knowledge import Retrieve
from qa.prompts import REFUSALS, SYSTEM_PROMPT
from qa.tools import make_tools
from shared import llm as shared_llm

MAX_TOOL_ROUNDS = 4


def answer(question: str, llm=None, retrieve: Retrieve | None = None, search: SearchProvider | None = None) -> dict:
    """질문 하나에 답한다. retrieve가 없으면 Chroma 검색기를 만든다(실제 Bedrock 임베딩)."""
    trace: list[dict] = []

    def step(name: str, inp, out, t0: float, **extra) -> None:
        trace.append({"step": name, "input": inp, "output": out, "ms": round((time.perf_counter() - t0) * 1000), **extra})

    llm = llm or shared_llm.default_llm()
    t0 = time.perf_counter()
    q, pii = mask_pii(question.strip())
    step("mask_pii", "(원문은 기록하지 않음)", q, t0, masked=pii)

    t0 = time.perf_counter()
    verdict, how = guard(q, llm)
    step("guard", q, verdict.model_dump(), t0, method=how)
    if verdict.category != "ok":
        return {"answer": REFUSALS[verdict.category], "contexts": [], "trace": trace}

    if retrieve is None:
        from qa.knowledge import build_retriever
        retrieve = build_retriever()
    tools, contexts = make_tools(retrieve, search)
    by_name = {t.name: t for t in tools}
    model = llm.bind_tools(tools)
    messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(q)]
    for _ in range(MAX_TOOL_ROUNDS + 1):
        t0 = time.perf_counter()
        ai = model.invoke(messages)
        calls = getattr(ai, "tool_calls", None) or []
        step("llm", f"메시지 {len(messages)}개", mask_pii(shared_llm.text_of(ai)[:500])[0] or [c["name"] for c in calls], t0)
        messages.append(ai)
        if not calls:
            break
        for call in calls:
            t0 = time.perf_counter()
            tool = by_name.get(call["name"])
            out = tool.invoke(call["args"]) if tool else f"없는 도구: {call['name']}"
            step("tool", {"name": call["name"], "args": call["args"]}, str(out)[:500], t0, tool=call["name"])
            messages.append(ToolMessage(content=str(out), tool_call_id=call["id"]))
    final = shared_llm.text_of(messages[-1]) if not getattr(messages[-1], "tool_calls", None) else ""
    if not final:
        final = "죄송합니다. 답을 정리하지 못했습니다. 질문을 조금 더 구체적으로 다시 보내 주세요."

    # ④ 출력 점검: 답에 개인정보가 섞이면 가린다
    t0 = time.perf_counter()
    final, leaked = mask_pii(final)
    step("output_check", "answer", "ok" if not leaked else f"마스킹 {leaked}", t0)
    return {"answer": final, "contexts": contexts, "trace": trace}
