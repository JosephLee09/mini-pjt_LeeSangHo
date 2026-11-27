"""작사 코치 Q&A 에이전트의 도메인 도구 4개.

| 도구 | 하는 일 |
|---|---|
| retrieve_guides | 작사 가이드 문서 검색(RAG) |
| recommend_melody | 가사 장르 → 어울리는·상반되는 멜로디 장르(장르 가이드 직접 조회) |
| get_song_structure | 곡 구조 프리셋 → 구간 순서·태그 줄 |
| search_mv_tools | 뮤비 제작 도구 검색(교체 가능한 검색 인터페이스, 지금은 고정 더미 결과) |

make_tools()는 질문 하나를 처리할 때마다 새로 만든다. 도구가 찾아 준 근거 문서를 contexts 목록에 모아
API 응답의 contexts와 RAGAS 평가에 그대로 쓴다. 도구 결과는 모델에게 '데이터'로만 넘긴다.
"""
from __future__ import annotations

from langchain_core.tools import tool

from genres.catalog import GUIDE_DOCS, LYRIC_GENRES
from lyrics import structure as sc
from mv.schemas import SearchProvider
from mv.search import DUMMY_LABEL, dummy_search
from qa.knowledge import Retrieve, genre_doc_id

_GENRES = {d.genre: d for d in GUIDE_DOCS}


def make_tools(retrieve: Retrieve, search: SearchProvider | None = None) -> tuple[list, list[dict]]:
    """(도구 목록, contexts) 를 돌려준다. contexts에는 도구가 근거로 쓴 문서가 doc_id 중복 없이 쌓인다."""
    contexts: list[dict] = []

    def keep(docs: list[dict]) -> None:
        seen = {c["doc_id"] for c in contexts}
        contexts.extend(d for d in docs if d["doc_id"] not in seen)

    @tool
    def retrieve_guides(query: str) -> str:
        """작사 가이드 문서(Suno 스타일 태그, 곡 구조, 작사 기초, 저작권·출처 기록, 뮤비 제작, 가사 장르)를 검색한다.
        사실을 말하기 전에 반드시 이 도구로 근거를 찾는다. query에는 찾을 내용을 한국어로 구체적으로 쓴다."""
        docs = retrieve(query, 3)
        keep(docs)
        return "\n\n".join(f"<doc id='{d['doc_id']}'>\n{d['text']}\n</doc>" for d in docs) or "검색 결과 없음"

    @tool
    def recommend_melody(lyric_genre: str) -> str:
        """가사 장르 이름으로 어울리는 멜로디 장르와 상반되는 멜로디 장르를 찾는다.
        가사 장르 목록: 사랑·설렘, 이별·그리움, 위로·힐링, 희망·응원, 청춘·성장, 일상·소소한 행복, 추억·향수,
        자기성찰, 사회·메시지, 축하·파티, CCM(찬양·감사), CCM(묵상·기도)"""
        d = _GENRES.get(lyric_genre.strip())
        if d is None:
            return (f"'{lyric_genre}'은(는) 가사 장르 목록에 없습니다. 목록: {', '.join(LYRIC_GENRES)}. "
                    "목록에 없는 장르는 앱에서 '직접 입력'으로 쓸 수 있습니다.")
        keep([{"doc_id": genre_doc_id(d.genre), "text": d.text}])
        return f"가사 장르 '{d.genre}': 어울리는 멜로디 {', '.join(d.fit)} / 상반되는 멜로디 {', '.join(d.contrast)}"

    @tool
    def get_song_structure(preset: str) -> str:
        """곡 구조 프리셋의 구간 순서와 구간 태그 줄을 알려 준다.
        프리셋: 표준 팝, K-pop형, 짧은 곡, 발라드/서사형. 모르면 '전체'를 넣으면 모든 프리셋을 돌려준다."""
        names = [n for n in sc.PRESETS if n.replace(" ", "") in preset.replace(" ", "")] or list(sc.PRESETS)
        lines = [f"{n}: {sc.short(sc.PRESETS[n])} / 태그: {', '.join(sc.to_tags(sc.PRESETS[n]))}" for n in names]
        lines.append("직접 구성: 앱의 '곡 구조' 단계에서 구간 칩(Intro, Verse, Pre-Chorus, Chorus, Bridge, Outro)을 "
                     "추가하고 순서를 바꿔 원하는 구조를 만들 수 있다.")
        text = "\n".join(lines)
        # 2차 개선: 순서만 주면 'Pre-Chorus 역할' 같은 설명 근거가 없어서, 구조 가이드의 '구간의 역할' 절도 함께 가져온다.
        roles = [d for d in retrieve("곡 구조 구간의 역할 Verse Pre-Chorus Chorus Bridge", 1)]
        keep([{"doc_id": "structure-presets", "text": text}] + roles)
        return text + "".join(f"\n\n<doc id='{d['doc_id']}'>\n{d['text']}\n</doc>" for d in roles)

    @tool
    def search_mv_tools(query: str) -> str:
        """뮤직비디오 제작에 쓸 영상 생성·편집 도구를 검색한다. 결과는 '더미 결과(실제 검색 아님)'임을 답변에 밝힌다."""
        results = (search or dummy_search)(query)
        docs = [{"doc_id": f"mv-tool:{r.tool}", "text": f"{r.tool}: {r.description}"} for r in results]
        keep(docs)
        return f"[{DUMMY_LABEL}]\n" + "\n".join(f"- {d['text']}" for d in docs)

    return [retrieve_guides, recommend_melody, get_song_structure, search_mv_tools], contexts
