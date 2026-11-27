"""RAG 파이프라인: data/의 작사 가이드 문서를 Chroma에 넣고 질문에 맞는 근거 문서를 찾는다.

- 문서: data/guides/*.md를 '## ' 절 단위로 나눈 조각(kind=guide) + 가사 장르 가이드 12개(kind=genre, genres.py)
- 벡터DB: Chroma(persist_directory='./chroma_db', collection_name='sds_policies'), 임베딩: Titan v2
- 문서를 바꾸면 바뀐 조각만 다시 임베딩한다(genres.sync_docs). 앱과 같은 컬렉션을 쓰므로 kind로 구분한다.
- 검색: 벡터(의미) + BM25(글자 2-gram, 정확한 표현) 하이브리드를 RRF로 재순위한다(2차 개선).
- 모델·DB는 build_retriever() 안에서만 만든다(모듈 최상단 생성 금지). 임베딩은 embeddings 인자로 주입할 수 있다.

검색 결과는 {"doc_id", "text"} 사전 목록이다(API 응답 contexts 형식과 같음).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

import genres

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
GUIDE_DIR = DATA_DIR / "guides"
DOC_PREFIX = "doc-"

Retrieve = Callable[[str, int], list[dict]]


def load_chunks(guide_dir: Path = GUIDE_DIR) -> dict[str, tuple[str, dict]]:
    """가이드 문서를 '## ' 절 단위 조각으로 나눈다. {doc_id: (본문, 메타데이터)}.

    조각 본문 앞에 '[문서 제목 > 절 제목]'을 붙여, 조각만 봐도 어떤 문서의 어느 부분인지 알 수 있게 한다.
    doc_id는 '파일이름#절번호'라 절을 고친 조각만 다시 임베딩된다.
    """
    out: dict[str, tuple[str, dict]] = {}
    for path in sorted(guide_dir.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        title = re.search(r"(?m)^# (.+)$", raw).group(1).strip()
        for n, sec in enumerate(re.split(r"(?m)^## ", raw)[1:], 1):
            head, _, body = sec.partition("\n")
            doc_id = f"{DOC_PREFIX}{path.stem}#{n}"
            out[doc_id] = (f"[{title} > {head.strip()}]\n{body.strip()}",
                           {"kind": "guide", "source": path.name, "section": head.strip()})
    return out


def genre_doc_id(genre: str) -> str:
    return genres.GUIDE_ID_PREFIX + genre


def tokenize(text: str) -> list[str]:
    """BM25용 토큰: 단어 + 단어 안의 글자 2-gram. 한국어 조사가 붙어도('태그는', '태그를') 겹치는 부분이 맞는다."""
    out = []
    for w in re.findall(r"\w+", text.lower()):
        out.append(w)
        out += [w[i:i + 2] for i in range(len(w) - 1)]
    return out


def rrf(rankings: list[list[str]], k: int = 60) -> list[str]:
    """Reciprocal Rank Fusion: 여러 순위 목록을 1/(k+순위) 합으로 합친다. 점수 척도가 다른 검색을 섞을 때 쓴다."""
    score: dict[str, float] = {}
    for ranking in rankings:
        for r, doc_id in enumerate(ranking, 1):
            score[doc_id] = score.get(doc_id, 0.0) + 1.0 / (k + r)
    return sorted(score, key=lambda d: -score[d])


def hybrid(vector_ids: list[str], corpus: dict[str, str], query: str, pool: int = 8) -> list[str]:
    """벡터 검색 순위와 BM25 순위를 RRF로 합친 doc_id 순위. corpus: {doc_id: 본문}."""
    from rank_bm25 import BM25Okapi
    ids = list(corpus)
    bm25 = BM25Okapi([tokenize(corpus[i]) for i in ids])
    scores = bm25.get_scores(tokenize(query))
    bm25_ids = [ids[i] for i in sorted(range(len(ids)), key=lambda i: -scores[i])[:pool] if scores[i] > 0]
    return rrf([vector_ids, bm25_ids])


def build_retriever(embeddings=None, persist_directory: str = "./chroma_db") -> Retrieve:
    """Chroma를 열고 가이드 조각·장르 가이드를 동기화한 뒤 검색 함수를 돌려준다."""
    from langchain_chroma import Chroma
    if embeddings is None:
        from langchain_aws import BedrockEmbeddings
        embeddings = BedrockEmbeddings(model_id="amazon.titan-embed-text-v2:0", region_name="us-east-1")
    db = Chroma(collection_name="sds_policies", embedding_function=embeddings, persist_directory=persist_directory)
    genres.sync_guide_docs(db)
    genres.sync_docs(db, load_chunks(), DOC_PREFIX)
    have = db.get(include=["documents"])  # BM25용 말뭉치(가이드 조각 + 장르 가이드)
    corpus = {i: t for i, t in zip(have["ids"], have["documents"])
              if i.startswith((DOC_PREFIX, genres.GUIDE_ID_PREFIX))}

    def retrieve(query: str, k: int = 3) -> list[dict]:
        # v0.2 하이브리드: 벡터 상위 8 + BM25 상위 8 → RRF로 합쳐 상위 k(1차: 벡터만 k=3, 정답 절이 3위로 밀린 사례)
        vector_ids = [d.id for d in db.similarity_search(query, k=8)]
        return [{"doc_id": i, "text": corpus[i]} for i in hybrid(vector_ids, corpus, query)[:k] if i in corpus]
    return retrieve
