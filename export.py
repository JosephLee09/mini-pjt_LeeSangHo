"""내보내기 모듈: 화면(Markdown)과 JSON 파일 다운로드용 내용을 만든다.

Streamlit 화면과 에이전트에서 분리된 순수 파이썬 모듈이다.
담는 내용: Suno 붙여넣기용 가사(구간 태그 포함), 쉼표로 나열한 스타일 태그,
뮤비 장면 목록과 장면별 영상 프롬프트, 줄별 출처 비율, 버전 이력.
"""
from __future__ import annotations

import json

from provenance import Line, provenance_label, ratio_text
from versions import LyricError, check_export


def suno_lyrics(lines: list[Line]) -> str:
    """Suno 붙여넣기용 가사. 구간 태그 줄을 그대로 포함한다."""
    return "\n".join(ln.text for ln in lines)


def build_export(lines: list[Line], mode: str, style_tags: str, scenes: list[dict],
                 history: list[dict]) -> dict:
    """내보내기 딕셔너리(JSON 파일의 내용). 빈 가사·입력 제한 위반이면 LyricError.

    scenes: [{"scene": 장면 설명, "prompt": 영상 프롬프트}, ...]
    history: VersionStore.history() 결과(변경 전후 포함).
    """
    msg = check_export(lines)
    if msg:
        raise LyricError(msg)
    return {
        "suno_lyrics": suno_lyrics(lines),
        "suno_style_tags": style_tags,
        "mv_scenes": scenes,
        "line_provenance": [
            {"line_id": ln.id, "text": ln.text, "is_tag": ln.is_tag,
             "user_ratio": ratio_text(ln), "label": provenance_label(ln, mode)}
            for ln in lines],
        "version_history": [
            {"version": v["version"], "actor": v["actor"], "action": v["action"],
             "line_ids": v["line_ids"], "created_at": v["created_at"],
             "before": [{"id": l.id, "text": l.text, "cells": l.cells} for l in v["before"]],
             "after": [{"id": l.id, "text": l.text, "cells": l.cells} for l in v["after"]]}
            for v in history],
    }


def to_json(data: dict) -> str:
    """JSON 파일 다운로드용 문자열."""
    return json.dumps(data, ensure_ascii=False, indent=2)


def to_markdown(data: dict) -> str:
    """Markdown 화면용 문자열."""
    out = ["# 작사 코치 내보내기", "", "## Suno 가사", "```", data["suno_lyrics"], "```", "",
           "## Suno 스타일 태그", data["suno_style_tags"], "", "## 뮤비 장면"]
    for i, s in enumerate(data["mv_scenes"], 1):
        out += [f"{i}. {s['scene']}", f"   - 영상 프롬프트: {s['prompt']}"]
    out += ["", "## 줄별 출처", "| 줄 ID | 가사 | 사용자 비율 | 표시 |", "|---|---|---|---|"]
    for p in data["line_provenance"]:
        out.append(f"| {p['line_id']} | {p['text']} | {p['user_ratio']} | {p['label']} |")
    out += ["", "## 버전 이력", "| 버전 | 주체 | 동작 | 대상 줄 | 시각 |", "|---|---|---|---|---|"]
    for v in data["version_history"]:
        out.append(f"| {v['version']} | {v['actor']} | {v['action']} | "
                   f"{', '.join(v['line_ids'])} | {v['created_at']} |")
    return "\n".join(out)
