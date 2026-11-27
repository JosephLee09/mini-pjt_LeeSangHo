"""작사 코치 Streamlit 단일 앱 (교육용 MiniPjt).

화면만 담당한다. 출처 계산(provenance)·버전 저장(versions)·제안 처리(suggestions)·장르(genres)·
내보내기(export)·Supervisor(supervisor)는 모두 분리된 모듈을 호출한다.
실제 모델은 함수 안에서만 만들며 모듈 최상단에서는 만들지 않는다. 실행: streamlit run app.py

화면 흐름 (2026-11-26 사용자 결정)
- 맨 위에서 '노래 제목'을 고르거나 새로 만든다. 모든 행은 그 제목 아래에 있다.
- 행마다 번호(1행, 2행 …)와 코치 대화창을 둔다. 코치는 그 행만 고치되 노래 제목·장르·전체 가사를 함께 본다.
- 행마다 저장(행 버전), 삭제, 다음 행과 합치기를 한다. '나누기'는 두지 않는다.
- 행 기록에서 행 하나를 골라 이전 행 버전으로 되돌릴 수 있다.
- '전체저장'을 누르면 노래 버전 번호가 새로 매겨지고, 바뀐 행이 처음 → 마지막 값으로 기록된다.
- AI 연동: 초안·코치·장르 추천·Suno 태그·뮤비 장면은 Bedrock을 호출한다. 뮤비 도구 추천의 '검색'만 더미다.
"""
from __future__ import annotations

import streamlit as st

import genres
import suggestions as sg
from export import build_export, export_filename, to_json, to_markdown, to_suno_markdown
from provenance import COACH, USER, provenance_label, ratio_text
from quality import QUALITY_CRITERIA, score_quality
import structure as sc
from search import DUMMY_LABEL
from supervisor import COACH as COACH_AGENT, MV, SUNO, run_request
from versions import LyricError, SongStore, check_export, describe_change, local_time

OWN = "직접 입력"  # 장르 선택 목록의 직접 입력 항목
ACTOR_KO = {USER: "사용자", COACH: "코치"}


def get_llm():
    """실제 Bedrock 모델을 호출 시점에만 만든다. 테스트·채점은 이 함수를 가짜로 바꿔 끼운다."""
    from search import _default_llm
    return _default_llm()


@st.cache_resource(show_spinner="장르 가이드를 준비하는 중…")
def get_retriever():
    """Chroma 장르 가이드 검색 함수. 앱 전체에서 한 번만 만들어 모든 브라우저 세션이 함께 쓴다.

    새로고침·새 탭에도 다시 만들지 않는다. 앱을 다시 띄우면 다시 만들지만,
    chroma_db에 같은 문서가 있으면 임베딩을 건너뛰므로 빠르다(genres.sync_guide_docs).
    만들다 실패하면 캐시하지 않으므로 다음 클릭에 다시 시도한다.
    """
    load_env()  # 캐시된 함수가 처음 불릴 때도 AWS 키가 있도록
    return genres.build_chroma_retriever()


def load_env():
    """AWS 키를 .env에서 읽는다(현재 폴더부터 위로 찾음). 키는 코드·저장소에 두지 않는다."""
    try:
        from dotenv import find_dotenv, load_dotenv
    except ImportError:  # python-dotenv가 없으면 OS 환경 변수만 쓴다
        return
    load_dotenv(find_dotenv(usecwd=True))


# ── 행 입력 위젯 값 관리 ──────────────────────────────────────
def tkey(song_id: int, line_id: str) -> str:
    return f"text_{song_id}_{line_id}"


def reset_text(*line_ids: str, all_lines: bool = False):
    """다음 실행에서 이 행들의 입력칸을 저장된 내용으로 되돌린다.

    Streamlit은 이미 만들어진 위젯 값을 같은 실행 안에서 바꾸면 오류를 내므로
    (StreamlitWidgetAlreadyInstantiatedError) 표시만 해 두고 sync_widgets()가 위젯을 만들기 전에 반영한다.
    """
    st.session_state.reset_all = st.session_state.get("reset_all", False) or all_lines
    st.session_state.reset_ids = st.session_state.get("reset_ids", set()) | set(line_ids)


