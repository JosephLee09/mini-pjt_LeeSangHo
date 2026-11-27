"""내보내기 모듈: 화면(Markdown)과 JSON 파일 다운로드용 내용을 만든다.

Streamlit 화면과 에이전트에서 분리된 순수 파이썬 모듈이다.
담는 내용: Suno 붙여넣기용 가사(구간 태그 포함), 쉼표로 나열한 스타일 태그,
뮤비 장면 목록과 장면별 영상 프롬프트, 줄별 출처 비율, 노래 버전 이력(전체저장마다 바뀐 행: 처음 → 마지막).

내려받는 파일 두 개 (2026-11-26 사용자 결정)
- 전체 내용 JSON: '노래제목_v버전_yyyymmddhhmmss.json' (생성일시를 시분초까지 담음)
- Suno 가사·스타일 태그·뮤비 장면만 모은 Markdown: '노래제목_v버전_yyyymmddhhmmss_가사,태그,영상스크립트.md'
- 버전은 마지막 전체저장 번호다(전체저장 전이면 v0).
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from lyrics.provenance import Line, provenance_label, ratio_text, song_label, song_ratio
from lyrics.versions import LyricError, check_export, describe_change, local_time


def suno_lyrics(lines: list[Line]) -> str:
    """Suno 붙여넣기용 가사. 구간 태그 줄을 그대로 포함한다."""
    return "\n".join(ln.text for ln in lines)


def export_filename(data: dict, suffix: str = "") -> str:
    """'노래제목_v버전_yyyymmddhhmmss{suffix}'. 시각은 내보낸 시각(created_at)이라 같은 버전을 여러 번 내보내도 겹치지 않는다.

    Windows 파일 이름에 쓸 수 없는 문자는 '_'로 바꾼다.
    """
    safe = re.sub(r'[\\/:*?"<>|]', "_", data["title"]).strip() or "노래"
    stamp = re.sub(r"\D", "", data["created_at"])  # '2026-11-26 15:04:31' → '20261126150431'
    return f"{safe}_v{data['song_version']}_{stamp}{suffix}"


def build_export(title: str, lines: list[Line], mode: str, style_tags: str, scenes: list[dict],
                 history: list[dict]) -> dict:
    """내보내기 딕셔너리(JSON 파일의 내용). 빈 가사·입력 제한 위반이면 LyricError.

    scenes: [{"scene": 장면 설명, "prompt": 영상 프롬프트}, ...]
    history: SongStore.song_history() 결과(노래 버전별 바뀐 행).
    """
    msg = check_export(lines)
    if msg:
        raise LyricError(msg)
    return {
        "title": title,
        "song_version": history[-1]["song_ver"] if history else 0,
        "created_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),  # 내보낸 시각(현지 시각)
        "suno_lyrics": suno_lyrics(lines),
        "suno_style_tags": style_tags,
        "mv_scenes": scenes,
        "line_provenance": [
            {"row": i, "line_id": ln.id, "text": ln.text, "is_tag": ln.is_tag,
             "user_ratio": ratio_text(ln), "label": provenance_label(ln, mode)}
            for i, ln in enumerate(lines, 1)],
        # 곡 전체 합계: 구간 태그 줄을 뺀 모든 글자 기준
        "song_provenance": {"user_ratio": "-" if song_ratio(lines) is None else f"{song_ratio(lines)}%",
                            "label": song_label(lines)},
        "version_history": [
            {"song_version": v["song_ver"], "actor": v["actor"], "created_at": v["created_at"],
             "changes": v["changes"]}
            for v in history],
    }


def to_json(data: dict) -> str:
    """JSON 파일 다운로드용 문자열."""
    return json.dumps(data, ensure_ascii=False, indent=2)


def _suno_and_scenes(data: dict) -> list[str]:
    """Suno 가사·스타일 태그·뮤비 장면 부분(화면과 .md 파일이 함께 쓴다)."""
    out = ["## Suno 가사", "```", data["suno_lyrics"], "```", "",
           "## Suno 스타일 태그", data["suno_style_tags"], "", "## 뮤비 장면"]
    for i, s in enumerate(data["mv_scenes"], 1):
        out += [f"{i}. {s['scene']}", f"   - 영상 프롬프트: {s['prompt']}"]
    return out


def to_suno_markdown(data: dict) -> str:
    """'가사,태그,영상스크립트.md' 내려받기용: Suno 가사·스타일 태그·뮤비 장면만 담는다."""
    head = [f"# {data['title']} (v{data['song_version']})", f"생성일시: {data['created_at']}", ""]
    return "\n".join(head + _suno_and_scenes(data))


def to_markdown(data: dict) -> str:
    """Markdown 화면용 문자열(전체 내용)."""
    out = [f"# {data['title']} (v{data['song_version']})", f"생성일시: {data['created_at']}", ""]
    out += _suno_and_scenes(data)
    out += ["", "## 줄별 출처", "| 행 | 가사 | 사용자 비율 | 표시 |", "|---|---|---|---|"]
    for p in data["line_provenance"]:
        out.append(f"| {p['row']} | {p['text']} | {p['user_ratio']} | {p['label']} |")
    sp = data["song_provenance"]
    out.append(f"| **전체** | **곡 전체** | **{sp['user_ratio']}** | **{sp['label']}** |")
    out += ["", "## 노래 버전 이력"]
    for v in data["version_history"]:
        out.append(f"- v{v['song_version']} ({local_time(v['created_at'])})")
        out += [f"  - {describe_change(c)}" for c in v["changes"]]
    return "\n".join(out)
