"""가사 장르·멜로디 장르 목록과 가이드, 장르 선택·멜로디 추천.

장르 목록과 가이드는 data/genre_guides.json 한 곳에서 관리한다(장르 추가·삭제는 이 파일만 고치면 됨).
추천은 주입받은 검색기(retriever)로 가이드를 찾아 하며, 검색 결과는 데이터로만 쓴다.

※ 가이드 문서는 모두 교육용 더미 데이터이며 문서 본문에 '교육용 더미 데이터입니다'를 명시한다.
"""
from __future__ import annotations

import json

from genres.schemas import GuideDoc, Retriever
from shared.paths import DATA_DIR

DUMMY_NOTICE = "교육용 더미 데이터입니다"
USER_INPUT = "사용자입력"  # 목록에 없는 직접 입력 장르의 표시·기록 문구

GENRE_FILE = DATA_DIR / "genre_guides.json"
_DATA = json.loads(GENRE_FILE.read_text(encoding="utf-8"))
MELODY_GENRES: list[str] = _DATA["melody_genres"]
LYRIC_GENRES: list[str] = list(_DATA["lyric_genres"])

GUIDE_DOCS: list[GuideDoc] = [
    GuideDoc(g, f"[{DUMMY_NOTICE}] 가사 장르 '{g}': {d['desc']}. "
                f"어울리는 멜로디: {', '.join(d['fit'])}. 상반되는 멜로디: {', '.join(d['contrast'])}.",
             tuple(d["fit"]), tuple(d["contrast"]))
    for g, d in _DATA["lyric_genres"].items()
]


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
    keep = lambda xs: [m for m in xs if m in MELODY_GENRES]  # noqa: E731
    fit = keep(docs[0].fit) if docs else []
    contrast = [m for m in keep(docs[0].contrast) if m not in fit] if docs else []
    return {"lyric_genre": select_lyric_genre(lyric_genre), "fit": fit, "contrast": contrast,
            "guide": docs[0].text if docs else ""}
