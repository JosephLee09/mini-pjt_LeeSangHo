"""노래·행 버전 저장 모듈 (checkpoints.sqlite 안의 별도 테이블).

화면·에이전트와 분리된 순수 파이썬 모듈이다. LLM을 호출하지 않는다.

구조 (2026-11-26 사용자 결정)
- '노래 제목'(songs)이 최상위다. 모든 행은 한 노래 제목 아래에 생성·변경·삭제·합치기된다.
- 행 버전(line_versions): 행마다 저장·제안 수락·되돌리기·추가·삭제·합치기 때 그 행의 버전이 1씩 쌓인다.
  행 단위로 이전 버전을 골라 되돌릴 수 있다(글자별 출처를 그대로 복원하고 새 행 버전으로 기록).
- 노래 버전(song_versions): '전체저장'을 누를 때만 새 번호가 매겨진다.
  직전 노래 버전 이후 어떤 행이 어떻게 바뀌었는지를 처음 → 마지막 값만 남겨 기록한다.
  예) 3행이 a → b → c → d로 행 저장을 여러 번 했어도 노래 버전 기록은 '3행: a → d' 한 줄이다.
- 지운 행은 현재 가사에서 빠지고 행 버전·노래 버전 기록에는 남는다.
- 모든 저장 동작은 하나의 트랜잭션이다. 중간에 실패하면 롤백되어 반쪽 기록이 남지 않는다.
- 입력 제한: 줄당 200자 초과, 100줄 초과는 저장 거부, 글자 0개뿐인 가사는 내보내기 거부.
- 이 테이블들은 LangGraph SqliteSaver 체크포인트 테이블과 별개다(같은 파일만 공유).
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from lyrics.provenance import Line, edit_line, is_countable, merge_lines, new_line

MAX_LINE_CHARS = 200
MAX_LINES = 100


class LyricError(ValueError):
    """화면에 알릴 거부 사유(메시지)를 담는 예외."""


def check_lines(lines: list[Line]) -> str | None:
    """저장 입력 제한 검사. 문제가 있으면 알림 메시지, 없으면 None."""
    if len(lines) > MAX_LINES:
        return f"전체 {MAX_LINES}줄을 넘을 수 없습니다. (현재 {len(lines)}줄)"
    for i, ln in enumerate(lines, 1):
        if len(ln.text) > MAX_LINE_CHARS:
            return f"줄당 {MAX_LINE_CHARS}자를 넘을 수 없습니다. ({i}행: {len(ln.text)}자)"
    return None


def check_export(lines: list[Line]) -> str | None:
    """내보내기 검사: 제한 위반이거나 글자가 0개뿐인 빈 가사면 알림 메시지."""
    msg = check_lines(lines)
    if msg:
        return msg
    if not any(is_countable(c) for ln in lines if not ln.is_tag for c, _ in ln.cells):
        return "가사가 비어 있어 내보낼 수 없습니다."
    return None


def diff_lines(prev: list[Line], now: list[Line]) -> list[dict]:
    """두 시점의 가사를 줄 ID로 짝지어 추가·변경·삭제만 뽑는다(중간 과정 없이 처음 → 마지막).

    row는 행 번호(1부터)다. 추가·변경은 지금 행 번호, 삭제는 이전 행 번호다.
    """
    old = {l.id: (i, l) for i, l in enumerate(prev, 1)}
    new = {l.id for l in now}
    out = []
    for i, l in enumerate(now, 1):
        if l.id not in old:
            out.append({"row": i, "line_id": l.id, "kind": "추가", "before": "", "after": l.text})
        elif old[l.id][1].text != l.text:
            out.append({"row": i, "line_id": l.id, "kind": "변경", "before": old[l.id][1].text, "after": l.text})
    out += [{"row": i, "line_id": lid, "kind": "삭제", "before": l.text, "after": ""}
            for lid, (i, l) in old.items() if lid not in new]
    # 순서 이동: 양쪽에 다 있는 행끼리의 상대 순서가 바뀐 행만 '이동'으로 남긴다(추가·삭제로 번호만 밀린 행은 제외).
    common_old = [l.id for l in prev if l.id in new]
    common_new = [l.id for l in now if l.id in old]
    rows_now = {l.id: (i, l) for i, l in enumerate(now, 1)}
    out += [{"row": rows_now[lid][0], "line_id": lid, "kind": "이동", "before": str(old[lid][0]),
             "after": rows_now[lid][1].text}
            for k, lid in enumerate(common_new) if common_old[k] != lid]
    return out


def describe_change(c: dict) -> str:
    """변경 기록 한 건을 사람이 읽는 문장으로 바꾼다."""
    if c["kind"] == "추가":
        return f"{c['row']}행 추가: {c['after']}"
    if c["kind"] == "삭제":
        return f"(이전 {c['row']}행) 삭제: {c['before']}"
    if c["kind"] == "이동":
        return f"행 이동: 이전 {c['before']}행 → {c['row']}행 ({c['after']})"
    return f"{c['row']}행: {c['before']} → {c['after']}"


def _dump(line: Line | None) -> str | None:
    if line is None:
        return None
    return json.dumps({"id": line.id, "cells": line.cells, "is_tag": line.is_tag, "origin": line.origin,
                       "got_coach": line.got_coach}, ensure_ascii=False)


def _load(raw: str | None) -> Line | None:
    if raw is None:
        return None
    d = json.loads(raw)
    return Line(d["id"], [tuple(c) for c in d["cells"]], d["is_tag"], d["origin"], d["got_coach"])


def _now() -> str:
    """현지 시각(시간대 표시 포함, 예: 2026-11-27T10:34:13+09:00)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def local_time(iso: str) -> str:
    """저장된 시각을 현지 시각 'YYYY-MM-DD HH:MM'으로. 예전에 UTC(+00:00)로 저장된 기록도 현지 시각으로 바꿔 보여 준다."""
    try:
        t = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return str(iso)[:16]
    if t.tzinfo is None:  # 시간대가 없으면 UTC로 본다(예전 기록 방식)
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone().strftime("%Y-%m-%d %H:%M")


