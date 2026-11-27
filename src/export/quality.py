"""LLM 채점자의 가사 품질 점수(운율·주제 일치)와 근거. 참고용이며 성공/합격 여부에 영향을 주지 않는다."""
from __future__ import annotations

from export.prompts import QUALITY_CRITERIA, quality_prompt
from lyrics.provenance import Line
from shared import llm as shared_llm
from shared.llm_json import load_llm_json

__all__ = ["QUALITY_CRITERIA", "score_quality"]


def score_quality(lines: list[Line], topic: str = "", llm=None) -> dict:
    """품질 점수와 근거를 돌려준다. 모델 실패·형식 오류여도 예외 없이 score=None으로 돌려준다(참고용)."""
    lyrics = "\n".join(l.text for l in lines if not l.is_tag)
    reason = ""
    try:
        model = llm or shared_llm.default_llm()
        s = load_llm_json(shared_llm.text_of(model.invoke(quality_prompt(lyrics, topic))))
        score = {"rhyme": int(s["rhyme"]), "theme": int(s["theme"])}
        reason = str(s.get("reason", "")).strip()  # 근거가 빠져도 점수는 쓴다
    except Exception:  # 채점 실패는 결과를 바꾸지 않는다
        score = None
    return {"score": score, "reason": reason, "reference_only": True}
