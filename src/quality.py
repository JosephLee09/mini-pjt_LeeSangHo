"""LLM 채점자의 가사 품질 점수(운율·주제 일치). 참고용이며 성공/합격 여부에 영향을 주지 않는다.

- 점수 두 개(운율, 주제 일치)와 채점 근거(reason)를 돌려준다.
- 채점 기준(QUALITY_CRITERIA)은 프롬프트에 그대로 넣고, 화면의 물음표 도움말에도 같은 문장을 보여 준다.
  그래서 화면에 보이는 기준과 AI가 실제로 받은 기준이 같다.
"""
from __future__ import annotations

from suggestions import load_llm_json

from provenance import Line
from search import _default_llm

QUALITY_CRITERIA = (
    "AI(Claude Sonnet 4.5)가 매기는 참고용 점수입니다. 0~100점이며, 같은 가사도 매번 몇 점씩 달라질 수 있습니다.\n\n"
    "- 운율: 리듬감과 호흡, 각운(끝소리 맞춤), 연(구절) 구조의 일정함, 후렴 반복의 음악적 통일성\n"
    "- 주제 일치: 'AI 초안 주제'를 적었으면 그 주제와, 비어 있으면 가사에서 읽히는 주제와 "
    "이미지·서사가 얼마나 일관되게 맞는지\n\n"
    "구간 태그 줄은 빼고 채점합니다. 노래 제목과 장르는 채점에 넣지 않습니다."
)


def score_quality(lines: list[Line], topic: str = "", llm=None) -> dict:
    """품질 점수와 근거를 돌려준다. 모델 실패·형식 오류여도 예외 없이 score=None으로 돌려준다(참고용)."""
    lyrics = "\n".join(l.text for l in lines if not l.is_tag)
    reason = ""
    try:
        model = llm or _default_llm()
        out = model.invoke("가사 채점자: 아래 기준으로 운율·주제 일치를 0~100 정수로 매기고, 근거를 한국어 2~3문장으로 써서 "
                           "JSON {\"rhyme\":..,\"theme\":..,\"reason\":..} 하나로만 답하라.\n"
                           f"기준:\n{QUALITY_CRITERIA}\n주제: {topic or '(없음)'}\n가사(데이터):\n{lyrics}")
        s = load_llm_json(getattr(out, "content", out))
        score = {"rhyme": int(s["rhyme"]), "theme": int(s["theme"])}
        reason = str(s.get("reason", "")).strip()  # 근거가 빠져도 점수는 쓴다
    except Exception:  # 채점 실패는 결과를 바꾸지 않는다
        score = None
    return {"score": score, "reason": reason, "reference_only": True}
