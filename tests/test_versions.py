import pytest

from provenance import COACH, USER, edit_line, new_line, user_ratio
from versions import LyricError, VersionStore, check_export


@pytest.fixture
def store(tmp_path):
    return VersionStore(str(tmp_path / "checkpoints.sqlite"))


def test_save_and_accept_record_before_after_actor(store):
    a = new_line("L1", "주님 품에 안겨", USER)
    v1 = store.save([], [a], USER, "추가", ["L1"])
    b = edit_line(a, "주님 손에 안겨", COACH)
    v2 = store.save([a], [b], COACH, "제안 수락", ["L1"])
    h = store.history()
    assert [x["version"] for x in h] == [v1, v2]
    assert h[1]["actor"] == COACH and h[1]["action"] == "제안 수락" and h[1]["line_ids"] == ["L1"]
    assert h[1]["before"][0].text == "주님 품에 안겨" and h[1]["after"][0].text == "주님 손에 안겨"
    assert h[1]["created_at"]


def test_deleted_line_gone_from_final_but_kept_in_history(store):
    a, b = new_line("L1", "가나", USER), new_line("L2", "다라", USER)
    store.save([], [a, b], USER, "추가", ["L1", "L2"])
    store.save([a, b], [a], USER, "삭제", ["L2"])
    assert [l.id for l in store.latest()] == ["L1"]
    assert [l.id for l in store.history()[1]["before"]] == ["L1", "L2"]
    assert [l.id for l in store.history()[0]["after"]] == ["L1", "L2"]


def test_revert_restores_provenance_and_records_new_version(store):
    a = new_line("L1", "주님 품에 안겨", USER)
    store.save([], [a], USER, "추가", ["L1"])
    b = edit_line(a, "주님 손에 안겨", COACH)
    store.save([a], [b], COACH, "제안 수락", ["L1"])
    v3 = store.revert(1, USER)
    assert v3 == 3 and len(store.history()) == 3
    cur = store.latest()[0]
    assert cur.cells == a.cells and user_ratio(cur) == 100  # 코치 글자가 사용자로 바뀌지 않음
    assert store.history()[2]["action"] == "되돌리기"
    # 코치 글자 복원 확인: 코치 수정본으로 되돌리면 코치 글자 유지
    store.revert(2, USER)
    assert store.latest()[0].cells == b.cells and user_ratio(store.latest()[0]) < 100
    with pytest.raises(LyricError):
        store.revert(99, USER)


def test_failure_mid_save_leaves_no_half_version(store):
    a = new_line("L1", "가나", USER)
    store.save([], [a], USER, "추가", ["L1"])

    def boom():
        raise RuntimeError("중간 실패")
    store.fail_hook = boom
    with pytest.raises(RuntimeError):
        store.save([a], [new_line("L1", "다라", USER)], USER, "편집", ["L1"])
    store.fail_hook = None
    assert len(store.history()) == 1 and store.latest()[0].text == "가나"


def test_limits_rejected_with_message(store):
    with pytest.raises(LyricError, match="200"):
        store.save([], [new_line("L1", "가" * 201, USER)], USER, "추가", ["L1"])
    with pytest.raises(LyricError, match="100"):
        store.save([], [new_line(f"L{i}", "가", USER) for i in range(101)], USER, "추가", [])
    assert store.history() == []
    # 경계값은 허용
    store.save([], [new_line("L1", "가" * 200, USER)], USER, "추가", ["L1"])
    assert "비어" in check_export([new_line("L1", "  ", USER), new_line("L2", "!?", USER)])
    assert check_export([]) is not None
    assert check_export([new_line("L1", "가", USER)]) is None
    assert "200" in check_export([new_line("L1", "가" * 201, USER)])
