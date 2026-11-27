"""뮤비 도구 검색(교체 가능한 검색 인터페이스)과 추천 요약.

실제 웹 검색 API(Tavily 등)는 연동하지 않는다. `SearchProvider` 뒤에 고정 결과를 두어 나중에 실제 검색으로 바꿔 끼운다.
모델은 `llm=None` 인자로 주입하며, 없으면 함수 안에서 만든다(shared.llm).

※ 더미 결과는 모두 교육용 더미 데이터이며 각 결과에 '교육용 더미 데이터입니다'를 명시한다.
"""
from __future__ import annotations

from mv.prompts import tool_recommend_prompt
from mv.schemas import SearchProvider, SearchResult
from shared import llm as shared_llm

DUMMY_NOTICE = "교육용 더미 데이터입니다"
DUMMY_LABEL = "더미 결과(실제 검색 아님)"  # 화면에 반드시 표시하는 문구

# 실제로 많이 쓰이는 영상 생성·편집 도구 정보를 고정해 둔 것이다(2026년 중반 기준 공개 정보 요약).
# shortcut: 실시간 검색이 아니라 기능·가격이 바뀌어도 반영되지 않음, 검색 API를 연동하면 이 목록 대신 실제 결과를 쓴다.
_DUMMY = [
    ("Google Veo (Flow)", "글·이미지로 고화질 영상 클립을 만들고 효과음·대사 같은 소리까지 함께 생성. "
                          "Flow에서 장면을 이어 붙여 짧은 영상으로 구성"),
    ("Runway", "글·이미지로 영상 생성, 같은 인물·장소를 여러 장면에서 일관되게 유지하는 기능과 "
               "영상 편집(배경 지우기, 확장 등)을 한곳에서 제공"),
    ("Kling AI", "사실적인 사람 움직임과 카메라 무빙에 강한 영상 생성. 시작·끝 장면 이미지를 지정해 연결 가능"),
    ("Luma Dream Machine", "부드러운 카메라 움직임의 시네마틱 클립 생성, 이미지 한 장으로 장면을 움직이게 만들기"),
    ("OpenAI Sora", "글로 소리까지 포함된 짧은 영상 생성, 장면 스타일 지정과 리믹스 기능"),
    ("CapCut", "생성한 클립을 컷 편집하고 가사 자막·전환 효과·음악 박자 맞추기를 하는 편집 도구"),
]


def dummy_search(query: str) -> list[SearchResult]:
    """고정 더미 결과를 돌려준다(query와 무관). 모든 결과에 교육용 더미 문구를 명시한다."""
    return [SearchResult(t, f"{d} [{DUMMY_NOTICE}]", DUMMY_LABEL) for t, d in _DUMMY]


def recommend_mv_tools(query: str, llm=None, search: SearchProvider | None = None) -> dict:
    """검색 → LLM 요약 추천. LLM 출력과 검색 결과는 문자열 데이터로만 담고 흐름을 바꾸지 않는다."""
    results = (search or dummy_search)(query)
    llm = llm or shared_llm.default_llm()
    summary = shared_llm.text_of(llm.invoke(tool_recommend_prompt(query, results)))
    return {"summary": summary, "label": DUMMY_LABEL, "is_dummy": search is None,
            "sources": [r.tool for r in results]}
