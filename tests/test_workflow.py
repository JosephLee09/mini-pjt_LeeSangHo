"""두 모드 '입력 → 초안 → 수정 → 내보내기' 흐름 테스트: 가짜 모델만 사용한다."""
import json

import pytest

from genres.catalog import GUIDE_DOCS
from lyrics.provenance import COACH, USER
from export.quality import score_quality
from coach.suggestions import accept, propose
from workflows.studio import MV, SUNO, run_request
from lyrics.versions import SongStore
from export.builder import build_export, to_json, to_markdown


class FakeLLM:
    def __init__(self, quality=None):
        self.quality = quality

    def invoke(self, prompt):
        if prompt.startswith("가사 채점자"):
            if isinstance(self.quality, Exception):
                raise self.quality
            return self.quality or json.dumps({"rhyme": 80, "theme": 90, "reason": "각운이 살아 있다"})
        if prompt.startswith("Suno 태그 담당"):
            return "ballad, warm piano"
        if prompt.startswith("뮤비 기획 담당"):
            return json.dumps([{"scene": "들판", "prompt": "field"}])
        return json.dumps([{"line_id": "L1", "new_text": "주님 손에 안겨"}])


def flow(tmp_path, mode, quality=None):
    store, llm = SongStore(str(tmp_path / "c.sqlite")), FakeLLM(quality)
    song = store.create_song("감사의 노래")
    # 입력 → 초안: AI 모드는 코치가 쓴 줄(AI 초안), 직접 모드는 사용자가 쓴 줄
    if mode == "ai":
        store.replace_lines(song, ["주님 품에 안겨", "[Verse]"], COACH, "AI 초안")
    else:
        for t in ["주님 품에 안겨", "[Verse]"]:
            store.add_line(song, t, USER)
    store.commit_song(song, USER)
    # 수정: 코치 제안 수락(행 버전) → 전체저장(노래 버전)
    sugg, notes = propose(store.current(song), "1행 다듬어줘", llm)
    assert accept(sugg[0], store, song)[0] and not notes
    store.commit_song(song, USER)
    lines = store.current(song)
    assert lines[0].text == "주님 손에 안겨"
    # 내보내기: Supervisor 위임
    st = run_request("export", "내보내기", lines, "발라드", llm=llm, retriever=lambda q, k: GUIDE_DOCS[:k])
    data = build_export("감사의 노래", lines, mode, st["results"][SUNO], st["results"][MV], store.song_history(song))
    q = score_quality(lines, "감사", llm)
    return data, q


@pytest.mark.parametrize("mode", ["ai", "direct"])
def test_full_flow(tmp_path, mode):
    data, q = flow(tmp_path, mode)
    assert "[Verse]" in data["suno_lyrics"] and data["suno_style_tags"] == "ballad, warm piano"
    assert data["mv_scenes"] and len(data["version_history"]) == 2
    assert data["version_history"][1]["changes"][0]["after"] == "주님 손에 안겨"
    assert "주님 손에 안겨" in to_markdown(data) and json.loads(to_json(data))
    assert q == {"score": {"rhyme": 80, "theme": 90}, "reason": "각운이 살아 있다", "reference_only": True}


@pytest.mark.parametrize("bad", [RuntimeError("down"), "형식 아님"])
def test_quality_failure_does_not_change_result(tmp_path, bad):
    data, q = flow(tmp_path, "direct", bad)
    assert q["score"] is None and q["reference_only"]
    assert data["suno_lyrics"] and data["mv_scenes"]  # 내보내기는 그대로 성공


def test_quality_reason_optional_and_criteria_in_prompt():
    """근거가 빠진 응답도 점수는 쓰고, 화면에 보이는 채점 기준이 프롬프트에도 그대로 들어간다."""
    from lyrics.provenance import new_line
    from export.quality import QUALITY_CRITERIA

    class Spy:
        def invoke(self, p):
            self.p = p
            return '```json\n{"rhyme": 70, "theme": 60}\n```\n설명'
    llm = Spy()
    q = score_quality([new_line("L1", "가나다", USER)], "", llm)
    assert q["score"] == {"rhyme": 70, "theme": 60} and q["reason"] == ""
    assert QUALITY_CRITERIA in llm.p and "주제: (없음)" in llm.p
