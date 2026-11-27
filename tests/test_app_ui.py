"""Streamlit 화면 회귀 테스트: 실제 LLM API는 호출하지 않는다(모델이 필요한 버튼은 누르지 않음).

- 줄이 있는 상태에서 '줄 추가'를 눌러도 StreamlitWidgetAlreadyInstantiatedError가 나지 않는다.
- 노래 제목 → 행 추가 → 행 저장 → 전체저장 → 노래 버전 기록 표시까지 화면에서 동작한다.
- '나누기' 버튼은 없다. 행 번호(1행, 2행)가 보인다.
"""
from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(Path(__file__).resolve().parent.parent / "src" / "app.py")
NEW_SONG = "새 노래 만들기(1,2,3번 확정 후에 눌러주세요)"


def click(at, label, nth=0):
    [b for b in at.button if b.label == label][nth].click().run()
    assert not at.exception, at.exception


def press(at, key):
    """아이콘 버튼(저장·삭제·합치기)은 라벨 대신 키로 누른다."""
    at.button(key=key).click().run()
    assert not at.exception, at.exception


def test_song_rows_and_commit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # checkpoints.sqlite를 임시 폴더에 만든다
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input(key="new_title").set_value("새벽 기도").run()
    click(at, NEW_SONG)
    at.radio[0].set_value("직접 초안 모드").run()
    click(at, "줄 추가")
    click(at, "줄 추가")  # 이미 위젯이 있는 행이 있는 상태
    at.text_input(key="text_1_L1").set_value("주님 손 잡고 걸어").run()
    press(at, "save_L1")  # 1행 저장(행 버전)
    at.text_input(key="text_1_L2").set_value("오늘도 감사해").run()
    click(at, "전체저장")  # 저장 안 한 2행도 함께 저장 후 노래 v1
    md = " ".join(m.value for m in at.markdown)
    assert [cb.label for cb in at.checkbox if cb.key.startswith("sel_")] == ["1행", "2행"]  # 행 번호 = 선택 상자
    assert "**v1 · 사용자" in md and "(최신)" in md
    assert "1행 추가: 주님 손 잡고 걸어" in md and "2행 추가: 오늘도 감사해" in md
    assert not [b for b in at.button if b.label == "나누기"]
    at.checkbox(key="sel_1_L2").check().run()  # 2행 선택 → 위로: 전체저장 v2에 '행 이동' 기록, v1은 접힘
    press(at, "move_-1")
    assert [ln.text for ln in at.session_state.store.current(1)] == ["오늘도 감사해", "주님 손 잡고 걸어"]
    assert at.checkbox(key="sel_1_L2").value  # 선택은 이동 후에도 남는다
    click(at, "전체저장")
    md = " ".join(m.value for m in at.markdown)
    assert "**v2 · 사용자" in md and "행 이동: 이전 2행 → 1행 (오늘도 감사해)" in md
    assert [e.label for e in at.expander if e.label.startswith("v1 ")]  # 이전 버전은 접힌 상자
    press(at, "move_1")  # 다시 원래 순서로
    press(at, "unselect")
    assert not at.checkbox(key="sel_1_L2").value
    press(at, "del_L2")  # 2행 삭제
    assert [ln.text for ln in at.session_state.store.current(1)] == ["주님 손 잡고 걸어"]


def test_row_coach_uses_context_and_applies_to_that_row(tmp_path, monkeypatch):
    """행별 코치: 가짜 모델로 2행에 제안을 받고 수락하면 2행만 바뀐다. 실제 API는 부르지 않는다."""
    import json
    from shared import llm as shared_llm

    class Fake:
        prompts = []

        def invoke(self, p):
            Fake.prompts.append(p)
            return "```json\n" + json.dumps([{"line_id": "L2", "new_text": "오늘도 감사드려요"}]) + "\n```"
    monkeypatch.setattr(shared_llm, "default_llm", Fake)
    monkeypatch.chdir(tmp_path)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input(key="new_title").set_value("새벽 기도").run()
    click(at, NEW_SONG)
    store = at.session_state.store
    store.add_line(1, "주님 손 잡고 걸어", "user")
    store.add_line(1, "오늘도 감사해", "user")
    at.run()
    at.text_input(key="creq_L2").set_value("더 따뜻하게")  # 폼 입력은 제출 버튼과 같은 실행에서 반영된다
    click(at, "보내기", 1)  # 2행 코치
    assert "노래 제목: 새벽 기도" in Fake.prompts[-1] and "1행\tL1\t주님 손 잡고 걸어" in Fake.prompts[-1]
    assert any("오늘도 감사드려요" in m.value for m in at.markdown)
    click(at, "수락")
    assert [l.text for l in store.current(1)] == ["주님 손 잡고 걸어", "오늘도 감사드려요"]


def test_new_song_resets_screen(tmp_path, monkeypatch):
    """새 노래를 만들면 새 노래가 선택되고, 이전 노래의 주제·장르·제안·내보내기 등 화면 상태가 지워진다."""
    monkeypatch.chdir(tmp_path)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input(key="new_title").set_value("첫 노래").run()
    click(at, NEW_SONG)
    click(at, "줄 추가")
    at.text_input(key="topic").set_value("감사").run()
    at.selectbox(key="lg").set_value("위로·힐링").run()
    at.session_state["export"] = {"title": "첫 노래"}  # 내보내기 결과가 있던 상태를 흉내
    at.text_input(key="new_title").set_value("둘째 노래").run()
    click(at, NEW_SONG)
    assert at.selectbox(key="song_pick").value == "둘째 노래"
    assert at.text_input(key="new_title").value == ""
    assert at.text_input(key="topic").value == ""
    assert at.selectbox(key="lg").value != "위로·힐링"
    assert "export" not in at.session_state
    assert not [t for t in at.text_input if str(t.key).startswith("text_")]  # 새 노래에는 행이 없다
    at.selectbox(key="song_pick").set_value("첫 노래").run()  # 다시 첫 노래로 바꾸면 그 노래의 행이 보인다
    assert [t.key for t in at.text_input if str(t.key).startswith("text_")] == ["text_1_L1"]


def test_structure_preset_custom_and_direct_tags(tmp_path, monkeypatch):
    """곡 구조: 기본은 표준 팝, 직접 구성에서 칩 추가·순서 바꾸기, 직접 모드에서 구조대로 태그 줄 넣기."""
    monkeypatch.chdir(tmp_path)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input(key="new_title").set_value("구조 노래").run()
    click(at, NEW_SONG)
    assert at.selectbox(key="structure_preset").value == "표준 팝"
    at.selectbox(key="structure_preset").set_value("직접 구성").run()
    press(at, "sec_add_Intro")  # 표준 팝 뒤에 Intro 추가
    assert at.session_state.structure[-1] == "Intro"
    for k in range(len(at.session_state.structure) - 1, 0, -1):  # 맨 앞으로 올리기
        press(at, f"sec_up_{k}")
    assert at.session_state.structure[0] == "Intro"
    press(at, "sec_rm_0")
    assert at.session_state.structure[0] == "Verse"
    at.selectbox(key="structure_preset").set_value("짧은 곡").run()
    at.radio[0].set_value("직접 초안 모드").run()
    click(at, "선택한 구조대로 구간 태그 줄 넣기")
    assert [l.text for l in at.session_state.store.current(1)] == [
        "[Verse 1]", "[Chorus]", "[Verse 2]", "[Chorus]", "[Outro]"]
