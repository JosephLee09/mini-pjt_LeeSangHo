"""LLM 응답에서 JSON을 읽는 공통 유틸리티(코치 제안, 뮤비 장면, 품질 점수가 함께 쓴다)."""
from __future__ import annotations

import json
import re

_FENCE_RE = re.compile(r"```[a-zA-Z]*\s*(.*?)\s*```", re.S)


def load_llm_json(raw):
    """LLM 응답의 JSON을 읽는다. Claude가 자주 붙이는 ```json ... ``` 코드 블록이 있으면 첫 블록만 읽는다.

    코드 블록 뒤에 '평가 근거' 같은 설명을 덧붙여도 받아들인다(실제 Bedrock 응답에서 확인).
    형식이 틀리면 ValueError/TypeError를 그대로 낸다(호출한 쪽이 거부 처리).
    """
    text = str(raw)
    m = _FENCE_RE.search(text)
    return json.loads(m.group(1) if m else text)
