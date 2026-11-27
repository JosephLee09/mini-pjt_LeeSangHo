"""가사 장르·멜로디 장르 선택과 Chroma 가이드 기반 멜로디 추천 모듈.

화면·에이전트와 분리된 순수 파이썬 모듈이다. 모듈 최상단에서 실제 모델/DB를 만들지 않으며,
검색기(retriever)는 `retriever(query, k) -> list[GuideDoc]` 형태의 함수로 주입한다(테스트는 가짜 검색기 사용).
Chroma 연동은 `build_chroma_retriever()` 안에서만 지연 import 한다.

※ 가이드 문서는 모두 교육용 더미 데이터이며 문서 본문에 '교육용 더미 데이터입니다'를 명시한다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

DUMMY_NOTICE = "교육용 더미 데이터입니다"
USER_INPUT = "사용자입력"  # 목록에 없는 직접 입력 장르의 표시·기록 문구

# 장르 목록과 가이드는 data/genre_guides.json 한 곳에서 관리한다(장르 추가·삭제는 이 파일만 고치면 됨).
GENRE_FILE = Path(__file__).resolve().parent.parent / "data" / "genre_guides.json"
_DATA = json.loads(GENRE_FILE.read_text(encoding="utf-8"))
MELODY_GENRES: list[str] = _DATA["melody_genres"]
LYRIC_GENRES: list[str] = list(_DATA["lyric_genres"])


@dataclass(frozen=True)
class GuideDoc:
    """Chroma에 넣는 장르 가이드 문서 한 건. fit/contrast는 멜로디 장르 목록."""
    genre: str
    text: str
    fit: tuple[str, ...]
    contrast: tuple[str, ...]


GUIDE_DOCS: list[GuideDoc] = [
    GuideDoc(g, f"[{DUMMY_NOTICE}] 가사 장르 '{g}': {d['desc']}. "
                f"어울리는 멜로디: {', '.join(d['fit'])}. 상반되는 멜로디: {', '.join(d['contrast'])}.",
             tuple(d["fit"]), tuple(d["contrast"]))
    for g, d in _DATA["lyric_genres"].items()
]

Retriever = Callable[[str, int], list[GuideDoc]]


GUIDE_ID_PREFIX = "genre-guide-"


def _meta(d: GuideDoc) -> dict:
    # kind: 같은 컬렉션(sds_policies)에 작사 가이드 문서(kind=guide)도 함께 있어서 종류로 구분한다.
    return {"kind": "genre", "genre": d.genre, "fit": "|".join(d.fit), "contrast": "|".join(d.contrast)}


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


def sync_guide_docs(db, docs: list[GuideDoc] = GUIDE_DOCS) -> dict:
    """장르 가이드를 Chroma와 맞춘다. 문서 ID는 장르 이름('genre-guide-위로·힐링')이라 장르가 늘거나 줄어도 밀리지 않는다."""
    return sync_docs(db, {GUIDE_ID_PREFIX + d.genre: (d.text, _meta(d)) for d in docs}, GUIDE_ID_PREFIX)


def build_chroma_retriever(embeddings=None, persist_directory: str = "./chroma_db",
                           docs: list[GuideDoc] = GUIDE_DOCS) -> Retriever:
    """Chroma(collection 'sds_policies')의 가이드 문서를 코드와 맞추고 검색 함수를 돌려준다. 함수 안에서만 모델/DB를 만든다."""
    from langchain_chroma import Chroma
    if embeddings is None:
        from langchain_aws import BedrockEmbeddings
        embeddings = BedrockEmbeddings(model_id="amazon.titan-embed-text-v2:0", region_name="us-east-1")
    db = Chroma(collection_name="sds_policies", embedding_function=embeddings, persist_directory=persist_directory)
    sync_guide_docs(db, docs)

    def retrieve(query: str, k: int = 1) -> list[GuideDoc]:
        return [GuideDoc(r.metadata["genre"], r.page_content,
                         tuple(r.metadata["fit"].split("|")), tuple(r.metadata["contrast"].split("|")))
                for r in db.similarity_search(query, k=k, filter={"kind": "genre"})]
    return retrieve


def select_genre(name: str, options: list[str]) -> dict:
    """장르 선택값. 목록에 없으면 직접 입력으로 보고 '사용자입력'을 표시한다."""
    name = name.strip()
    if not name:
        raise ValueError("장르 이름이 비어 있습니다")
    custom = name not in options
    return {"name": name, "user_input": custom, "label": f"{name} ({USER_INPUT})" if custom else name}


def select_lyric_genre(name: str) -> dict:
    return select_genre(name, LYRIC_GENRES)


def select_melody_genre(name: str) -> dict:
    return select_genre(name, MELODY_GENRES)


def recommend_melody(lyric_genre: str, retriever: Retriever) -> dict:
    """가사 장르로 가이드를 검색해 어울리는/상반되는 멜로디 장르를 추천한다. 검색 결과는 데이터로만 쓴다."""
    docs = retriever(f"가사 장르 {lyric_genre}", 1)
    # 목록 밖 값은 버려 가이드 문서 속 문장이 추천에 섞이지 못하게 한다
    keep = lambda xs: [m for m in xs if m in MELODY_GENRES]
    fit = keep(docs[0].fit) if docs else []
    contrast = [m for m in keep(docs[0].contrast) if m not in fit] if docs else []
    return {"lyric_genre": select_lyric_genre(lyric_genre), "fit": fit, "contrast": contrast,
            "guide": docs[0].text if docs else ""}
