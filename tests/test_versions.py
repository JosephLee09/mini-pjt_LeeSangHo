"""노래 제목 · 행 버전 · 노래 버전(전체저장) 저장소 테스트. LLM을 쓰지 않는다."""
import pytest

from provenance import COACH, USER, user_ratio
from versions import LyricError, SongStore, check_export, describe_change, diff_lines
from provenance import new_line


@pytest.fixture
def store(tmp_path):
    return SongStore(str(tmp_path / "checkpoints.sqlite"))


@pytest.fixture
def song(store):
    return store.create_song("새벽 기도")


def test_song_title_required_and_unique(store):
    with pytest.raises(LyricError, match="제목"):
        store.create_song("  ")
    store.create_song("A")
    with pytest.raises(LyricError, match="이미"):
        store.create_song(" A ")
    assert [s["title"] for s in store.songs()] == ["A"]


def test_lines_belong_to_their_song(store, song):
    other = store.create_song("다른 노래")
    store.add_line(song, "가나", USER)
    store.add_line(other, "다라", USER)
    assert [l.text for l in store.current(song)] == ["가나"]
    assert [l.text for l in store.current(other)] == ["다라"]


def test_line_versions_accumulate_and_song_version_shows_first_to_last(store, song):
    """10행 중 일부 행을 여러 번 저장한 뒤 전체저장: 노래 버전은 1개, 행별로 처음 → 마지막만 기록."""
    ids = [store.add_line(song, f"줄{i}", USER).id for i in range(1, 11)]
    assert store.commit_song(song, USER) == 1
    for t in ["b", "c", "d"]:            # 3행: 줄3 → b → c → d
        store.save_line(song, ids[2], t, USER)
    store.save_line(song, ids[6], "칠", COACH, "제안 수락")
    assert len(store.line_history(song, ids[2])) == 4  # 추가 + 3번 저장
    assert store.commit_song(song, USER) == 2
    changes = store.song_history(song)[-1]["changes"]
    assert [describe_change(c) for c in changes] == ["3행: 줄3 → d", "7행: 줄7 → 칠"]
    with pytest.raises(LyricError, match="바뀐 행이 없"):
        store.commit_song(song, USER)


def test_save_line_records_before_after_actor(store, song):
    a = store.add_line(song, "주님 품에 안겨", USER)
    assert store.save_line(song, a.id, "주님 품에 안겨", USER) is None  # 내용 같으면 기록 안 함
    store.save_line(song, a.id, "주님 손에 안겨", COACH, "제안 수락")
    h = store.line_history(song, a.id)
    assert [v["action"] for v in h] == ["추가", "제안 수락"] and h[1]["actor"] == COACH
    assert h[1]["before"].text == "주님 품에 안겨" and h[1]["after"].text == "주님 손에 안겨"


def test_deleted_line_gone_but_kept_in_history(store, song):
    a, b = store.add_line(song, "가나", USER), store.add_line(song, "다라", USER)
    store.commit_song(song, USER)
    store.delete_line(song, b.id, USER)
    assert [l.id for l in store.current(song)] == [a.id]
    assert store.line_history(song, b.id)[-1]["after"] is None
    store.commit_song(song, USER)
    assert [describe_change(c) for c in store.song_history(song)[-1]["changes"]] == ["(이전 2행) 삭제: 다라"]
    with pytest.raises(LyricError):
        store.save_line(song, b.id, "x", USER)


def test_merge_keeps_provenance_and_logs_both_lines(store, song):
    a, b = store.add_line(song, "가나", USER), store.add_line(song, "다라", COACH)
    store.merge_with_next(song, a.id, USER)
    cur = store.current(song)
    assert len(cur) == 1 and cur[0].text == "가나다라" and user_ratio(cur[0]) == 50
    assert store.line_history(song, b.id)[-1]["after"] is None
    with pytest.raises(LyricError, match="다음 행"):
        store.merge_with_next(song, a.id, USER)


def test_revert_line_restores_provenance_as_new_version(store, song):
    a = store.add_line(song, "주님 품에 안겨", USER)
    store.save_line(song, a.id, "주님 손에 안겨", COACH, "제안 수락")
    v = store.revert_line(song, a.id, 1, USER)
    assert v == 3 and store.line_history(song, a.id)[-1]["action"] == "되돌리기(v1)"
    assert store.current(song)[0].text == "주님 품에 안겨" and user_ratio(store.current(song)[0]) == 100
    store.revert_line(song, a.id, 2, USER)  # 코치 수정본으로 되돌려도 코치 글자는 코치 글자
    assert user_ratio(store.current(song)[0]) < 100
    with pytest.raises(LyricError):
        store.revert_line(song, a.id, 99, USER)


def test_replace_lines_for_ai_draft(store, song):
    old = store.add_line(song, "옛 줄", USER)
    new = store.replace_lines(song, ["[Verse]", "새 줄"], COACH, "AI 초안")
    assert [l.text for l in store.current(song)] == ["[Verse]", "새 줄"] and new[0].is_tag
    assert old.id not in {l.id for l in new} and store.line_history(song, old.id)[-1]["after"] is None


def test_failure_mid_save_leaves_no_half_record(store, song):
    a = store.add_line(song, "가나", USER)

    def boom():
        raise RuntimeError("중간 실패")
    store.fail_hook = boom
    with pytest.raises(RuntimeError):
        store.save_line(song, a.id, "다라", USER)
    with pytest.raises(RuntimeError):
        store.commit_song(song, USER)
    store.fail_hook = None
    assert store.current(song)[0].text == "가나" and len(store.line_history(song, a.id)) == 1
    assert store.song_history(song) == []


def test_limits_rejected_with_message(store, song):
    a = store.add_line(song, "가", USER)
    with pytest.raises(LyricError, match="200"):
        store.save_line(song, a.id, "가" * 201, USER)
    store.save_line(song, a.id, "가" * 200, USER)  # 경계값은 허용
    for _ in range(99):
        store.add_line(song, "가", USER)
    with pytest.raises(LyricError, match="100"):
        store.add_line(song, "가", USER)
    assert len(store.current(song)) == 100
    assert "비어" in check_export([new_line("L1", "  ", USER), new_line("L2", "!?", USER)])
    assert check_export([]) is not None
    assert check_export([new_line("L1", "가", USER)]) is None


def test_diff_lines_rows():
    a, b = new_line("L1", "a", USER), new_line("L2", "b", USER)
    assert diff_lines([a, b], [new_line("L2", "b", USER), new_line("L3", "c", USER)]) == [
        {"row": 2, "line_id": "L3", "kind": "추가", "before": "", "after": "c"},
        {"row": 1, "line_id": "L1", "kind": "삭제", "before": "a", "after": ""}]
