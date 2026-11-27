"""진입점: 표준 API (산출물 규약 §3-2) POST /query → qa 도메인의 Q&A 에이전트.

요청: {"question": "사용자 질의"}
응답: {"answer": "근거 기반 응답", "contexts": [{"doc_id", "text"}], "trace": [{"step", "input", "output", ...}]}

실행(프로젝트 루트에서): uvicorn api:app --app-dir src --port 8000
모델·검색기는 첫 요청 때 한 번 만들어 재사용한다(모듈을 불러오기만 해서는 실제 모델을 만들지 않음).
"""
from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI

from qa import agent
from qa.schemas import Query, QueryResult
from shared import llm as shared_llm

app = FastAPI(title="작사 코치 Q&A", version="1.0")


@lru_cache(maxsize=1)
def _deps():
    """(모델, 검색기). .env의 AWS 키를 읽고 한 번만 만든다."""
    shared_llm.load_env()
    from qa.knowledge import build_retriever
    return shared_llm.default_llm(), build_retriever()


@app.post("/query", response_model=QueryResult)
def query(q: Query) -> dict:
    llm, retrieve = _deps()
    return agent.answer(q.question, llm=llm, retrieve=retrieve)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
