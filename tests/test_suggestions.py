import json

import pytest

from provenance import COACH, USER, new_line
from suggestions import INVALID, REJECTED, Suggestion, accept, parse_suggestions, propose, reject
from versions import VersionStore


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply

    def invoke(self, prompt):
        return self.reply


@pytest.fixture
def store(tmp_path):
    s = VersionStore(str(tmp_path / "checkpoints.sqlite"))
    s.save([], [new_line("L1", "[Verse]", USER), new_line("L2", "주님 품에 안겨", USER),
                new_line("L3", "내 마음 가만히", USER)], USER, "추가", ["L1", "L2", "L3"])
    return s


def test_valid_suggestion_applies_only_to_that_line(store):
    sug, notes = propose(store, "다듬어줘", FakeLLM(json.dumps([{"line_id": "L2", "new_text": "주님 손에 안겨"}])))
    assert notes == [] and sug[0].original == "주님 품에 안겨"
    ok, _ = accept(sug[0], store)
    assert ok
    lines = {l.id: l for l in store.latest()}
    assert lines["L2"].text == "주님 손에 안겨" and lines["L3"].text == "내 마음 가만히"
    assert store.history()[-1]["actor"] == COACH and store.history()[-1]["line_ids"] == ["L2"]


@pytest.mark.parametrize("raw,word", [
    (json.dumps([{"line_id": "L9", "new_text": "x"}]), "없는 줄"),
    (json.dumps([{"line_id": "L1", "new_text": "x"}]), "구간 태그"),
    ("이건 JSON이 아님", "형식"),
    (json.dumps([{"line_id": "L2"}]), "형식"),
    (json.dumps({"a": [1]}), "형식"),
])
def test_bad_suggestions_rejected_with_notice(store, raw, word):
    sug, notes = propose(store, "x", FakeLLM(raw))
    assert sug == [] and word in notes[0]


def test_stale_suggestion_invalid_and_reject(store):
    s = Suggestion("L2", "주님 품에 안겨", "주님 손에 안겨")
    from provenance import edit_line
    cur = store.latest()
    store.save(cur, [edit_line(l, "다른 내용", USER) if l.id == "L2" else l for l in cur], USER, "편집", ["L2"])
    n = len(store.history())
    ok, msg = accept(s, store)
    assert not ok and s.status == INVALID and "무효" in msg and len(store.history()) == n
    r = Suggestion("L3", "내 마음 가만히", "x")
    reject(r)
    assert r.status == REJECTED and not accept(r, store)[0]
