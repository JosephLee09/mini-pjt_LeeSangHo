"""뮤비 기획 실행 로직: 장면 목록·영상 프롬프트 만들기, 노래 제목이 들어간 장면 이미지(SVG) 그리기."""
from __future__ import annotations

import html
import re

from mv.prompts import cover_prompt, scenes_prompt
from shared.llm import text_of
from shared.llm_json import load_llm_json

_SVG_RE = re.compile(r"<svg\b.*?</svg>", re.S | re.I)
# 화면에 그리는 LLM 출력이므로 스크립트·이벤트 속성·외부 링크(내부 #참조 제외)가 있으면 버린다.
_UNSAFE_SVG_RE = re.compile(r"<script|<foreignObject|\son\w+\s*=|(?:href|src)\s*=\s*[\"'](?!#)", re.I)


def make_scenes(model, lyrics: str) -> list[dict]:
    """가사로 장면 목록 [{"scene", "prompt"}]을 만든다. 형식이 틀린 응답은 빈 목록."""
    out = text_of(model.invoke(scenes_prompt(lyrics)))
    try:
        return [s for s in load_llm_json(out) if isinstance(s, dict) and "scene" in s and "prompt" in s]
    except (TypeError, ValueError):
        return []


def clean_svg(raw: str, title: str) -> str:
    """LLM 응답에서 SVG 한 개를 꺼낸다. 위험한 내용이면 빈 문자열. 제목이 빠졌으면 아래쪽에 제목 글자를 덧붙인다."""
    m = _SVG_RE.search(str(raw))
    if not m or _UNSAFE_SVG_RE.search(m.group(0)):
        return ""
    svg, t = m.group(0), html.escape(title)
    if title not in svg and t not in svg:
        end = svg.lower().rfind("</svg>")
        svg = (svg[:end] + f'<text x="50%" y="92%" text-anchor="middle" font-size="48" font-family="sans-serif" '
               f'fill="#ffffff" stroke="#000000" stroke-width="1">{t}</text></svg>')
    return svg


def make_cover(model, title: str, lyrics: str, context: str = "") -> str:
    """노래 제목이 들어간 장면 이미지 SVG. 실패·위험하면 빈 문자열."""
    return clean_svg(text_of(model.invoke(cover_prompt(title, lyrics, context))), title)
