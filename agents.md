# MiniPjt 협업 규칙

사용자와 Claude가 함께 일하는 규칙을 적습니다. 새 규칙이 생기면 이 파일에 계속 추가합니다.

## 문서 관리
| 파일 | 담는 내용 |
|---|---|
| `agents.md` | 사용자와 Claude의 협업 규칙 (이 파일) |
| `SERVICE.md` | 서비스 스펙(강의 §3-3 템플릿 5개 절) + 부록: 함께 기획한 내용(목표, 기능, 요구사항, 결정 사항) |
| `history.md` | 채팅 내역 요약과 서브에이전트 작업 내역 |

- 대화에서 정한 기획 내용은 그때그때 `SERVICE.md`(부록의 결정 사항 표 등)에 반영합니다. (2026-11-27: 산출물 규약에 맞춰 service.md → SERVICE.md로 이름 변경)
- `history.md`에는 결정이 내려졌거나 파일 변경·작업 실행이 있었던 턴만 요청, 수행 내용, 결과를 날짜와 함께 추가합니다.
  - 용어 설명, 개념 질문, 소감처럼 결정이나 작업이 없는 가벼운 대화는 기록하지 않습니다. (2026-11-25 변경: 토큰과 응답 시간 절약)
- 서브에이전트를 쓰면 맡긴 작업, 사용한 에이전트 종류, 결과 요약을 `history.md`에 남깁니다.
- 새로운 협업 규칙이 정해지면 이 파일에 추가합니다.

## 소스 폴더 구조 규칙 (src/, 2026-11-27 도메인별로 재구성)
모든 소스 코드는 `src/` 안에 둡니다. 폴더는 기술 역할(utils, models 등)이 아니라 **에이전트의 도메인(기능) 단위**로 나눕니다.
실행할 때는 `src/`가 import 기준 경로입니다(`streamlit run src/app.py`, `uvicorn api:app --app-dir src`, 테스트·평가는 `src`를 sys.path에 넣음). 그래서 import는 `from lyrics.provenance import Line`처럼 도메인 폴더 이름부터 씁니다.

| 폴더·파일 | 역할 | 들어 있는 파일 |
|---|---|---|
| `src/app.py` | 진입점: Streamlit 화면 | 화면 구성만. 처리는 도메인 함수를 부른다 |
| `src/api.py` | 진입점: FastAPI `POST /query` | 요청·응답 스키마는 `qa/schemas.py`를 쓴다 |
| `src/shared/` | **여러 도메인이 함께 쓰는 것만**: LLM·임베딩 클라이언트 설정, `.env` 로드, LLM 응답 JSON 파싱, 벡터DB 설정, 경로 | `llm.py`, `llm_json.py`, `vectorstore.py`, `paths.py` |
| `src/lyrics/` | 가사 편집: 글자 단위 출처 계산, 노래·행 버전 저장소, 곡 구조 | `provenance.py`, `versions.py`, `structure.py` |
| `src/genres/` | 장르: 가사·멜로디 장르 목록과 가이드, 멜로디 추천, Chroma 장르 검색 | `catalog.py`, `retriever.py`, `schemas.py` |
| `src/coach/` | 작사 코치: 초안 쓰기, 줄 단위 제안 받기·검증·수락·거절 | `agent.py`, `suggestions.py`, `prompts.py`, `schemas.py` |
| `src/suno/` | Suno 스타일 입력란 태그 만들기 | `tags.py`, `prompts.py` |
| `src/mv/` | 뮤비 기획: 장면 목록, 장면 이미지(SVG), 도구 검색·추천 | `planning.py`, `search.py`, `prompts.py`, `schemas.py` |
| `src/export/` | 내보내기(Markdown·JSON·.md 파일 이름)와 가사 품질 점수 | `builder.py`, `quality.py`, `prompts.py` |
| `src/qa/` | 작사 Q&A 에이전트(`POST /query`): 가드, 도구, RAG, 도구 사용 루프 | `agent.py`, `guard.py`, `tools.py`, `knowledge.py`, `prompts.py`, `schemas.py` |
| `src/workflows/` | 여러 도메인을 묶는 흐름: 화면 앱의 LangGraph Supervisor | `studio.py` |

### 파일 배치 규칙
- **한 도메인의 실행 로직, 프롬프트, 입출력 스키마는 그 도메인 폴더에 함께** 둡니다.
  - 실행 로직: 도메인 이름에 맞는 모듈(`agent.py`, `planning.py`, `tags.py` 등)
  - 프롬프트 템플릿: `prompts.py`(프롬프트 문자열·조립 함수만, 모델 호출 없음)
  - 입출력 타입: `schemas.py`(dataclass·Pydantic·TypedDict·Callable 타입)
  - 파일이 하나뿐인 작은 도메인은 억지로 나누지 않습니다(예: `lyrics/`는 타입 `Line`을 `provenance.py`에 둠).
- `shared/`에는 **둘 이상의 도메인이 쓰는 공통 코드만** 넣습니다. 한 도메인만 쓰면 그 도메인 폴더에 둡니다.
- 모델은 `shared/llm.py`의 `default_llm()`·`default_embeddings()`로만 만들고, 함수 안에서만 부릅니다(모듈 최상단 생성 금지). 도메인 함수는 `llm=None`(또는 `model`) 인자로 모델을 받습니다. 테스트는 `shared.llm.default_llm`을 가짜로 바꿔 끼웁니다.
- 도메인끼리는 다른 도메인의 공개 함수·타입만 import합니다. 여러 도메인을 순서대로 묶는 흐름은 `workflows/`에 두고, 노드는 도메인 함수를 부르기만 합니다(프롬프트를 직접 쓰지 않음).
- 진입점(`app.py`, `api.py`)에는 화면·HTTP 처리만 두고 도메인 로직을 쓰지 않습니다.
- 데이터 파일은 `data/`, 평가는 `evaluation/`, 테스트는 `tests/`에 둡니다(`src/` 밖).
- 새 도메인을 만들면 이 표에 한 줄을 추가합니다.

## 상위 저장소 규칙
- 상위 폴더의 `AGENTS.md`(SDS AX 교육 저장소 작업 지침)를 함께 따릅니다.
  - 고정 기술 스택: Bedrock `us.anthropic.claude-sonnet-4-5-20250929-v1:0`, Titan 임베딩 v2, `us-east-1`, Chroma, SqliteSaver
  - 주석과 문서는 한국어로 상세하게 씁니다.
  - 실제 API 키는 커밋하지 않습니다.