def sync_widgets(song_id: int, lines):
    """편집기 위젯을 만들기 전에 호출: 새 행과 되돌릴 행의 입력칸을 저장된 내용으로 채운다."""
    reset_all = st.session_state.pop("reset_all", False)
    reset_ids = st.session_state.pop("reset_ids", set())
    for ln in lines:
        k = tkey(song_id, ln.id)
        if reset_all or ln.id in reset_ids or k not in st.session_state:
            st.session_state[k] = ln.text


def typed(song_id: int, ln) -> str:
    """입력칸에 지금 적힌 내용(저장 전일 수 있음)."""
    return st.session_state.get(tkey(song_id, ln.id), ln.text)


def song_context(song: dict) -> str:
    """코치에게 넘길 곡 정보: 노래 제목과 고른 가사·멜로디 장르(고르지 않은 항목은 뺀다)."""
    lg, ml = st.session_state.get("lyric_genre"), st.session_state.get("melody_pick")
    parts = [f"노래 제목: {song['title']}"]
    parts += [f"{n}: {g['name']}" for g, n in ((lg, "가사 장르"), (ml, "멜로디 장르")) if g]
    return "\n".join(parts)


def run_store(fn, *args, ok: str | None = None):
    """저장소 동작을 실행하고 거부 사유는 화면에 알린다. 성공하면 True."""
    try:
        fn(*args)
    except LyricError as e:
        st.error(str(e))
        return False
    if ok:
        st.toast(ok)
    return True


# ── 화면 구역 ────────────────────────────────────────────────
# 노래를 새로 만들거나 바꾸면 지우는 화면 상태: 장르 선택·추천, 곡 구조, 초안 주제, 코치 제안, 내보내기·품질 점수, 도구 추천
SONG_STATE_KEYS = ("lg", "lg_own", "mg", "mg_own", "lyric_genre", "melody_pick", "melody", "topic",
                   "structure_preset", "structure_custom", "structure",
                   "suggs", "export", "quality", "cover", "tools")


def reset_song_state():
    """이전 노래의 화면 상태를 지운다. 위젯 키도 지우므로 위젯을 만들기 전에만 호출한다."""
    for k in SONG_STATE_KEYS:
        st.session_state.pop(k, None)
    for k in [k for k in st.session_state if str(k).startswith("creq_")]:  # 행별 코치 요청 입력칸
        del st.session_state[k]


NEW_SONG_LABEL = "새 노래 만들기(1,2,3번 확정 후에 눌러주세요)"


def song_section(store: SongStore) -> dict | None:
    st.subheader("0. 노래 제목")
    if st.session_state.pop("clear_new_title", False):  # 만든 뒤 입력칸 비우기(위젯 생성 전에만 가능)
        st.session_state.new_title = ""
    c = st.columns([3, 3, 1.6], vertical_alignment="bottom")
    new_title = c[1].text_input("새 노래 제목", key="new_title")
    if c[2].button(NEW_SONG_LABEL, help="작업중인 내용이 초기화됩니다!") and run_store(
            store.create_song, new_title, ok="노래를 만들었습니다."):
        st.session_state.song_pick = new_title.strip()  # 노래 선택 위젯보다 먼저 실행되므로 값을 바꿀 수 있다
        st.session_state.clear_new_title = True
        st.rerun()
    songs = store.songs()
    if not songs:
        st.info("먼저 노래 제목을 만들어 주세요. 모든 행은 노래 제목 아래에 저장됩니다.")
        return None
    titles = [s["title"] for s in songs]
    if st.session_state.get("song_pick") not in titles:
        st.session_state.song_pick = titles[-1]
    pick = c[0].selectbox("노래 선택", titles, key="song_pick")
    if pick != st.session_state.get("song_title"):  # 노래가 바뀌었으면(새로 만듦 포함) 화면을 초기화한다
        st.session_state.song_title = pick
        reset_song_state()
    return next(s for s in songs if s["title"] == pick)


