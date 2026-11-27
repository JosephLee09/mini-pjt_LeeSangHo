"""장르 가이드 Chroma 동기화와 검색기(화면의 멜로디 추천, 초안·Suno 태그 근거).

- 문서 ID는 장르 이름('genre-guide-위로·힐링')이라 장르가 늘거나 줄어도 밀리지 않는다.
- 같은 컬렉션(sds_policies)에 작사 가이드 문서(kind=guide)도 있어 kind=genre로만 검색한다.
- 모델·DB는 build_chroma_retriever() 안에서만 만든다.
"""
from __future__ import annotations

from genres.catalog import GUIDE_DOCS
from genres.schemas import GuideDoc, Retriever
from shared.vectorstore import PERSIST_DIR, open_chroma, sync_docs

GUIDE_ID_PREFIX = "genre-guide-"


def _meta(d: GuideDoc) -> dict:
    return {"kind": "genre", "genre": d.genre, "fit": "|".join(d.fit), "contrast": "|".join(d.contrast)}


def sync_guide_docs(db, docs: list[GuideDoc] = GUIDE_DOCS) -> dict:
    """장르 가이드를 Chroma와 맞춘다(바뀐 문서만 다시 임베딩, 사라진 장르는 삭제)."""
    return sync_docs(db, {GUIDE_ID_PREFIX + d.genre: (d.text, _meta(d)) for d in docs}, GUIDE_ID_PREFIX)


def build_chroma_retriever(embeddings=None, persist_directory: str = PERSIST_DIR,
                           docs: list[GuideDoc] = GUIDE_DOCS) -> Retriever:
    """가이드 문서를 Chroma와 맞추고 장르 가이드 검색 함수를 돌려준다."""
    db = open_chroma(embeddings, persist_directory)
    sync_guide_docs(db, docs)

    def retrieve(query: str, k: int = 1) -> list[GuideDoc]:
        return [GuideDoc(r.metadata["genre"], r.page_content,
                         tuple(r.metadata["fit"].split("|")), tuple(r.metadata["contrast"].split("|")))
                for r in db.similarity_search(query, k=k, filter={"kind": "genre"})]
    return retrieve
