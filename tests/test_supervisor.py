"""Supervisor 위임 테스트: 가짜 모델만 사용하고 실제 LLM API는 호출하지 않는다."""
import json

import pytest

from genres import GUIDE_DOCS
from provenance import USER, new_line
from supervisor import COACH, MV, SUNO, run_request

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
                                        ("scenes", MV), ("prompts", MV), ("tool_recommend", MV)])
def test_single_delegation(kind, agent):
    st = run(kind)
    assert [d["agent"] for d in st["delegations"]] == [agent]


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
