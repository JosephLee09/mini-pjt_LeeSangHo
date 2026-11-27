"""벡터DB 공통 설정(고정 스택): Chroma, persist_directory='./chroma_db', collection_name='sds_policies'.

장르 가이드(genres)와 작사 가이드 문서(qa)가 같은 컬렉션을 쓰고, 메타데이터 kind와 문서 ID 접두사로 구분한다.
"""
from __future__ import annotations

from shared import llm as shared_llm

PERSIST_DIR = "./chroma_db"
COLLECTION = "sds_policies"


def open_chroma(embeddings=None, persist_directory: str = PERSIST_DIR):
    """Chroma 컬렉션을 연다. embeddings가 없으면 Titan v2를 만든다(함수 안에서만 생성)."""
    from langchain_chroma import Chroma
    return Chroma(collection_name=COLLECTION, embedding_function=embeddings or shared_llm.default_embeddings(),
                  persist_directory=persist_directory)


def sync_docs(db, want: dict[str, tuple[str, dict]], prefix: str) -> dict:
    """Chroma에서 ID가 prefix로 시작하는 문서를 want({id: (본문, 메타데이터)})와 맞춘다. 바뀐 문서만 다시 임베딩한다.

    - 새로 생겼거나 본문·메타데이터가 바뀐 문서만 임베딩해 넣는다(같은 문서는 Titan을 부르지 않는다).
    - want에 없는 문서는 지운다. prefix로 시작하지 않는 다른 문서는 건드리지 않는다.
    돌려주는 값: {"added": [...], "removed": [...]} (확인·테스트용)
    """
    have = db.get(include=["documents", "metadatas"])
    saved = {i: (t, m) for i, t, m in zip(have["ids"], have["documents"], have["metadatas"]) if i.startswith(prefix)}
    changed = [i for i, v in want.items() if saved.get(i) != v]
    removed = [i for i in saved if i not in want]
    if removed:
        db.delete(ids=removed)
    if changed:
        db.add_texts([want[i][0] for i in changed], metadatas=[want[i][1] for i in changed], ids=changed)
    return {"added": changed, "removed": removed}