def genre_picker(label: str, options: list[str], key: str) -> dict | None:
    """목록에서 고르거나 직접 입력. 직접 입력은 '사용자입력'으로 표시된다."""
    pick = st.selectbox(label, options + [OWN], key=key)
    if pick == OWN:
        name = st.text_input(f"{label} 직접 입력", key=key + "_own")
        return genres.select_genre(name, options) if name.strip() else None
    return genres.select_genre(pick, options)


def genre_section():
    st.subheader("1. 장르")
    lg = genre_picker("가사 장르", genres.LYRIC_GENRES, "lg")
    st.session_state.lyric_genre = lg
    if st.button("멜로디 장르 추천 받기") and lg:
        try:
            st.session_state.melody = genres.recommend_melody(lg["name"], get_retriever())
        except Exception as e:
            st.error(f"추천 실패: {e}")
    rec = st.session_state.get("melody")
    if rec:
        st.write(f"어울리는 장르: {', '.join(rec['fit'])}")
        st.write(f"상반되는 장르: {', '.join(rec['contrast'])}")
        st.caption(genres.DUMMY_NOTICE)
    ml = genre_picker("멜로디 장르", genres.MELODY_GENRES, "mg")
    st.session_state.melody_pick = ml
    for g, n in ((lg, "가사"), (ml, "멜로디")):
        if g and g["user_input"]:
            st.caption(f"{n} 장르: {g['label']}")


def structure_section() -> list[str]:
    """곡 구조 선택: 프리셋 또는 직접 구성(구간 칩 추가·순서 바꾸기). 고른 구간 목록을 돌려준다."""
    st.subheader("2. 곡 구조", help=sc.STRUCTURE_HELP)
    names = list(sc.PRESETS) + [sc.CUSTOM]
    pick = st.selectbox("구조 프리셋", names, key="structure_preset",
                        format_func=lambda n: f"{n}: {sc.short(sc.PRESETS[n])}" if n in sc.PRESETS else n)
    if pick != sc.CUSTOM:
        seq = sc.PRESETS[pick]
    else:
        seq = st.session_state.setdefault("structure_custom", list(sc.PRESETS[sc.DEFAULT_PRESET]))
        st.caption("구간 칩을 눌러 끝에 추가하고, 아래 목록에서 순서를 바꾸거나 뺍니다.")
        add = st.columns(len(sc.SECTIONS))
        for k, name in enumerate(sc.SECTIONS):
            if add[k].button(f"+ {name}", key=f"sec_add_{name}"):
                seq.append(name)
                st.rerun()
        tags = sc.to_tags(seq)
        for k, tag in enumerate(tags):
            r = st.columns([3, 0.6, 0.6, 0.6], vertical_alignment="center")
            r[0].markdown(f"{k + 1}. `{tag}`")
            if r[1].button(":material/arrow_upward:", key=f"sec_up_{k}", help="앞으로", type="tertiary"):
                st.session_state.structure_custom = sc.move(seq, k, -1)
                st.rerun()
            if r[2].button(":material/arrow_downward:", key=f"sec_dn_{k}", help="뒤로", type="tertiary"):
                st.session_state.structure_custom = sc.move(seq, k, +1)
                st.rerun()
            if r[3].button(":material/close:", key=f"sec_rm_{k}", help="빼기", type="tertiary"):
                st.session_state.structure_custom = seq[:k] + seq[k + 1:]
                st.rerun()
    st.caption(f"순서: {sc.short(seq)}")
    st.session_state.structure = list(seq)
    return list(seq)


