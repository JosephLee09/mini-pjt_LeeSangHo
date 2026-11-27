"""표준 API (산출물 규약 §3-2): POST /query

요청: {"question": "사용자 질의"}
응답: {"answer": "근거 기반 응답", "contexts": [{"doc_id", "text"}], "trace": [{"step", "input", "output", ...}]}

실행(프로젝트 루트에서): uvicorn api:app --app-dir src --port 8000
모델·검색기는 첫 요청 때 한 번 만들어 재사용한다(모듈을 불러오기만 해서는 실제 모델을 만들지 않음).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

import agent

app = FastAPI(title="작사 코치 Q&A", version="1.0")


class Query(BaseModel):
    # 신뢰 경계: 빈 질문과 지나치게 긴 질문은 막는다(422 응답)
    question: str = Field(min_length=1, max_length=2000)


class Context(BaseModel):
    doc_id: str
    text: str


class QueryResult(BaseModel):
    answer: str
    contexts: list[Context]
    trace: list[dict[str, Any]]


@lru_cache(maxsize=1)
def _deps():
    """(모델, 검색기). .env의 AWS 키를 읽고 한 번만 만든다."""
    try:
        from dotenv import find_dotenv, load_dotenv
        load_dotenv(find_dotenv(usecwd=True))
    except ImportError:
        pass
    from retriever import build_retriever
    return agent._default_llm(), build_retriever()


@app.post("/query", response_model=QueryResult)
def query(q: Query) -> dict:
    llm, retrieve = _deps()
    return agent.answer(q.question, llm=llm, retrieve=retrieve)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
