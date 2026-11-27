"""Supervisor 위임 테스트: 가짜 모델만 사용하고 실제 LLM API는 호출하지 않는다."""
import json

import pytest

from genres.catalog import GUIDE_DOCS
from lyrics.provenance import USER, new_line
from workflows.studio import COACH, MV, SUNO, run_request

LINES = [new_line("L1", "주님 품에 안겨", USER), new_line("L2", "[Verse]", USER)]


class FakeLLM:
    """프롬프트 머리말로 담당을 구분해 고정 응답을 돌려주는 가짜 모델."""
    def __init__(self):
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        if prompt.startswith("작사 코치"):
            return json.dumps([{"line_id": "L1", "new_text": "주님 손에 안겨"}])
        if prompt.startswith("Suno 태그 담당"):
            return "ballad,  warm piano\n soft vocal"
        if prompt.startswith("뮤비 기획 담당"):
            return json.dumps([{"scene": "새벽 들판", "prompt": "dawn field, cinematic"}])
        return "도구 추천 요약"


def run(kind, **kw):
    return run_request(kind, "요청", LINES, "발라드", llm=FakeLLM(), retriever=lambda q, k: GUIDE_DOCS[:k], **kw)


@pytest.mark.parametrize("kind,agent", [("draft", COACH), ("line_edit", COACH), ("style_tags", SUNO),
                                        ("scenes", MV), ("prompts", MV), ("tool_recommend", MV),
                                        ("cover", MV)])
def test_single_delegation(kind, agent):
    st = run(kind)
    assert [d["agent"] for d in st["delegations"]] == [agent]


def test_cover_svg_has_title_and_unsafe_svg_dropped():
    """장면 이미지: 응답 앞뒤 설명은 버리고 SVG만, 제목이 없으면 덧붙이고, 스크립트·외부 링크가 있으면 버린다."""
    from mv.planning import clean_svg

    class Cover(FakeLLM):
        def invoke(self, p):
            self.prompts.append(p)
            return '그림입니다\n<svg viewBox="0 0 1024 576"><rect width="1024" height="576"/></svg>\n끝'
    llm = Cover()
    st = run_request("cover", "새벽 기도", LINES, llm=llm, context="노래 제목: 새벽 기도")
    svg = st["results"][MV]
    assert svg.startswith("<svg") and svg.endswith("</svg>") and "새벽 기도" in svg and "그림입니다" not in svg
    assert st["delegations"][0]["format"] == "장면 이미지 SVG" and "주님 품에 안겨" in llm.prompts[0]
    assert clean_svg('<svg><text>A &amp; B</text></svg>', "A & B").count("A &amp; B") == 1  # 이미 있으면 안 덧붙임
    assert clean_svg('<svg><defs><linearGradient id="g"/></defs><use href="#g"/></svg>', "t")  # 내부 참조는 허용
    for bad in ('<svg><script>x</script></svg>', '<svg onload="x"></svg>',
                '<svg><image href="http://evil/x.png"/></svg>', "SVG 없음"):
        assert clean_svg(bad, "t") == ""


def test_export_order_and_formats():
    st = run("export")
    assert [d["agent"] for d in st["delegations"]] == [COACH, SUNO, MV]
    assert [d["order"] for d in st["delegations"]] == [1, 2, 3]
    r = st["results"]
    assert r[COACH][0].line_id == "L1" and r[COACH][0].new_text == "주님 손에 안겨"
    assert r[SUNO] == "ballad, warm piano, soft vocal"
    assert r[MV] == [{"scene": "새벽 들판", "prompt": "dawn field, cinematic"}]
    assert LINES[0].text == "주님 품에 안겨"  # 그래프는 가사에 적용하지 않는다


def test_draft_goes_through_coach_with_guide():
    """초안 요청도 Supervisor → 작사 코치로 가고, 장르 가이드를 데이터로 넣어 줄 목록을 돌려준다."""
    class Draft(FakeLLM):
        def invoke(self, p):
            self.prompts.append(p)
            return "[Verse]\n주님 품에 안겨\n\n감사의 노래"
    llm = Draft()
    st = run_request("draft", "가사 장르 'CCM(찬양·감사)'", llm=llm, retriever=lambda q, k: GUIDE_DOCS[:k])
    assert st["results"][COACH] == ["[Verse]", "주님 품에 안겨", "감사의 노래"]
    assert st["delegations"][0]["format"] == "초안 줄 목록"
    assert llm.prompts[0].startswith("작사 코치(초안)") and GUIDE_DOCS[0].text in llm.prompts[0]


def test_bad_coach_output_rejected_and_unknown_kind():
    class Bad(FakeLLM):
        def invoke(self, p):
            return json.dumps([{"line_id": "L2", "new_text": "x"}, {"line_id": "ZZ", "new_text": "y"}])
    st = run_request("line_edit", "r", LINES, llm=Bad())
    assert st["results"][COACH] == [] and len(st["notes"]) == 2
    with pytest.raises(ValueError):
        run("nope")


def test_tool_recommend_labels_dummy():
    assert "더미 결과(실제 검색 아님)" in run("tool_recommend")["results"][MV]["label"]


def test_coach_sees_song_context_and_all_lines():
    """행 하나만 고쳐 달라고 해도 코치 프롬프트에는 곡 정보와 전체 가사가 들어간다."""
    llm = FakeLLM()
    ctx = "노래 제목: 새벽 기도\n가사 장르: CCM(묵상·기도)\n멜로디 장르: 발라드"
    run_request("line_edit", "1행(L1)만 고쳐라: 따뜻하게", LINES, llm=llm, context=ctx)
    run_request("draft", "주제: 감사", melody_genre="발라드", llm=llm, context=ctx)
    edit, draft = llm.prompts
    assert ctx in edit and "1행\tL1\t주님 품에 안겨" in edit and "2행\tL2\t[Verse]" in edit
    assert ctx in draft and draft.startswith("작사 코치(초안)")
