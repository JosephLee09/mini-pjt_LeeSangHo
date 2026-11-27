"""노래 제목 · 행 버전 · 노래 버전(전체저장) 저장소 테스트. LLM을 쓰지 않는다."""
import pytest

from lyrics.provenance import COACH, USER, user_ratio
from lyrics.versions import LyricError, SongStore, check_export, describe_change, diff_lines
from lyrics.provenance import new_line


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


def test_move_line_and_order_change_recorded(store, song):
    """줄 이동: 행 버전은 남기지 않고, 전체저장 기록에는 '행 이동'으로 남는다. 앞에 행을 추가해 번호만 밀린 행은 이동이 아니다."""
    a, b, c = (store.add_line(song, t, USER) for t in ("가", "나", "다"))
    store.commit_song(song, USER)
    store.move_lines(song, [c.id], -1)  # 가 다 나
    assert [l.text for l in store.current(song)] == ["가", "다", "나"]
    assert len(store.line_history(song, c.id)) == 1
    with pytest.raises(LyricError, match="옮길"):
        store.move_lines(song, [a.id], -1)
    with pytest.raises(LyricError, match="선택"):
        store.move_lines(song, [], +1)
    store.commit_song(song, USER)
    assert [describe_change(x) for x in store.song_history(song)[-1]["changes"]] == [
        "행 이동: 이전 3행 → 2행 (다)", "행 이동: 이전 2행 → 3행 (나)"]
    assert [x["kind"] for x in diff_lines([new_line("L1", "a", USER)],
                                          [new_line("L0", "z", USER), new_line("L1", "a", USER)])] == ["추가"]


def test_move_multiple_selected_lines(store, song):
    """여러 행 선택 이동: 붙은 행은 덩어리로, 떨어진 행은 각자 한 칸씩. 끝에 닿은 행과 붙은 선택 행은 그대로."""
    ids = [store.add_line(song, t, USER).id for t in "ABCDEF"]
    texts = lambda: "".join(l.text for l in store.current(song))  # noqa: E731
    store.move_lines(song, [ids[2], ids[3]], -1)  # C D 덩어리를 위로
    assert texts() == "ACDBEF"
    store.move_lines(song, [ids[0], ids[2], ids[5]], -1)  # A는 맨 위라 그대로, A에 붙은 C도 그대로, F만 한 칸
    assert texts() == "ACDBFE"
    store.move_lines(song, [ids[2], ids[0]], +1)  # A C 덩어리를 아래로
    assert texts() == "DACBFE"


def test_local_time_shows_local_clock():
    """예전 UTC 기록도 현지 시각으로 바꿔 보여 준다(이 PC는 한국 시간)."""
    from datetime import datetime, timezone
    from lyrics.versions import _now, local_time
    utc = datetime(2026, 11, 27, 1, 30, tzinfo=timezone.utc)
    expect = utc.astimezone().strftime("%Y-%m-%d %H:%M")  # 한국 PC면 '2026-11-27 10:30'
    assert local_time(utc.isoformat()) == expect  # 예전 UTC 기록
    assert local_time("2026-11-27T10:30:00+09:00") == expect  # 같은 순간의 한국 시각 기록
    assert local_time("2026-11-27T01:30:00") == expect  # 시간대 없는 값은 UTC로 본다
    assert _now()[-6:] == datetime.now().astimezone().isoformat()[-6:]  # 새 기록은 현지 시간대(+09:00)로 저장