def draft_section(store: SongStore, song: dict, mode_key: str, seq: list[str]):
    st.subheader("3. 초안")
    if mode_key != "ai":
        st.caption("아래 편집기에서 줄을 추가해 직접 씁니다.")
        if seq and st.button("선택한 구조대로 구간 태그 줄 넣기", help="편집기 끝에 " + ", ".join(sc.to_tags(seq)) + " 줄을 넣습니다."):
            if run_store(store.add_lines, song["id"], sc.to_tags(seq), USER, "구조 태그 추가",
                         ok="구간 태그 줄을 넣었습니다."):
                st.rerun()
        return
    topic = st.text_input("AI 초안 주제(선택)", key="topic")
    st.caption("노래 제목, 위에서 고른 가사 장르·멜로디 장르, 곡 구조를 반영해 초안을 씁니다.")
    if store.current(song["id"]):
        st.caption("AI 초안을 만들면 지금 행을 모두 지우고 새 초안으로 바꿉니다(지운 행은 기록에 남습니다).")
    if st.button("AI 초안 만들기"):
        try:
            # 초안도 Supervisor → 작사 코치로 맡긴다(가이드 검색은 코치 노드가 한다).
            ml = st.session_state.get("melody_pick")
            with st.spinner("코치가 초안을 쓰는 중…"):
                req = f"주제: {topic or '자유'}"
                if seq:  # 구간 태그 줄을 이 순서대로 넣게 한다
                    req += "\n곡 구조: 아래 순서대로 구간 태그 줄을 넣고 각 구간의 가사를 써라: " + ", ".join(sc.to_tags(seq))
                state = run_request("draft", req, melody_genre=ml["name"] if ml else "",
                                    llm=get_llm(), retriever=get_retriever(), context=song_context(song))
            texts = state["results"].get(COACH_AGENT, [])
            if run_store(store.replace_lines, song["id"], texts, COACH, "AI 초안", ok="AI 초안을 넣었습니다."):
                reset_text(all_lines=True)
                st.rerun()
        except Exception as e:  # 모델·검색 실패를 화면에 알린다
            st.error(f"AI 초안 실패: {e}")


def skey(song_id: int, line_id: str) -> str:
    return f"sel_{song_id}_{line_id}"


def move_bar(store: SongStore, sid: int, lines):
    """선택한 행(체크박스)을 한꺼번에 위·아래로 옮기는 막대. 선택은 이동 후에도 남아 여러 번 누를 수 있다.

    이동은 내용이 그대로라 행 버전은 남기지 않고, 전체저장 때 '행 이동'으로 기록된다.
    체크박스보다 먼저 그려지므로 선택 해제(체크박스 값 변경)를 여기서 할 수 있다.
    """
    picked = [ln.id for ln in lines if st.session_state.get(skey(sid, ln.id))]
    b = st.columns([2.2, 1, 1, 1], vertical_alignment="center")
    rows = [str(i) for i, ln in enumerate(lines, 1) if ln.id in picked]
    b[0].caption(f"선택: {', '.join(rows)}행" if rows else "행 앞 체크박스로 옮길 행을 고르세요(여러 개 가능)")
    for col, label, step in ((b[1], ":material/arrow_upward: 선택 행 위로", -1),
                             (b[2], ":material/arrow_downward: 선택 행 아래로", +1)):
        if col.button(label, key=f"move_{step}", disabled=not picked):
            if run_store(store.move_lines, sid, picked, step):
                st.rerun()
    if b[3].button("선택 해제", key="unselect", disabled=not picked):
        for lid in picked:
            st.session_state[skey(sid, lid)] = False
        st.rerun()


