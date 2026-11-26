"""내보내기 테스트: Markdown과 JSON 모두 가사·태그·장면·출처·버전 이력을 담는지 검증한다."""
import json

import pytest

from export import build_export, to_json, to_markdown
from provenance import COACH, USER, new_line
from versions import LyricError, SongStore

SCENES = [{"scene": "새벽 골목을 걷는 주인공", "prompt": "dawn alley, slow dolly shot"}]


def _setup(tmp_path):
    store = SongStore(str(tmp_path / "checkpoints.sqlite"))
    song = store.create_song("새벽 골목")
    store.replace_lines(song, ["[Verse]", "주님 손에 안겨"], COACH, "AI 초안")
    store.add_line(song, "내 마음 가만히", USER)
    store.commit_song(song, USER)
    return store.current(song), store.song_history(song)


def test_markdown_and_json_contain_everything(tmp_path):
    lines, hist = _setup(tmp_path)
    data = build_export("새벽 골목", lines, "ai", "ballad, warm piano", SCENES, hist)
    md, js = to_markdown(data), json.loads(to_json(data))
    for text in (md, to_json(data)):
        assert "[Verse]" in text and "주님 손에 안겨" in text
        assert "ballad, warm piano" in text
        assert "새벽 골목을 걷는 주인공" in text and "dawn alley, slow dolly shot" in text
        assert "AI 제안 100%, 사용자 수정 0%" in text
        assert "새벽 골목" in text and "3행 추가: 내 마음 가만히" in md.replace('"', "")
    assert js["suno_lyrics"] == "[Verse]\n주님 손에 안겨\n내 마음 가만히"
    assert js["version_history"][0]["song_version"] == 1 and len(js["version_history"][0]["changes"]) == 3
    assert js["version_history"][0]["actor"] == USER and js["title"] == "새벽 골목"
    assert js["line_provenance"][2]["user_ratio"] == "100%"


def test_empty_lyrics_rejected(tmp_path):
    with pytest.raises(LyricError):
        build_export("t", [new_line("l1", "  ,. ", USER)], "ai", "", [], [])


def test_too_long_rejected():
    with pytest.raises(LyricError):
        build_export("t", [new_line("l1", "가" * 201, USER)], "ai", "", [], [])


def test_version_timestamp_filenames_and_suno_md(tmp_path):
    """파일 이름은 '노래제목_v버전', 생성일시는 시분초까지, .md는 Suno 가사·태그·뮤비 장면만 담는다."""
    import re
    from export import export_filename, to_suno_markdown
    lines, hist = _setup(tmp_path)
    data = build_export("새벽 골목", lines, "ai", "ballad, warm piano", SCENES, hist)
    assert data["song_version"] == 1
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", data["created_at"])
    stamp = data["created_at"].replace("-", "").replace(" ", "").replace(":", "")
    assert export_filename(data, ".json") == f"새벽 골목_v1_{stamp}.json"
    fake = {"title": 'a/b:c?', "song_version": 3, "created_at": "2026-11-26 15:04:31"}
    assert export_filename(fake, "_가사,태그,영상스크립트.md") == "a_b_c__v3_20261126150431_가사,태그,영상스크립트.md"
    md = to_suno_markdown(data)
    assert data["created_at"] in md and "[Verse]" in md and "ballad, warm piano" in md
    assert "dawn alley, slow dolly shot" in md and "줄별 출처" not in md and "버전 이력" not in md
    assert build_export("t", lines, "ai", "", [], [])["song_version"] == 0  # 전체저장 전
