"""작사 코치 Streamlit 단일 앱 (교육용 MiniPjt).

화면만 담당한다. 출처 계산(provenance)·버전 저장(versions)·제안 처리(suggestions)·장르(genres)·
내보내기(export)·Supervisor(supervisor)는 모두 분리된 모듈을 호출한다.
실제 모델은 함수 안에서만 만들며 모듈 최상단에서는 만들지 않는다. 실행: streamlit run app.py
"""
from __future__ import annotations

import streamlit as st

import genres
import suggestions as sg
from export import build_export, to_json, to_markdown
from quality import score_quality
from provenance import COACH, USER, edit_line, merge_lines, new_line, provenance_label, ratio_text, split_line
from search import DUMMY_LABEL
from supervisor import COACH as COACH_AGENT, MV, SUNO, run_request
from versions import LyricError, VersionStore, check_export

OWN = "직접 입력"  # 장르 선택 목록의 직접 입력 항목


def get_llm():
    """실제 Bedrock 모델을 호출 시점에만 만든다. 테스트·채점은 이 함수를 가짜로 바꿔 끼운다."""
    from search import _default_llm
    return _default_llm()


def get_retriever():
    """Chroma 장르 가이드 검색 함수(최초 1회만 생성해 세션에 보관)."""
    if "retriever" not in st.session_state:
        st.session_state.retriever = genres.build_chroma_retriever()
    return st.session_state.retriever


def tkey(line_id: str) -> str:
    return f"text_{line_id}"


def set_work(lines):
    """작업 중 줄 목록을 바꾸고 줄 입력 위젯 값도 맞춘다."""
    st.session_state.work = list(lines)
    for ln in lines:
        st.session_state[tkey(ln.id)] = ln.text


def sync_work():
    """위젯에 입력된 텍스트를 작업 줄에 반영한다(바뀐 줄만 사용자 글자로 기록)."""
    out = []
    for ln in st.session_state.work:
        t = st.session_state.get(tkey(ln.id), ln.text)
        out.append(edit_line(ln, t, USER) if t != ln.text else ln)
    st.session_state.work = out


def next_id() -> str:
    st.session_state.seq += 1
    return f"L{st.session_state.seq}"


def init():
    if "store" in st.session_state:
        return
    st.session_state.store = VersionStore("checkpoints.sqlite")
    st.session_state.seq = 0
    saved = st.session_state.store.latest()
    for ln in saved:  # 이어 쓸 때 줄 ID가 겹치지 않게 한다
        if ln.id[1:].isdigit():
            st.session_state.seq = max(st.session_state.seq, int(ln.id[1:]))
    set_work(saved)
    st.session_state.suggs = []
    st.session_state.melody = {}


def is_dirty() -> bool:
    sync_work()
    saved = st.session_state.store.latest()
    return [(l.id, l.cells) for l in st.session_state.work] != [(l.id, l.cells) for l in saved]


def save(action="편집"):
    sync_work()
    store = st.session_state.store
    try:
        ids = [l.id for l in st.session_state.work]
        store.save(store.latest(), st.session_state.work, USER, action, ids)
        st.toast("저장했습니다.")
    except LyricError as e:
        st.error(str(e))


def genre_picker(label: str, options: list[str], key: str) -> dict | None:
    """목록에서 고르거나 직접 입력. 직접 입력은 '사용자입력'으로 표시된다."""
    pick = st.selectbox(label, options + [OWN], key=key)
    if pick == OWN:
        name = st.text_input(f"{label} 직접 입력", key=key + "_own")
        return genres.select_genre(name, options) if name.strip() else None
    return genres.select_genre(pick, options)


