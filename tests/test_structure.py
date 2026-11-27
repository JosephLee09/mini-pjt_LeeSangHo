"""곡 구조 테스트: 프리셋, 태그 변환(Verse만 번호), 짧은 표기, 순서 바꾸기, 구조 태그 줄 한 번에 넣기. LLM을 쓰지 않는다."""
import pytest

from lyrics.provenance import USER
from lyrics.structure import DEFAULT_PRESET, PRESETS, SECTIONS, STRUCTURE_HELP, move, short, to_tags
from lyrics.versions import LyricError, SongStore


def test_presets_match_user_spec():
    assert short(PRESETS["표준 팝"]) == "V1–C–V2–C–Bridge–C–Outro" and DEFAULT_PRESET == "표준 팝"
    assert short(PRESETS["K-pop형"]) == "V1–Pre–C–V2–Pre–C–Bridge–C–Outro"
    assert short(PRESETS["짧은 곡"]) == "V1–C–V2–C–Outro"
    assert short(PRESETS["발라드/서사형"]) == "V1–V2–C–Bridge–C–Outro"
    assert all(s in SECTIONS for seq in PRESETS.values() for s in seq)
    assert all(s in STRUCTURE_HELP for s in SECTIONS)  # 물음표 도움말이 모든 구간을 설명한다


def test_to_tags_numbers_only_verses():
    assert to_tags(["Intro", "Verse", "Pre-Chorus", "Chorus", "Verse", "Chorus"]) == [
        "[Intro]", "[Verse 1]", "[Pre-Chorus]", "[Chorus]", "[Verse 2]", "[Chorus]"]
    assert short([]) == "(비어 있음)" and to_tags([]) == []


def test_move_and_bounds():
    seq = ["Verse", "Chorus", "Bridge"]
    assert move(seq, 1, -1) == ["Chorus", "Verse", "Bridge"]
    assert move(seq, 2, +1) == seq and move(seq, 0, -1) == seq
    assert seq == ["Verse", "Chorus", "Bridge"]  # 원본은 바뀌지 않는다


def test_add_structure_tag_lines_in_one_transaction(tmp_path):
    store = SongStore(str(tmp_path / "c.sqlite"))
    song = store.create_song("구조 시험")
    lines = store.add_lines(song, to_tags(PRESETS["짧은 곡"]), USER, "구조 태그 추가")
    assert [l.text for l in store.current(song)] == ["[Verse 1]", "[Chorus]", "[Verse 2]", "[Chorus]", "[Outro]"]
    assert all(l.is_tag for l in lines)
    with pytest.raises(LyricError, match="100"):
        store.add_lines(song, ["가"] * 96, USER)
    assert len(store.current(song)) == 5  # 넘치면 하나도 들어가지 않는다
