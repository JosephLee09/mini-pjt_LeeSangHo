"""줄별 출처(글자 단위) 계산 모듈.

화면(Streamlit)·에이전트와 분리된 순수 파이썬 모듈이다. 외부 의존성이 없고 LLM을 호출하지 않는다.

확정 규칙
- 글자(음절)마다 '마지막으로 입력한 주체'(사용자/코치)를 기록한다.
- 글자 = 공백·문장부호를 뺀 문자 1개. 한글은 음절, 영어는 알파벳, 숫자는 숫자 1개. (유니코드 범주 L*, N*)
- 사용자 비율 = 사용자 글자 수 / 줄 글자 수, 정수 퍼센트로 반올림(0.5는 올림).
- 편집 시 이전 글자와 새 글자의 대응은 음절 단위 LCS로 정한다. 남은 글자는 이전 주체를 유지하고
  새 글자는 이번 편집 주체의 글자다. LCS가 여러 개여도 항상 같은 결과가 나오도록 결정적으로 고른다.
- 구간 태그 줄([Verse] 등)은 비율·표시에서 제외한다. 글자 0개 줄의 비율은 '-'로 표시한다.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

USER = "user"    # 사용자
COACH = "coach"  # 코치(AI)

_TAG_RE = re.compile(r"^\s*\[[^\[\]]+\]\s*$")


def is_tag_text(text: str) -> bool:
    """'[Verse]' 처럼 줄 전체가 대괄호 구간 태그인지 판정한다."""
    return bool(_TAG_RE.match(text))


def is_countable(ch: str) -> bool:
    """글자로 세는 문자인지: 문자(L*)·숫자(N*)만 센다. 공백·문장부호는 제외."""
    return unicodedata.category(ch)[0] in ("L", "N")


@dataclass
class Line:
    """가사 한 줄. cells는 (문자, 주체) 목록이며 공백·문장부호도 원문 복원을 위해 보관한다."""

    id: str                                   # 바뀌지 않는 고정 줄 ID
    cells: list[tuple[str, str]] = field(default_factory=list)
    is_tag: bool = False                      # 구간 태그 줄 여부
    origin: str = USER                        # 줄을 처음 쓴 주체 (AI 초안 줄이면 COACH)
    got_coach: bool = False                   # 코치 제안(수정)을 받은 적이 있는가

    @property
    def text(self) -> str:
        return "".join(c for c, _ in self.cells)


def new_line(line_id: str, text: str, actor: str, got_coach: bool | None = None) -> Line:
    """새 줄: 모든 글자가 작성 주체의 글자다(100%)."""
    return Line(line_id, [(c, actor) for c in text], is_tag_text(text), actor,
                actor == COACH if got_coach is None else got_coach)


def _lcs_pairs(a: str, b: str) -> list[tuple[int, int]]:
    """a, b의 LCS 대응 (a 인덱스, b 인덱스) 목록. 앞에서부터 일치 우선으로 결정적으로 고른다."""
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            dp[i][j] = dp[i + 1][j + 1] + 1 if a[i] == b[j] else max(dp[i + 1][j], dp[i][j + 1])
    i = j = 0
    pairs = []
    while i < n and j < m:
        if a[i] == b[j]:
            pairs.append((i, j)); i += 1; j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:  # 동점이면 항상 이전 쪽을 건너뛴다
            i += 1
        else:
            j += 1
    return pairs


def edit_line(line: Line, new_text: str, actor: str) -> Line:
    """줄 내용을 바꾼 새 Line을 돌려준다(원본 불변). 남은 글자는 이전 주체 유지, 새 글자는 actor."""
    old_idx = [k for k, (c, _) in enumerate(line.cells) if is_countable(c)]
    new_idx = [k for k, c in enumerate(new_text) if is_countable(c)]
    pairs = _lcs_pairs("".join(line.cells[k][0] for k in old_idx), "".join(new_text[k] for k in new_idx))
    kept = {new_idx[j]: line.cells[old_idx[i]][1] for i, j in pairs}
    cells = [(c, kept.get(k, actor)) for k, c in enumerate(new_text)]
    return Line(line.id, cells, is_tag_text(new_text), line.origin,
                line.got_coach or (actor == COACH and new_text != line.text))


def merge_lines(a: Line, b: Line) -> Line:
    """두 줄을 합친다. 글자별 출처를 그대로 옮기며 ID·출처 성격은 앞 줄을 따른다."""
    return Line(a.id, a.cells + b.cells, False, a.origin, a.got_coach or b.got_coach)


def user_chars(line: Line) -> tuple[int, int]:
    """(사용자 글자 수, 전체 글자 수)."""
    cs = [w for c, w in line.cells if is_countable(c)]
    return cs.count(USER), len(cs)


def user_ratio(line: Line) -> int | None:
    """사용자 비율(정수 %). 구간 태그 줄·글자 0개 줄은 None."""
    if line.is_tag:
        return None
    u, n = user_chars(line)
    return None if n == 0 else (200 * u + n) // (2 * n)  # 반올림(0.5 올림)


def song_ratio(lines: list[Line]) -> int | None:
    """곡 전체 사용자 비율(정수 %): 구간 태그 줄을 뺀 모든 줄의 사용자 글자 수 / 전체 글자 수. 글자가 없으면 None."""
    u = n = 0
    for ln in lines:
        if not ln.is_tag:
            a, b = user_chars(ln)
            u, n = u + a, n + b
    return None if n == 0 else (200 * u + n) // (2 * n)


def song_label(lines: list[Line]) -> str:
    """곡 전체 표시: 'AI 제안 xx%, 사용자 수정 yy%' (yy = 곡 전체 사용자 비율)."""
    r = song_ratio(lines)
    return "-" if r is None else f"AI 제안 {100 - r}%, 사용자 수정 {r}%"


def ratio_text(line: Line) -> str:
    """비율 표시: 숫자 % 또는 '-'. 구간 태그 줄은 빈 문자열."""
    if line.is_tag:
        return ""
    r = user_ratio(line)
    return "-" if r is None else f"{r}%"


def provenance_label(line: Line, mode: str) -> str:
    """앱이 자동으로 정하는 출처 표시 문구. mode: 'ai'(AI 초안) 또는 'direct'(직접 초안)."""
    if line.is_tag:
        return ""
    r = user_ratio(line)
    if r is None:
        return "-"
    if line.origin == COACH:
        return f"AI 제안 {100 - r}%, 사용자 수정 {r}%"  # 2026-11-26 사용자 결정: AI 비율을 앞에 표시
    if mode == "ai":
        return "사용자 작성 100%" if r == 100 else f"사용자 작성 · AI 수정 {100 - r}%"
    return f"사용자 작성 · AI 수정 {100 - r}%" if line.got_coach else "사용자 작성"
