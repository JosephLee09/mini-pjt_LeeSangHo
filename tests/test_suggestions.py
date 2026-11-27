import json

import pytest

from lyrics.provenance import COACH, USER, new_line
from coach.suggestions import INVALID, REJECTED, Suggestion, accept, parse_suggestions, propose, reject
from lyrics.versions import SongStore


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply

    def invoke(self, prompt):
        return self.reply


SONG = 1


@pytest.fixture
def store(tmp_path):
    s = SongStore(str(tmp_path / "checkpoints.sqlite"))
    assert s.create_song("테스트 곡") == SONG
    for t in ["[Verse]", "주님 품에 안겨", "내 마음 가만히"]:  # L1, L2, L3
        s.add_line(SONG, t, USER)
    return s


def test_valid_suggestion_applies_only_to_that_line(store):
    sug, notes = propose(store.current(SONG), "2행 다듬어줘",
                         FakeLLM(json.dumps([{"line_id": "L2", "new_text": "주님 손에 안겨"}])))
    assert notes == [] and sug[0].original == "주님 품에 안겨"
    ok, _ = accept(sug[0], store, SONG)
    assert ok
    lines = {l.id: l for l in store.current(SONG)}
    assert lines["L2"].text == "주님 손에 안겨" and lines["L3"].text == "내 마음 가만히"
    last = store.line_history(SONG, "L2")[-1]
    assert last["actor"] == COACH and last["action"] == "제안 수락"
    assert len(store.line_history(SONG, "L3")) == 1  # 다른 행은 그대로


def test_code_fenced_json_accepted_and_rows_in_prompt(store):
    """Claude가 ```json 코드 블록으로 감싸 답해도 받아들이고, 프롬프트에는 행 번호가 들어간다."""
    class Spy(FakeLLM):
        def invoke(self, prompt):
            self.prompt = prompt
            return self.reply
    llm = Spy('```json\n[{"line_id": "L3", "new_text": "내 마음 고요히"}]\n```')
    sug, notes = propose(store.current(SONG), "3행 바꿔줘", llm)
    assert notes == [] and sug[0].line_id == "L3"
    assert "3행\tL3\t내 마음 가만히" in llm.prompt


@pytest.mark.parametrize("raw,word", [
    (json.dumps([{"line_id": "L9", "new_text": "x"}]), "없는 줄"),
    (json.dumps([{"line_id": "L1", "new_text": "x"}]), "구간 태그"),
    ("이건 JSON이 아님", "형식"),
    (json.dumps([{"line_id": "L2"}]), "형식"),
    (json.dumps({"a": [1]}), "형식"),
])
def test_bad_suggestions_rejected_with_notice(store, raw, word):
    sug, notes = propose(store.current(SONG), "x", FakeLLM(raw))
    assert sug == [] and word in notes[0]


def test_stale_suggestion_invalid_and_reject(store):
    s = Suggestion("L2", "주님 품에 안겨", "주님 손에 안겨")
    store.save_line(SONG, "L2", "다른 내용", USER)
    n = len(store.line_history(SONG, "L2"))
    ok, msg = accept(s, store, SONG)
    assert not ok and s.status == INVALID and "무효" in msg and len(store.line_history(SONG, "L2")) == n
    r = Suggestion("L3", "내 마음 가만히", "x")
    reject(r)
    assert r.status == REJECTED and not accept(r, store, SONG)[0]


def test_json_block_followed_by_explanation():
    """실제 Bedrock 응답처럼 코드 블록 뒤에 설명이 붙어도 첫 블록의 JSON을 읽는다."""
    from shared.llm_json import load_llm_json
    raw = '```json\n{"rhyme": 72, "theme": 95}\n```\n\n**평가 근거:** 운율이 자연스럽다'
    assert load_llm_json(raw) == {"rhyme": 72, "theme": 95}
    assert load_llm_json('[{"a": 1}]') == [{"a": 1}]
