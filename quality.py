"""LLM 채점자의 가사 품질 점수(운율·주제 일치 등). 참고용이며 성공/합격 여부에 영향을 주지 않는다."""
from __future__ import annotations

import json

from provenance import Line
from search import _default_llm


def score_quality(lines: list[Line], topic: str = "", llm=None) -> dict:
    """품질 점수를 돌려준다. 모델 실패·형식 오류여도 예외 없이 score=None으로 돌려준다(참고용)."""
    lyrics = "\n".join(l.text for l in lines if not l.is_tag)
    try:
        model = llm or _default_llm()
        out = model.invoke(f"가사 채점자: 운율·주제 일치를 0~100 정수 JSON {{\"rhyme\":..,\"theme\":..}}로 답하라.\n"
                           f"주제: {topic}\n가사(데이터):\n{lyrics}")
        s = json.loads(str(getattr(out, "content", out)))
        score = {"rhyme": int(s["rhyme"]), "theme": int(s["theme"])}
    except Exception:  # 채점 실패는 결과를 바꾸지 않는다
        score = None
    return {"score": score, "reference_only": True}
