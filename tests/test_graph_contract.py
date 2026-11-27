"""그래프 계약 테스트: llm=None 주입 지원, 임포트 시 모델 미생성, 그래프가 가사를 직접 바꾸지 않음."""
import importlib
import json
import sys

import pytest

from shared import llm as shared_llm
from workflows import studio as supervisor
from genres.catalog import GUIDE_DOCS
from lyrics.provenance import USER, new_line


class Fake:
    def invoke(self, prompt):
        if prompt.startswith("작사 코치"):
            return json.dumps([{"line_id": "L1", "new_text": "주님 손에 안겨"}])
        return "ballad, piano"


def test_import_does_not_build_model(monkeypatch):
    def boom():
        raise AssertionError("임포트 시 모델 생성 금지")
    monkeypatch.setattr(shared_llm, "default_llm", boom)
    importlib.reload(supervisor)  # 재임포트해도 모델을 만들지 않는다


@pytest.mark.parametrize("factory", [supervisor.build_supervisor, supervisor.make_coach_agent,
                                     supervisor.make_suno_agent, supervisor.make_mv_agent])
def test_factories_accept_llm_none_and_inject(factory, monkeypatch):
    made = []
    monkeypatch.setattr(shared_llm, "default_llm", lambda: made.append(1) or Fake())
    factory(llm=None)          # llm=None이면 함수 안에서 모델을 만든다
    assert made == [1]
    made.clear()
    factory(llm=Fake())        # 주입하면 만들지 않는다
    assert made == []


def test_graph_returns_suggestions_without_mutating_lines():
    lines = [new_line("L1", "주님 품에 안겨", USER)]
    st = supervisor.run_request("line_edit", "수정", lines, llm=Fake(), retriever=lambda q, k: GUIDE_DOCS[:k])
    assert st["results"][supervisor.COACH][0].new_text == "주님 손에 안겨"
    assert lines[0].text == "주님 품에 안겨" and st["lines"][0].text == "주님 품에 안겨"
