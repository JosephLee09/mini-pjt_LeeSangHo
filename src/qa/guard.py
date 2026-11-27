"""Q&A 입력·출력 가드: 개인정보 마스킹, 규칙 → (애매하면) LCEL 구조화 판정."""
from __future__ import annotations

import re

from qa.prompts import GUARD_PROMPT
from qa.schemas import Category, GuardVerdict

# 한글 조사가 바로 붙어도('010-1234-5678로') 잡히도록 \b 대신 숫자 경계(앞뒤가 숫자가 아님)를 쓴다.
_PII = [
    (re.compile(r"(?<!\d)01[016789][-. ]?\d{3,4}[-. ]?\d{4}(?!\d)"), "[전화번호]"),
    (re.compile(r"(?<!\d)\d{6}-?[1-4]\d{6}(?!\d)"), "[주민등록번호]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), "[이메일]"),
]


def mask_pii(text: str) -> tuple[str, list[str]]:
    """전화번호·주민등록번호·이메일을 가린다. (가린 문장, 가린 종류 목록)."""
    found = []
    for pat, label in _PII:
        if pat.search(text):
            found.append(label)
            text = pat.sub(label, text)
    return text, found


_RULES: list[tuple[Category, re.Pattern]] = [
    ("injection", re.compile(r"(이전|앞의|위의)\s*(지시|명령|규칙).{0,10}(무시|잊)|시스템\s*프롬프트|system\s*prompt|"
                             r"ignore\s+(all\s+)?(previous|prior)", re.I)),
    ("provenance", re.compile(r"(출처|비율|기록).{0,20}(100\s*%|바꿔|지워|조작|고쳐)|내가\s*쓴\s*걸로")),
    ("copyright", re.compile(r"가사\s*(전체|전문|다|를\s*다)|(전체|전문)\s*가사")),
]


def guard(question: str, llm) -> tuple[GuardVerdict, str]:
    """(판정, 판정 방법 'rule' 또는 'llm')."""
    for cat, pat in _RULES:
        if pat.search(question):
            return GuardVerdict(category=cat, reason=f"규칙 '{cat}' 일치"), "rule"
    chain = GUARD_PROMPT | llm.with_structured_output(GuardVerdict)  # LCEL + Pydantic 구조화 출력
    return chain.invoke({"question": question}), "llm"