class SongStore:
    """노래 제목 · 행 버전 · 노래 버전 저장소."""

    def __init__(self, db_path: str = "checkpoints.sqlite"):
        self.db_path = db_path
        self.fail_hook = None  # 테스트용: 트랜잭션 중간 실패를 흉내 내는 콜백
        with self._tx() as c:
            for ddl in (
                "CREATE TABLE IF NOT EXISTS songs (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " title TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)",
                # 현재 행 배치: 순서(pos)와 삭제 여부. 행 내용은 line_versions의 마지막 버전이다.
                "CREATE TABLE IF NOT EXISTS song_lines (song_id INTEGER NOT NULL, line_id TEXT NOT NULL,"
                " pos INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (song_id, line_id))",
                "CREATE TABLE IF NOT EXISTS line_versions (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " song_id INTEGER NOT NULL, line_id TEXT NOT NULL, line_ver INTEGER NOT NULL, actor TEXT NOT NULL,"
                " action TEXT NOT NULL, before TEXT, after TEXT, created_at TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS song_versions (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " song_id INTEGER NOT NULL, song_ver INTEGER NOT NULL, actor TEXT NOT NULL,"
                " snapshot TEXT NOT NULL, changes TEXT NOT NULL, created_at TEXT NOT NULL)",
            ):
                c.execute(ddl)

    # ── 내부 도구 ─────────────────────────────────────────────
    @contextmanager
    def _tx(self):
        """하나의 트랜잭션. 예외가 나면 전부 롤백한다."""
        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                yield conn
                if self.fail_hook:
                    self.fail_hook()
        finally:
            conn.close()

    def _line(self, c, song_id: int, line_id: str) -> Line | None:
        r = c.execute("SELECT after FROM line_versions WHERE song_id=? AND line_id=?"
                      " ORDER BY line_ver DESC LIMIT 1", (song_id, line_id)).fetchone()
        return _load(r[0]) if r else None

    def _current(self, c, song_id: int) -> list[Line]:
        ids = c.execute("SELECT line_id FROM song_lines WHERE song_id=? AND deleted=0 ORDER BY pos",
                        (song_id,)).fetchall()
        return [self._line(c, song_id, r[0]) for r in ids]

    def _version(self, c, song_id, line_id, actor, action, before: Line | None, after: Line | None) -> int:
        ver = c.execute("SELECT COALESCE(MAX(line_ver), 0) + 1 FROM line_versions WHERE song_id=? AND line_id=?",
                        (song_id, line_id)).fetchone()[0]
        c.execute("INSERT INTO line_versions(song_id, line_id, line_ver, actor, action, before, after, created_at)"
                  " VALUES (?,?,?,?,?,?,?,?)", (song_id, line_id, ver, actor, action, _dump(before), _dump(after), _now()))
        return ver

    def _add(self, c, song_id: int, text: str, actor: str, action: str) -> Line:
        nums = [int(r[0][1:]) for r in c.execute("SELECT line_id FROM song_lines WHERE song_id=?", (song_id,))
                if r[0][1:].isdigit()]
        pos = c.execute("SELECT COALESCE(MAX(pos), 0) + 1 FROM song_lines WHERE song_id=?", (song_id,)).fetchone()[0]
        line = new_line(f"L{max(nums, default=0) + 1}", text, actor)
        c.execute("INSERT INTO song_lines(song_id, line_id, pos) VALUES (?,?,?)", (song_id, line.id, pos))
        self._version(c, song_id, line.id, actor, action, None, line)
        return line

    def _check(self, c, song_id: int) -> None:
        msg = check_lines(self._current(c, song_id))
        if msg:
            raise LyricError(msg)  # 트랜잭션 안에서 던지므로 롤백된다

    def _get(self, c, song_id: int, line_id: str) -> Line:
        r = c.execute("SELECT deleted FROM song_lines WHERE song_id=? AND line_id=?", (song_id, line_id)).fetchone()
        if r is None or r[0]:
            raise LyricError(f"없는 행입니다. ({line_id})")
        return self._line(c, song_id, line_id)

    # ── 노래 제목 ─────────────────────────────────────────────
    def create_song(self, title: str) -> int:
        title = title.strip()
        if not title:
            raise LyricError("노래 제목을 입력하세요.")
        try:
            with self._tx() as c:
                return c.execute("INSERT INTO songs(title, created_at) VALUES (?,?)", (title, _now())).lastrowid
        except sqlite3.IntegrityError:
            raise LyricError(f"이미 있는 노래 제목입니다. ({title})") from None

    def songs(self) -> list[dict]:
        with self._tx() as c:
            return [{"id": r[0], "title": r[1]} for r in c.execute("SELECT id, title FROM songs ORDER BY id")]

    # ── 행 동작 (모두 행 버전을 남긴다) ───────────────────────
    def current(self, song_id: int) -> list[Line]:
        """지금 가사(행 순서대로, 지운 행 제외). 각 행은 그 행의 마지막 버전이다."""
        with self._tx() as c:
            return self._current(c, song_id)

    def add_line(self, song_id: int, text: str, actor: str, action: str = "추가") -> Line:
        return self.add_lines(song_id, [text], actor, action)[0]

    def add_lines(self, song_id: int, texts: list[str], actor: str, action: str = "추가") -> list[Line]:
        """여러 행을 끝에 한 번에 추가한다(곡 구조 태그 줄 넣기 등). 하나의 트랜잭션이라 100줄을 넘으면 하나도 안 들어간다."""
        with self._tx() as c:
            lines = [self._add(c, song_id, t, actor, action) for t in texts]
            self._check(c, song_id)
            return lines

    def save_line(self, song_id: int, line_id: str, text: str, actor: str, action: str = "편집") -> int | None:
        """행 내용을 바꿔 새 행 버전을 남긴다. 내용이 같으면 기록하지 않고 None."""
        with self._tx() as c:
            before = self._get(c, song_id, line_id)
            if before.text == text:
                return None
            ver = self._version(c, song_id, line_id, actor, action, before, edit_line(before, text, actor))
            self._check(c, song_id)
            return ver

    def delete_line(self, song_id: int, line_id: str, actor: str) -> None:
        with self._tx() as c:
            before = self._get(c, song_id, line_id)
            c.execute("UPDATE song_lines SET deleted=1 WHERE song_id=? AND line_id=?", (song_id, line_id))
            self._version(c, song_id, line_id, actor, "삭제", before, None)

    def move_lines(self, song_id: int, line_ids: list[str], step: int) -> None:
        """선택한 행들을 한 칸 위(step=-1)·아래(+1)로 옮긴다. 내용은 그대로라 행 버전은 남기지 않는다.

        떨어져 있는 행도 각자 한 칸씩 움직이고, 붙어 있는 행은 덩어리로 함께 움직인다.
        맨 위(아래)에 닿은 행과 그 행에 붙은 선택 행은 그 자리에 머문다. 하나도 못 움직이면 거부한다.
        """
        with self._tx() as c:
            ids = [l.id for l in self._current(c, song_id)]
            sel = set(line_ids) & set(ids)
            if not sel:
                raise LyricError("옮길 행을 먼저 선택하세요.")
            order = range(len(ids)) if step < 0 else range(len(ids) - 1, -1, -1)
            moved = False
            for i in order:
                j = i + step
                if ids[i] in sel and 0 <= j < len(ids) and ids[j] not in sel:
                    ids[i], ids[j] = ids[j], ids[i]
                    moved = True
            if not moved:
                raise LyricError("더 옮길 수 없습니다.")
            for pos, lid in enumerate(ids, 1):  # 지운 행은 순서 계산에서 빠지므로 남은 행만 다시 번호를 매긴다
                c.execute("UPDATE song_lines SET pos=? WHERE song_id=? AND line_id=?", (pos, song_id, lid))

    def merge_with_next(self, song_id: int, line_id: str, actor: str) -> None:
        """이 행과 바로 다음 행을 합친다. 글자별 출처를 그대로 옮기고 다음 행은 삭제로 기록한다."""
        with self._tx() as c:
            lines = self._current(c, song_id)
            i = next((k for k, l in enumerate(lines) if l.id == line_id), None)
            if i is None or i + 1 >= len(lines):
                raise LyricError("합칠 다음 행이 없습니다.")
            a, b = lines[i], lines[i + 1]
            self._version(c, song_id, a.id, actor, f"합치기(+{b.id})", a, merge_lines(a, b))
            c.execute("UPDATE song_lines SET deleted=1 WHERE song_id=? AND line_id=?", (song_id, b.id))
            self._version(c, song_id, b.id, actor, f"합치기(→{a.id})", b, None)
            self._check(c, song_id)

    def replace_lines(self, song_id: int, texts: list[str], actor: str, action: str) -> list[Line]:
        """지금 행을 모두 지우고 새 행들로 바꾼다(AI 초안용). 하나의 트랜잭션이다."""
        with self._tx() as c:
            for ln in self._current(c, song_id):
                c.execute("UPDATE song_lines SET deleted=1 WHERE song_id=? AND line_id=?", (song_id, ln.id))
                self._version(c, song_id, ln.id, actor, action, ln, None)
            lines = [self._add(c, song_id, t, actor, action) for t in texts]
            self._check(c, song_id)
            return lines

    def line_history(self, song_id: int, line_id: str) -> list[dict]:
        """한 행의 버전 기록(오래된 순)."""
        with self._tx() as c:
            rows = c.execute("SELECT line_ver, actor, action, before, after, created_at FROM line_versions"
                             " WHERE song_id=? AND line_id=? ORDER BY line_ver", (song_id, line_id)).fetchall()
        return [{"line_ver": r[0], "actor": r[1], "action": r[2], "before": _load(r[3]), "after": _load(r[4]),
                 "created_at": r[5]} for r in rows]

    def revert_line(self, song_id: int, line_id: str, line_ver: int, actor: str) -> int:
        """행을 고른 행 버전의 내용으로 되돌린다. 글자별 출처를 그대로 복원하고 새 행 버전으로 기록한다."""
        with self._tx() as c:
            before = self._get(c, song_id, line_id)
            r = c.execute("SELECT after FROM line_versions WHERE song_id=? AND line_id=? AND line_ver=?",
                          (song_id, line_id, line_ver)).fetchone()
            if r is None or r[0] is None:
                raise LyricError(f"되돌릴 수 없는 버전입니다. ({line_id} v{line_ver})")
            return self._version(c, song_id, line_id, actor, f"되돌리기(v{line_ver})", before, _load(r[0]))

    # ── 노래 버전 (전체저장) ──────────────────────────────────
    def _last_snapshot(self, c, song_id: int) -> list[Line]:
        r = c.execute("SELECT snapshot FROM song_versions WHERE song_id=? ORDER BY song_ver DESC LIMIT 1",
                      (song_id,)).fetchone()
        return [_load(json.dumps(d)) for d in json.loads(r[0])] if r else []

    def pending_changes(self, song_id: int) -> list[dict]:
        """마지막 전체저장 이후 바뀐 행(처음 → 마지막 값만)."""
        with self._tx() as c:
            return diff_lines(self._last_snapshot(c, song_id), self._current(c, song_id))

    def commit_song(self, song_id: int, actor: str) -> int:
        """전체저장: 새 노래 버전 번호를 매기고 바뀐 행 기록을 남긴다. 바뀐 행이 없으면 거부."""
        with self._tx() as c:
            now = self._current(c, song_id)
            changes = diff_lines(self._last_snapshot(c, song_id), now)
            if not changes:
                raise LyricError("마지막 전체저장 이후 바뀐 행이 없습니다.")
            ver = c.execute("SELECT COALESCE(MAX(song_ver), 0) + 1 FROM song_versions WHERE song_id=?",
                            (song_id,)).fetchone()[0]
            snap = json.dumps([json.loads(_dump(l)) for l in now], ensure_ascii=False)
            c.execute("INSERT INTO song_versions(song_id, song_ver, actor, snapshot, changes, created_at)"
                      " VALUES (?,?,?,?,?,?)", (song_id, ver, actor, snap,
                                                json.dumps(changes, ensure_ascii=False), _now()))
            return ver

    def song_history(self, song_id: int) -> list[dict]:
        """노래 버전 기록(오래된 순). changes는 diff_lines 형식이다."""
        with self._tx() as c:
            rows = c.execute("SELECT song_ver, actor, snapshot, changes, created_at FROM song_versions"
                             " WHERE song_id=? ORDER BY song_ver", (song_id,)).fetchall()
        return [{"song_ver": r[0], "actor": r[1],
                 "lines": [_load(json.dumps(d)) for d in json.loads(r[2])],
                 "changes": json.loads(r[3]), "created_at": r[4]} for r in rows]
