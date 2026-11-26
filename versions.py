"""가사 버전 저장 모듈 (checkpoints.sqlite 안의 별도 버전 테이블).

화면·에이전트와 분리된 순수 파이썬 모듈이다. LLM을 호출하지 않는다.
- 저장(사용자 편집·코치 제안 수락·되돌리기)마다 버전 1건을 쌓는다.
  버전에는 변경 전/후 내용(줄별 텍스트 + 글자별 주체), 수정 주체, 대상 줄 ID, 동작 종류, 시각이 남는다.
- 버전 INSERT는 하나의 트랜잭션이다. 중간에 실패하면 롤백되어 반쪽 버전이 남지 않는다.
- 지운 줄은 최종본(after)에서 빠지고 before/이전 버전에는 남는다.
- 되돌리기는 이전 버전의 글자별 출처를 그대로 복원하고, 결과를 새 버전으로 저장한다.
- 입력 제한: 줄당 200자 초과, 100줄 초과는 저장 거부, 글자 0개뿐인 가사는 내보내기 거부.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from provenance import Line, is_countable

MAX_LINE_CHARS = 200
MAX_LINES = 100


class LyricError(ValueError):
    """화면에 알릴 거부 사유(메시지)를 담는 예외."""


def check_lines(lines: list[Line]) -> str | None:
    """저장 입력 제한 검사. 문제가 있으면 알림 메시지, 없으면 None."""
    if len(lines) > MAX_LINES:
        return f"전체 {MAX_LINES}줄을 넘을 수 없습니다. (현재 {len(lines)}줄)"
    for ln in lines:
        if len(ln.text) > MAX_LINE_CHARS:
            return f"줄당 {MAX_LINE_CHARS}자를 넘을 수 없습니다. (줄 {ln.id}: {len(ln.text)}자)"
    return None


def check_export(lines: list[Line]) -> str | None:
    """내보내기 검사: 제한 위반이거나 글자가 0개뿐인 빈 가사면 알림 메시지."""
    msg = check_lines(lines)
    if msg:
        return msg
    if not any(is_countable(c) for ln in lines if not ln.is_tag for c, _ in ln.cells):
        return "가사가 비어 있어 내보낼 수 없습니다."
    return None


def _dump(lines: list[Line]) -> str:
    return json.dumps([{"id": l.id, "cells": l.cells, "is_tag": l.is_tag, "origin": l.origin,
                        "got_coach": l.got_coach} for l in lines], ensure_ascii=False)


def _load(raw: str) -> list[Line]:
    return [Line(d["id"], [tuple(c) for c in d["cells"]], d["is_tag"], d["origin"], d["got_coach"])
            for d in json.loads(raw)]


class VersionStore:
    """checkpoints.sqlite의 lyric_versions 테이블(SqliteSaver 체크포인트 테이블과 별개)."""

    def __init__(self, db_path: str = "checkpoints.sqlite"):
        self.db_path = db_path
        self.fail_hook = None  # 테스트용: 트랜잭션 중간 실패를 흉내 내는 콜백
        with self._conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS lyric_versions (
                version INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL,
                line_ids TEXT NOT NULL, before TEXT NOT NULL, after TEXT NOT NULL, created_at TEXT NOT NULL)""")

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        return c

    def save(self, before: list[Line], after: list[Line], actor: str, action: str,
             line_ids: list[str]) -> int:
        """버전 1건을 저장하고 번호를 돌려준다. 제한 위반이면 LyricError, 실패 시 롤백."""
        msg = check_lines(after)
        if msg:
            raise LyricError(msg)
        conn = self._conn()
        try:
            with conn:  # 하나의 트랜잭션: 예외가 나면 자동 롤백
                cur = conn.execute(
                    "INSERT INTO lyric_versions(actor, action, line_ids, before, after, created_at)"
                    " VALUES (?,?,?,?,?,?)",
                    (actor, action, json.dumps(line_ids), _dump(before), _dump(after),
                     datetime.now(timezone.utc).isoformat()))
                if self.fail_hook:
                    self.fail_hook()
                return cur.lastrowid
        finally:
            conn.close()

    def history(self) -> list[dict]:
        """전체 버전 이력(변경 전후 포함), 오래된 순."""
        conn = self._conn()
        try:
            rows = conn.execute("SELECT * FROM lyric_versions ORDER BY version").fetchall()
        finally:
            conn.close()
        return [{"version": r["version"], "actor": r["actor"], "action": r["action"],
                 "line_ids": json.loads(r["line_ids"]), "before": _load(r["before"]),
                 "after": _load(r["after"]), "created_at": r["created_at"]} for r in rows]

    def latest(self) -> list[Line]:
        """마지막으로 저장된 가사(없으면 빈 목록)."""
        h = self.history()
        return h[-1]["after"] if h else []

    def revert(self, version: int, actor: str) -> int:
        """저장된 version의 최종본을 글자별 출처 그대로 복원하고 새 버전으로 기록한다."""
        target = next((v for v in self.history() if v["version"] == version), None)
        if target is None:
            raise LyricError(f"버전 {version}이(가) 없습니다.")
        return self.save(self.latest(), target["after"], actor, "되돌리기",
                         [l.id for l in target["after"]])
