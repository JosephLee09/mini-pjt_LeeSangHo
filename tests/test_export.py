"""내보내기 테스트: Markdown과 JSON 모두 가사·태그·장면·출처·버전 이력을 담는지 검증한다."""
import json

import pytest

from export import build_export, to_json, to_markdown
from provenance import COACH, USER, new_line
from versions import LyricError, VersionStore

SCENES = [{"scene": "새벽 골목을 걷는 주인공", "prompt": "dawn alley, slow dolly shot"}]


def _setup(tmp_path):
    store = VersionStore(str(tmp_path / "checkpoints.sqlite"))
    lines = [new_line("t1", "[Verse]", COACH), new_line("l1", "주님 손에 안겨", COACH),
             new_line("l2", "내 마음 가만히", USER)]
    store.save([], lines, USER, "추가", ["t1", "l1", "l2"])
    return lines, store.history()


def test_markdown_and_json_contain_everything(tmp_path):
    lines, hist = _setup(tmp_path)
    data = build_export(lines, "ai", "ballad, warm piano", SCENES, hist)
    md, js = to_markdown(data), json.loads(to_json(data))
    for text in (md, to_json(data)):
        assert "[Verse]" in text and "주님 손에 안겨" in text
        assert "ballad, warm piano" in text
        assert "새벽 골목을 걷는 주인공" in text and "dawn alley, slow dolly shot" in text
        assert "AI 제안 · 사용자 수정 0%" in text
        assert "추가" in text
    assert js["suno_lyrics"] == "[Verse]\n주님 손에 안겨\n내 마음 가만히"
    assert js["version_history"][0]["before"] == [] and len(js["version_history"][0]["after"]) == 3
    assert js["version_history"][0]["actor"] == USER
    assert js["line_provenance"][2]["user_ratio"] == "100%"


def test_empty_lyrics_rejected(tmp_path):
    with pytest.raises(LyricError):
        build_export([new_line("l1", "  ,. ", USER)], "ai", "", [], [])


def test_too_long_rejected():
    with pytest.raises(LyricError):
        build_export([new_line("l1", "가" * 201, USER)], "ai", "", [], [])
