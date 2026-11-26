"""두 모드 '입력 → 초안 → 수정 → 내보내기' 흐름 테스트: 가짜 모델만 사용한다."""
import json

import pytest

from genres import GUIDE_DOCS
from provenance import COACH, USER, new_line
from quality import score_quality
from suggestions import accept, propose
from supervisor import MV, SUNO, run_request
from versions import VersionStore
from export import build_export, to_json, to_markdown


class FakeLLM:
    def __init__(self, quality=None):
        self.quality = quality

    def invoke(self, prompt):
        if prompt.startswith("가사 채점자"):
            if isinstance(self.quality, Exception):
                raise self.quality
            return self.quality or json.dumps({"rhyme": 80, "theme": 90})
        if prompt.startswith("Suno 태그 담당"):
            return "ballad, warm piano"
        if prompt.startswith("뮤비 기획 담당"):
            return json.dumps([{"scene": "들판", "prompt": "field"}])
        return json.dumps([{"line_id": "L1", "new_text": "주님 손에 안겨"}])


def flow(tmp_path, mode, quality=None):
    store, llm = VersionStore(str(tmp_path / "c.sqlite")), FakeLLM(quality)
    # 입력 → 초안: AI 모드는 코치가 쓴 줄, 직접 모드는 사용자가 쓴 줄
    actor = COACH if mode == "ai" else USER
    draft = [new_line("L1", "주님 품에 안겨", actor), new_line("L2", "[Verse]", actor)]
    store.save([], draft, actor, "초안", ["L1", "L2"])
    # 수정: 코치 제안 수락
    sugg, notes = propose(store, "다듬어줘", llm)
    assert accept(sugg[0], store)[0] and not notes
    lines = store.latest()
    assert lines[0].text == "주님 손에 안겨"
    # 내보내기: Supervisor 위임
    st = run_request("export", "내보내기", lines, "발라드", llm=llm, retriever=lambda q, k: GUIDE_DOCS[:k])
    data = build_export(lines, mode, st["results"][SUNO], st["results"][MV], store.history())
    q = score_quality(lines, "감사", llm)
    return data, q


@pytest.mark.parametrize("mode", ["ai", "direct"])
def test_full_flow(tmp_path, mode):
    data, q = flow(tmp_path, mode)
    assert "[Verse]" in data["suno_lyrics"] and data["suno_style_tags"] == "ballad, warm piano"
    assert data["mv_scenes"] and len(data["version_history"]) == 2
    assert "주님 손에 안겨" in to_markdown(data) and json.loads(to_json(data))
    assert q == {"score": {"rhyme": 80, "theme": 90}, "reference_only": True}


@pytest.mark.parametrize("bad", [RuntimeError("down"), "형식 아님"])
def test_quality_failure_does_not_change_result(tmp_path, bad):
    data, q = flow(tmp_path, "direct", bad)
    assert q["score"] is None and q["reference_only"]
    assert data["suno_lyrics"] and data["mv_scenes"]  # 내보내기는 그대로 성공