def editor_section(store: SongStore, song: dict, mode_key: str):
    st.subheader("4. 줄 단위 편집기")
    sid = song["id"]
    lines = store.current(sid)
    sync_widgets(sid, lines)
    move_bar(store, sid, lines)
    for i, ln in enumerate(lines, 1):
        c = st.columns([1, 4, 2.2, 0.6, 0.6, 0.6, 0.7], vertical_alignment="center")
        c[0].checkbox(f"{i}행", key=skey(sid, ln.id))
        c[1].text_input(f"{i}행", key=tkey(sid, ln.id), label_visibility="collapsed")
        dirty = typed(sid, ln) != ln.text
        label = "구간 태그" if ln.is_tag else f"{ratio_text(ln)} · {provenance_label(ln, mode_key)}"
        # 글자 0개 줄의 '-'가 Markdown 목록 기호로 바뀌지 않게 이스케이프한다.
        c[2].caption(("● 저장 안 됨 · " if dirty else "") + label.replace("-", "\\-", 1))
        if c[3].button(":material/save:", key=f"save_{ln.id}", help=f"{i}행 저장", type="tertiary"):
            if not dirty:
                st.toast(f"{i}행은 바뀐 내용이 없습니다.")
            elif run_store(store.save_line, sid, ln.id, typed(sid, ln), USER, ok=f"{i}행을 저장했습니다."):
                st.rerun()
        if c[4].button(":material/delete:", key=f"del_{ln.id}", help=f"{i}행 삭제", type="tertiary"):
            if run_store(store.delete_line, sid, ln.id, USER, ok=f"{i}행을 삭제했습니다."):
                st.rerun()
        if i < len(lines) and c[5].button(":material/merge:", key=f"mg_{ln.id}", help=f"{i}행과 {i + 1}행 합치기", type="tertiary"):
            if any(typed(sid, x) != x.text for x in lines[i - 1:i + 1]):
                st.error("합칠 두 행에 저장 안 된 편집이 있습니다. 먼저 저장하거나 취소하세요.")
            elif run_store(store.merge_with_next, sid, ln.id, USER, ok=f"{i}행과 {i + 1}행을 합쳤습니다."):
                reset_text(ln.id)
                st.rerun()
        if not ln.is_tag:  # 코치는 구간 태그 줄을 고치지 않는다
            row_coach(store, song, i, ln, lines, c[6])

    b = st.columns([1, 1, 1, 1.4, 1.2])
    if b[0].button("줄 추가"):
        if run_store(store.add_line, sid, "", USER):
            st.rerun()
    tag = b[1].selectbox("태그", [f"[{s}]" for s in sc.SECTIONS],
                         label_visibility="collapsed")
    if b[2].button("구간 태그 추가"):
        if run_store(store.add_line, sid, tag, USER):
            st.rerun()
    dirty_lines = [ln for ln in lines if typed(sid, ln) != ln.text]
    if b[3].button("저장 안 한 편집 취소"):
        reset_text(all_lines=True)
        st.rerun()
    if b[4].button("전체저장", type="primary"):
        commit_all(store, sid, lines, dirty_lines)

    pending = store.pending_changes(sid)
    if dirty_lines:
        st.warning(f"저장 안 된 행이 있습니다: {', '.join(f'{lines.index(x) + 1}행' for x in dirty_lines)} "
                   "(전체저장을 누르면 함께 저장됩니다)")
    if pending:
        st.info("전체저장 전 바뀐 행:\n" + "\n".join(f"- {describe_change(x)}" for x in pending))
    history_section(store, song, lines)


def commit_all(store: SongStore, sid: int, lines, dirty_lines):
    """저장 안 된 행을 행 버전으로 먼저 저장한 뒤 노래 버전을 새로 매긴다."""
    try:
        for ln in dirty_lines:
            store.save_line(sid, ln.id, typed(sid, ln), USER)
        ver = store.commit_song(sid, USER)
    except LyricError as e:
        st.error(str(e))
        return
    st.session_state.last_commit = ver
    st.rerun()