def draft_section(mode_key: str):
    st.subheader("2. 초안")
    if mode_key == "ai":
        lg = st.session_state.get("lyric_genre")
        name = lg["name"] if lg else ""
        topic = st.text_input("AI 초안 주제", key="topic")
        if st.button("AI 초안 만들기"):
            try:
                # 초안도 Supervisor → 작사 코치로 맡긴다(가이드 검색은 코치 노드가 한다).
                state = run_request("draft", f"가사 장르 '{name}', 주제 '{topic}'",
                                    llm=get_llm(), retriever=get_retriever())
                lines = [new_line(next_id(), t, COACH) for t in state["results"].get(COACH_AGENT, [])]
                store = st.session_state.store
                store.save(store.latest(), lines, COACH, "AI 초안", [l.id for l in lines])
                set_work(lines)
                st.rerun()
            except LyricError as e:
                st.error(str(e))
            except Exception as e:  # 모델·검색 실패를 화면에 알린다
                st.error(f"AI 초안 실패: {e}")
    else:
        st.caption("아래 편집기에서 줄을 추가해 직접 씁니다.")


def editor_section(mode_key: str):
    st.subheader("3. 줄 단위 편집기")
    work = st.session_state.work
    for i, ln in enumerate(work):
        c = st.columns([5, 3, 1, 1, 1])
        c[0].text_input(ln.id, key=tkey(ln.id), label_visibility="collapsed")
        c[1].caption("구간 태그" if ln.is_tag else f"{ratio_text(ln)} · {provenance_label(ln, mode_key)}")
        if c[2].button("삭제", key=f"del_{ln.id}"):
            sync_work()
            set_work([x for x in st.session_state.work if x.id != ln.id])
            st.rerun()
        if i + 1 < len(work) and c[3].button("합치기", key=f"mg_{ln.id}", help="다음 줄과 합치기"):
            sync_work()
            w = st.session_state.work
            set_work(w[:i] + [merge_lines(w[i], w[i + 1])] + w[i + 2:])
            st.rerun()
        if c[4].button("나누기", key=f"sp_{ln.id}", help="가운데에서 나누기"):
            sync_work()
            w = st.session_state.work
            a, b = split_line(w[i], len(w[i].cells) // 2, next_id())
            set_work(w[:i] + [a, b] + w[i + 1:])
            st.rerun()
    sync_work()
    b = st.columns(5)
    if b[0].button("줄 추가"):
        set_work(st.session_state.work + [new_line(next_id(), "", USER)])
        st.rerun()
    tag = b[2].selectbox("태그", ["[Verse]", "[Chorus]", "[Bridge]", "[Intro]", "[Outro]"],
                         label_visibility="collapsed")
    if b[1].button("구간 태그 추가"):
        set_work(st.session_state.work + [new_line(next_id(), tag, USER)])
        st.rerun()
    if b[3].button("저장", type="primary"):
        save()
        st.rerun()
    if b[4].button("저장 안 한 편집 취소"):
        set_work(st.session_state.store.latest())
        st.rerun()
    if is_dirty():
        st.warning("저장 안 된 변경이 있습니다.")
    hist = st.session_state.store.history()
    if hist:
        info = {h["version"]: f"v{h['version']} · {h['actor']} · {h['action']}" for h in hist}
        v = st.selectbox("이전 버전으로 되돌리기", list(info), format_func=info.get)
        if st.button("선택한 버전으로 되돌리기(새 버전으로 저장)"):
            try:
                st.session_state.store.revert(v, USER)
                set_work(st.session_state.store.latest())
                st.rerun()
            except LyricError as e:
                st.error(str(e))


def coach_section():
    st.subheader("4. 코치 대화창")
    st.caption("코치는 마지막으로 저장된 버전을 기준으로 줄 단위로만 제안합니다.")
    req = st.text_input("코치에게 요청 (예: 2번째 줄을 더 따뜻하게)")
    if st.button("코치에게 보내기") and req:
        try:
            state = run_request("line_edit", req, lines=st.session_state.store.latest(), llm=get_llm())
            st.session_state.suggs = state["results"].get(COACH_AGENT, [])
            for n in state["notes"]:
                st.warning(n)
        except Exception as e:
            st.error(f"코치 요청 실패: {e}")
    for i, s in enumerate(st.session_state.suggs):
        if s.status != sg.PENDING:
            st.write(f"[{s.status}] {s.line_id}: {s.original} → {s.new_text}")
            continue
        c = st.columns([6, 1, 1])
        c[0].write(f"**{s.line_id}**: {s.original} → {s.new_text}")
        if c[1].button("수락", key=f"acc_{i}"):
            if is_dirty():
                st.error("저장 안 된 변경이 있습니다. 먼저 저장하거나 취소하세요.")
            else:
                ok, msg = sg.accept(s, st.session_state.store)
                (st.success if ok else st.warning)(msg)
                set_work(st.session_state.store.latest())
                st.rerun()
        if c[2].button("거절", key=f"rej_{i}"):
            sg.reject(s)
            st.rerun()


def genre_section():
    st.subheader("1. 장르")
    lg = genre_picker("가사 장르", genres.LYRIC_GENRES, "lg")
    st.session_state.lyric_genre = lg
    if st.button("멜로디 장르 추천 받기") and lg:
        try:
            st.session_state.melody = genres.recommend_melody(lg["name"], get_retriever())
        except Exception as e:
            st.error(f"추천 실패: {e}")
    rec = st.session_state.melody
    if rec:
        st.write(f"어울리는 장르: {', '.join(rec['fit'])}")
        st.write(f"상반되는 장르: {', '.join(rec['contrast'])}")
        st.caption(genres.DUMMY_NOTICE)
    ml = genre_picker("멜로디 장르", genres.MELODY_GENRES, "mg")
    st.session_state.melody_pick = ml
    for g, n in ((lg, "가사"), (ml, "멜로디")):
        if g and g["user_input"]:
            st.caption(f"{n} 장르: {g['label']}")


def export_section(mode_key: str):
    st.subheader("5. 내보내기")
    if st.button("내보내기 만들기"):
        store = st.session_state.store
        lines = store.latest()
        msg = check_export(lines)
        if msg:
            st.error(msg)
        else:
            ml = st.session_state.get("melody_pick")
            try:
                state = run_request("export", "내보내기", lines=lines,
                                    melody_genre=ml["name"] if ml else "",
                                    llm=get_llm(), retriever=get_retriever())
                st.session_state.export = build_export(
                    lines, mode_key, state["results"].get(SUNO, ""), state["results"].get(MV, []),
                    store.history())
                st.session_state.quality = score_quality(lines, st.session_state.get("topic", ""), get_llm())
            except Exception as e:
                st.error(f"내보내기 실패: {e}")
    data = st.session_state.get("export")
    if data:
        q = st.session_state.get("quality", {}).get("score")
        # 참고용 점수: 실패(None)여도 내보내기 결과는 그대로 보여 준다.
        st.caption(f"가사 품질 점수(참고용, 합격 여부와 무관): 운율 {q['rhyme']} · 주제 일치 {q['theme']}"
                   if q else "가사 품질 점수(참고용): 채점 실패 또는 없음")
        st.markdown(to_markdown(data))
        st.download_button("JSON 다운로드", to_json(data), file_name="lyric_export.json",
                           mime="application/json")


def tool_section():
    st.subheader("6. 뮤비 도구 추천")
    if st.button("뮤비 도구 추천"):
        try:
            state = run_request("tool_recommend", "뮤직비디오 제작 도구", llm=get_llm())
            st.session_state.tools = state["results"][MV]
        except Exception as e:
            st.error(f"추천 실패: {e}")
    t = st.session_state.get("tools")
    if t:
        st.info(t.get("label") or DUMMY_LABEL)
        st.write(t["summary"])


def main():
    st.set_page_config(page_title="작사 코치", layout="wide")
    st.title("작사 코치")
    init()
    mode = st.radio("시작 방식", ["AI 초안 모드", "직접 초안 모드"], horizontal=True)
    mode_key = "ai" if mode.startswith("AI") else "direct"
    genre_section()
    draft_section(mode_key)
    editor_section(mode_key)
    coach_section()
    export_section(mode_key)
    tool_section()


main()
