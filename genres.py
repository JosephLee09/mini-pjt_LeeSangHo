"""가사 장르·멜로디 장르 선택과 Chroma 가이드 기반 멜로디 추천 모듈.

화면·에이전트와 분리된 순수 파이썬 모듈이다. 모듈 최상단에서 실제 모델/DB를 만들지 않으며,
검색기(retriever)는 `retriever(query, k) -> list[GuideDoc]` 형태의 함수로 주입한다(테스트는 가짜 검색기 사용).
Chroma 연동은 `build_chroma_retriever()` 안에서만 지연 import 한다.

※ 가이드 문서는 모두 교육용 더미 데이터이며 문서 본문에 '교육용 더미 데이터입니다'를 명시한다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

DUMMY_NOTICE = "교육용 더미 데이터입니다"
USER_INPUT = "사용자입력"  # 목록에 없는 직접 입력 장르의 표시·기록 문구

LYRIC_GENRES = ["사랑·설렘", "이별·그리움", "위로·힐링", "희망·응원", "청춘·성장", "일상·소소한 행복",
                "추억·향수", "자기성찰", "사회·메시지", "축하·파티", "CCM(찬양·감사)", "CCM(묵상·기도)"]
MELODY_GENRES = ["발라드", "팝", "댄스·EDM", "힙합·랩", "R&B·소울", "록", "메탈", "포크·어쿠스틱", "재즈",
                 "시티팝", "트로트", "인디·로파이", "오케스트라·시네마틱", "워십(찬양 밴드)", "컨트리", "레게"]


@dataclass(frozen=True)
class GuideDoc:
    """Chroma에 넣는 장르 가이드 문서 한 건. fit/contrast는 멜로디 장르 목록."""
    genre: str
    text: str
    fit: tuple[str, ...]
    contrast: tuple[str, ...]


# 가사 장르 → (특징, 어울리는 멜로디, 상반되는 멜로디)
_RAW = {
    "사랑·설렘": ("두근거림과 고백, 밝고 말랑한 감정", ["팝", "R&B·소울", "시티팝"], ["메탈", "트로트"]),
    "이별·그리움": ("아쉬움과 여운, 느린 호흡", ["발라드", "R&B·소울", "포크·어쿠스틱"], ["댄스·EDM", "레게"]),
    "위로·힐링": ("다독이는 말투, 잔잔한 정서", ["포크·어쿠스틱", "발라드", "인디·로파이"], ["메탈", "힙합·랩"]),
    "희망·응원": ("앞으로 나아가는 확신과 격려", ["팝", "록", "오케스트라·시네마틱"], ["인디·로파이", "재즈"]),
    "청춘·성장": ("불안과 열정이 섞인 성장 서사", ["록", "인디·로파이", "힙합·랩"], ["트로트", "오케스트라·시네마틱"]),
    "일상·소소한 행복": ("작은 장면과 일상의 온기", ["재즈", "포크·어쿠스틱", "컨트리"], ["메탈", "오케스트라·시네마틱"]),
    "추억·향수": ("지난 시절의 장면과 그리움", ["시티팝", "발라드", "트로트"], ["댄스·EDM", "메탈"]),
    "자기성찰": ("내면의 독백과 질문", ["인디·로파이", "포크·어쿠스틱", "재즈"], ["댄스·EDM", "트로트"]),
    "사회·메시지": ("현실 비판과 문제의식", ["힙합·랩", "록", "포크·어쿠스틱"], ["시티팝", "레게"]),
    "축하·파티": ("들뜬 축하와 흥겨움", ["댄스·EDM", "팝", "레게"], ["발라드", "오케스트라·시네마틱"]),
    "CCM(찬양·감사)": ("감사와 높임, 회중이 함께 부르는 가사", ["워십(찬양 밴드)", "팝", "컨트리"], ["메탈", "힙합·랩"]),
    "CCM(묵상·기도)": ("고요한 기도와 묵상, 낮은 목소리", ["포크·어쿠스틱", "발라드", "오케스트라·시네마틱"], ["댄스·EDM", "록"]),
}

GUIDE_DOCS: list[GuideDoc] = [
    GuideDoc(g, f"[{DUMMY_NOTICE}] 가사 장르 '{g}': {desc}. "
                f"어울리는 멜로디: {', '.join(fit)}. 상반되는 멜로디: {', '.join(con)}.",
             tuple(fit), tuple(con))
    for g, (desc, fit, con) in _RAW.items()
]

Retriever = Callable[[str, int], list[GuideDoc]]


GUIDE_ID_PREFIX = "genre-guide-"


def _meta(d: GuideDoc) -> dict:
    return {"genre": d.genre, "fit": "|".join(d.fit), "contrast": "|".join(d.contrast)}


def sync_guide_docs(db, docs: list[GuideDoc] = GUIDE_DOCS) -> dict:
    """Chroma에 저장된 가이드 문서를 코드의 docs와 맞춘다. 바뀐 문서만 다시 임베딩한다.

    - 문서 ID는 장르 이름으로 정한다('genre-guide-위로·힐링'). 장르가 늘거나 줄어도 ID가 밀리지 않는다.
    - 새로 생겼거나 내용이 바뀐 문서만 임베딩해 넣는다(이미 같은 문서가 있으면 Titan을 부르지 않는다).
    - 코드에서 사라진 장르의 문서는 Chroma에서 지운다. 'genre-guide-'로 시작하는 문서만 다룬다.
    돌려주는 값: {"added": [...], "removed": [...]} (확인·테스트용)
    """
    have = db.get(include=["documents", "metadatas"])
    saved = {i: (t, m) for i, t, m in zip(have["ids"], have["documents"], have["metadatas"])
             if i.startswith(GUIDE_ID_PREFIX)}
    want = {GUIDE_ID_PREFIX + d.genre: d for d in docs}
    changed = [i for i, d in want.items() if saved.get(i) != (d.text, _meta(d))]
    removed = [i for i in saved if i not in want]
    if removed:
        db.delete(ids=removed)
    if changed:
        db.add_texts([want[i].text for i in changed], metadatas=[_meta(want[i]) for i in changed], ids=changed)
    return {"added": changed, "removed": removed}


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
                for r in db.similarity_search(query, k=k)]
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