def history_section(store: SongStore, song: dict, lines):
    sid = song["id"]
    hist = store.song_history(sid)
    if st.session_state.pop("last_commit", None):
        st.success(f"전체저장 완료: '{song['title']}' v{hist[-1]['song_ver']}")
    # 최신 버전만 펼쳐 보이고 이전 버전은 접어 둔다(클릭하면 펼침).
    st.markdown(f"**노래 버전 기록** ({len(hist)}개)")
    if not hist:
        st.caption("아직 전체저장한 버전이 없습니다.")

    def head(v):
        return f"v{v['song_ver']} · {ACTOR_KO.get(v['actor'], v['actor'])} · {local_time(v['created_at'])}"

    def body(v):
        return "\n".join(f"- {describe_change(c)}" for c in v["changes"])
    if hist:
        with st.container(border=True):
            st.markdown(f"**{head(hist[-1])}** (최신)")
            st.markdown(body(hist[-1]))
    for v in reversed(hist[:-1]):
        with st.expander(head(v)):
            st.markdown(body(v))
    with st.expander("행 기록 · 되돌리기"):
        if not lines:
            st.caption("행이 없습니다.")
            return
        row = st.selectbox("행 선택", range(1, len(lines) + 1), format_func=lambda n: f"{n}행: {lines[n - 1].text}")
        ln = lines[row - 1]
        vers = store.line_history(sid, ln.id)
        for v in vers:
            txt = v["after"].text if v["after"] else "(삭제)"
            st.write(f"v{v['line_ver']} · {ACTOR_KO.get(v['actor'], v['actor'])} · {v['action']}: {txt}")
        choices = [v["line_ver"] for v in vers if v["after"] is not None and v["line_ver"] != vers[-1]["line_ver"]]
        if choices:
            ver = st.selectbox("되돌릴 행 버전", choices, format_func=lambda n: f"v{n}")
            if st.button("이 행을 선택한 버전으로 되돌리기"):
                if run_store(store.revert_line, sid, ln.id, ver, USER, ok=f"{row}행을 v{ver}로 되돌렸습니다."):
                    reset_text(ln.id)
                    st.rerun()


def row_coach(store: SongStore, song: dict, i: int, ln, lines, col):
    """행마다 붙는 코치 대화창. 요청은 이 행에만 적용되지만, 코치는 곡 정보와 전체 가사를 함께 본다."""
    sid, suggs = song["id"], st.session_state.setdefault("suggs", {})
    with col.popover(":material/chat:", help=f"{i}행 코치에게 요청", type="tertiary"):
        with st.form(f"coach_{ln.id}", border=False):
            req = st.text_input(f"{i}행 요청", placeholder="예: 더 따뜻하게", key=f"creq_{ln.id}")
            sent = st.form_submit_button("보내기")
        st.caption("저장된 내용 기준 · 곡 정보와 전체 가사를 함께 봅니다")
    if sent and req.strip():
        with st.spinner(f"코치가 {i}행을 보는 중…"):
            try:
                state = run_request("line_edit", f"{i}행({ln.id})만 고쳐라: {req}", lines=lines,
                                    llm=get_llm(), context=song_context(song))
                mine = [s for s in state["results"].get(COACH_AGENT, []) if s.line_id == ln.id]
                suggs[ln.id] = (mine[:1], state["notes"] if mine or state["notes"] else ["코치가 제안을 만들지 못했습니다."])
            except Exception as e:
                suggs[ln.id] = ([], [f"코치 요청 실패: {e}"])
    found, notes = suggs.get(ln.id, ([], []))
    for n in notes:
        st.caption(f"↳ {n}")
    for s in found:
        if s.status != sg.PENDING:
            st.caption(f"↳ 코치 제안 [{s.status}]: {s.new_text}")
            continue
        c = st.columns([0.6, 7, 1, 1])
        c[1].markdown(f"↳ 코치 제안: **{s.new_text}**")
        if c[2].button("수락", key=f"acc_{ln.id}"):
            if typed(sid, ln) != ln.text:
                st.error(f"{i}행에 저장 안 된 편집이 있습니다. 먼저 저장하거나 취소하세요.")
            else:
                ok, msg = sg.accept(s, store, sid)
                (st.toast if ok else st.warning)(msg)
                reset_text(ln.id)
                st.rerun()
        if c[3].button("거절", key=f"rej_{ln.id}"):
            sg.reject(s)
            st.rerun()


