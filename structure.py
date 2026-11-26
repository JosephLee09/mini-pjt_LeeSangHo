"""곡 구조(구간 순서) 모듈. 화면·에이전트와 분리된 순수 파이썬 모듈이며 LLM을 호출하지 않는다.

- 초안 단계 앞에서 프리셋을 고르거나 구간 칩으로 직접 구성한다(2026-11-26 사용자 요청).
- 구조는 구간 이름 목록(예: ["Verse", "Chorus", ...])으로 다룬다.
  - 구간 태그 줄로 바꿀 때 Verse만 번호를 붙인다: [Verse 1], [Verse 2]. 나머지는 반복돼도 같은 태그다.
  - 짧은 표기: V1–Pre–C–V2–… (Verse→V번호, Pre-Chorus→Pre, Chorus→C)
"""
from __future__ import annotations

SECTIONS = ["Intro", "Verse", "Pre-Chorus", "Chorus", "Bridge", "Outro"]
CUSTOM = "직접 구성"

PRESETS: dict[str, list[str]] = {
    "표준 팝": ["Verse", "Chorus", "Verse", "Chorus", "Bridge", "Chorus", "Outro"],
    "K-pop형": ["Verse", "Pre-Chorus", "Chorus", "Verse", "Pre-Chorus", "Chorus", "Bridge", "Chorus", "Outro"],
    "짧은 곡": ["Verse", "Chorus", "Verse", "Chorus", "Outro"],
    "발라드/서사형": ["Verse", "Verse", "Chorus", "Bridge", "Chorus", "Outro"],
}
DEFAULT_PRESET = "표준 팝"

_SHORT = {"Pre-Chorus": "Pre", "Chorus": "C"}

STRUCTURE_HELP = (
    "곡을 어떤 구간 순서로 쓸지 정합니다. AI 초안은 이 순서대로 구간 태그([Verse 1] 등)를 달아 씁니다. "
    "직접 초안 모드에서는 이 순서대로 구간 태그 줄을 한 번에 넣을 수 있습니다.\n\n"
    "**구간**\n"
    "- Intro(인트로): 곡의 시작. 분위기를 여는 짧은 부분\n"
    "- Verse(벌스, V1·V2): 이야기를 풀어 가는 부분. 절마다 가사가 달라짐\n"
    "- Pre-Chorus(프리코러스, Pre): 후렴 직전에 긴장을 끌어올리는 짧은 다리\n"
    "- Chorus(코러스·후렴, C): 핵심 메시지. 같은 가사로 반복되는 부분\n"
    "- Bridge(브리지): 후반에 한 번, 분위기를 바꿔 마지막 후렴을 살리는 부분\n"
    "- Outro(아웃트로): 곡을 마무리하는 부분\n\n"
    "**프리셋**\n"
    "- 표준 팝(기본): V1–C–V2–C–Bridge–C–Outro\n"
    "- K-pop형: 후렴 앞마다 Pre-Chorus를 넣어 고조시키는 구성\n"
    "- 짧은 곡: Bridge 없이 짧게 끝나는 구성\n"
    "- 발라드/서사형: Verse 두 개로 이야기를 충분히 쌓은 뒤 후렴\n"
    "- 직접 구성: 구간 칩을 추가하고 순서를 바꿔 직접 만듦"
)


def to_tags(seq: list[str]) -> list[str]:
    """구간 목록을 구간 태그 줄로 바꾼다. Verse만 등장 순서대로 번호를 붙인다."""
    out, n = [], 0
    for s in seq:
        if s == "Verse":
            n += 1
            out.append(f"[Verse {n}]")
        else:
            out.append(f"[{s}]")
    return out


def short(seq: list[str]) -> str:
    """짧은 표기(V1–C–V2–…). 빈 목록이면 '(비어 있음)'."""
    out, n = [], 0
    for s in seq:
        if s == "Verse":
            n += 1
            out.append(f"V{n}")
        else:
            out.append(_SHORT.get(s, s))
    return "–".join(out) or "(비어 있음)"


def move(seq: list[str], i: int, step: int) -> list[str]:
    """i번째 구간을 step(-1: 앞으로, +1: 뒤로)만큼 옮긴 새 목록. 범위를 벗어나면 그대로."""
    j = i + step
    if not (0 <= i < len(seq) and 0 <= j < len(seq)):
        return list(seq)
    out = list(seq)
    out[i], out[j] = out[j], out[i]
    return out
