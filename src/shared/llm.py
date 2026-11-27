"""LLM·임베딩 클라이언트 설정(고정 스택). 모든 도메인이 여기서만 모델을 만든다.

- LLM: Bedrock `us.anthropic.claude-sonnet-4-5-20250929-v1:0`, 임베딩: `amazon.titan-embed-text-v2:0`, 리전 `us-east-1`
- 모델은 함수를 부를 때만 만든다(모듈을 불러오기만 해서는 만들지 않음). 각 도메인 함수는 `llm=None` 인자로
  가짜 모델을 꽂을 수 있고, None이면 `default_llm()`을 부른다. 테스트는 이 함수를 바꿔 끼워 실호출을 막는다.
- AWS 키는 .env(현재 폴더부터 위로 찾음)에서 읽고, 코드·저장소에는 두지 않는다.
"""
from __future__ import annotations

MODEL_ID = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
EMBED_MODEL_ID = "amazon.titan-embed-text-v2:0"
REGION = "us-east-1"


def load_env() -> None:
    """AWS 키를 .env에서 읽는다. python-dotenv가 없으면 OS 환경 변수만 쓴다."""
    try:
        from dotenv import find_dotenv, load_dotenv
    except ImportError:
        return
    load_dotenv(find_dotenv(usecwd=True))


def default_llm(**kwargs):
    """실제 Bedrock 채팅 모델(ChatBedrockConverse). kwargs는 temperature 등 추가 설정."""
    from langchain_aws import ChatBedrockConverse
    return ChatBedrockConverse(model=MODEL_ID, region_name=REGION, **kwargs)


def default_embeddings():
    """실제 Titan v2 임베딩(1024차원)."""
    from langchain_aws import BedrockEmbeddings
    return BedrockEmbeddings(model_id=EMBED_MODEL_ID, region_name=REGION)


def text_of(out) -> str:
    """모델 응답(AIMessage 또는 문자열)에서 글자만 꺼낸다. Bedrock은 내용 블록 목록으로 줄 때도 있다."""
    c = getattr(out, "content", out)
    if isinstance(c, list):
        return "".join(b.get("text", "") for b in c if isinstance(b, dict))
    return str(c)