def export_section(store: SongStore, song: dict, mode_key: str):
    st.subheader("5. 내보내기")
    if st.button("내보내기"):
        lines = store.current(song["id"])
        msg = check_export(lines)
        if msg:
            st.error(msg)
        else:
            ml = st.session_state.get("melody_pick")
            with st.spinner("Suno 태그·뮤비 장면을 만드는 중…"):
                try:
                    state = run_request("export", "내보내기", lines=lines, melody_genre=ml["name"] if ml else "",
                                        llm=get_llm(), retriever=get_retriever())
                    st.session_state.export = build_export(
                        song["title"], lines, mode_key, state["results"].get(SUNO, ""),
                        state["results"].get(MV, []), store.song_history(song["id"]))
                    st.session_state.quality = score_quality(lines, st.session_state.get("topic", ""), get_llm())
                except Exception as e:
                    st.error(f"내보내기 실패: {e}")
            if st.session_state.get("export"):
                with st.spinner("장면 이미지를 그리는 중…"):
                    try:  # 장면 이미지는 덤이라 실패해도 내보내기 결과는 그대로 둔다
                        st.session_state.cover = run_request("cover", song["title"], lines=lines, llm=get_llm(),
                                                             context=song_context(song))["results"].get(MV, "")
                    except Exception:
                        st.session_state.cover = ""
    data = st.session_state.get("export")
    if data:
        if st.session_state.get("cover"):
            st.image(st.session_state.cover, caption=f"'{song['title']}' 장면 이미지 (AI가 SVG로 그림)",
                     use_container_width=True)
        else:
            st.caption("장면 이미지를 만들지 못했습니다.")
        qa = st.session_state.get("quality") or {}
        q = qa.get("score")
        # 참고용 점수: 실패(None)여도 내보내기 결과는 그대로 보여 준다. 물음표(help)에 채점 기준을 띄운다.
        st.caption(f"가사 품질 점수(참고용, 합격 여부와 무관): 운율 {q['rhyme']} · 주제 일치 {q['theme']}"
                   if q else "가사 품질 점수(참고용): 채점 실패 또는 없음", help=QUALITY_CRITERIA)
        if q and qa.get("reason"):
            st.caption(f"채점 근거: {qa['reason']}")
        if store.pending_changes(song["id"]):
            st.warning(f"마지막 전체저장(v{data['song_version']}) 이후 바뀐 행이 내보내기에 들어 있습니다. "
                       "파일 이름의 버전과 내용을 맞추려면 전체저장 후 다시 내보내세요.")
        st.markdown(to_markdown(data))
        c = st.columns(2)
        c[0].download_button("가사·태그·영상스크립트 다운로드(.md)", to_suno_markdown(data), mime="text/markdown",
                             file_name=export_filename(data, "_가사,태그,영상스크립트.md"))
        c[1].download_button("모든정보 json 다운로드", to_json(data), mime="application/json",
                             file_name=export_filename(data, ".json"))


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
    load_env()
    if "store" not in st.session_state:
        st.session_state.store = SongStore("checkpoints.sqlite")
    store = st.session_state.store
    song = song_section(store)
    if song is None:
        return
    mode = st.radio("시작 방식", ["AI 초안 모드", "직접 초안 모드"], horizontal=True)
    mode_key = "ai" if mode.startswith("AI") else "direct"
    genre_section()
    seq = structure_section()
    draft_section(store, song, mode_key, seq)
    editor_section(store, song, mode_key)
    export_section(store, song, mode_key)
    tool_section()


main()
