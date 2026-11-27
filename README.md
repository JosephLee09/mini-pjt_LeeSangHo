# 미니 PJT: 작사 코치 (Lyric Coach)

## 무엇을 푸나
AI와 함께 가사를 쓰면 어디까지가 내 작사인지 증명할 근거가 남지 않고, 장르·Suno 태그·곡 구조·뮤비 준비 정보도 따로 찾아야 합니다. 작사 코치는 **글자 단위 출처 기록과 함께 가사를 다듬고**, 작사 질문에 **근거 문서를 붙여 답하는** 개인 창작자용 에이전트입니다.

- 서비스 스펙: [SERVICE.md](SERVICE.md)
- 인-아웃 세트: [evaluation/test_queries.csv](evaluation/test_queries.csv) (20문항: positive 8 · negative 4 · edge 5 · guardrail 3)
- 평가 리포트: [1차](evaluation/round1_report.md) · [2차](evaluation/round2_report.md)

## 활용한 패턴 (Day 1~7)
| # | 패턴 | Day | 어떻게 활용 |
|---|---|---|---|
| 1 | LCEL chain (Pydantic 구조화 출력) | Day 1 | 입력 가드 `prompt \| llm.with_structured_output(GuardVerdict)`, 평가 심사자 `Judgement` |
| 2 | ReAct (도구 자율 선택) | Day 3 | `bind_tools`로 도구 4개를 붙이고 모델이 고르게 하는 도구 루프(최대 4회) |
| 3 | RAG (하이브리드 검색·재순위) | Day 2 | Chroma 벡터 + BM25(글자 2-gram)를 RRF로 합쳐 상위 3개 |
| 4 | 도구 다중 | Day 4 | 한 질의에 `recommend_melody` + `retrieve_guides` 결합(예: CCM 곡 Suno 태그) |
| 6 | 가드레일 | Day 5 | 프롬프트 인젝션·기존 곡 가사 베끼기·출처 조작 거절(규칙 → LLM 판정), 개인정보 마스킹 |
| 7 | HITL (사람 승인) | Day 5 | 화면 앱에서 코치 제안은 사용자가 '수락'해야 가사에 적용되고 그때 행 버전이 남음 |
| 8 | 미들웨어 (마스킹) | Day 5 | 입력·trace·출력에서 전화번호·주민번호·이메일을 가림 |
| 9 | Multi-Agent Supervisor | Day 6 | 화면 앱: Supervisor가 작사 코치 / Suno 태그 / 뮤비 기획 담당에게 위임(LangGraph) |
| 11 | Observability · Trace | Day 7 | 모든 응답에 단계별 trace(입력·출력·ms). `LANGSMITH_TRACING=true`면 LangSmith에도 기록 |
| 12 | 평가 (RAGAS · LLM-as-Judge) | Day 7 | `evaluation/run_eval.py`: 인-아웃 판정 + RAGAS 4지표, 라운드 비교·재채점 |

필수(1·3·11·12)를 포함해 10개를 적용했습니다.

## 아키텍처
```
                POST /query {"question"}                     Streamlit 화면 (src/app.py)
                        │                                   노래 제목 → 행 편집·버전 → 코치 → 내보내기
                        ▼                                            │
 ① mask_pii ── 전화·주민번호·이메일 가림                    LangGraph Supervisor (src/workflows/studio.py)
 ② guard ───── 규칙 → (애매하면) LCEL 구조화 판정 ──거절──▶ 정해진 거절 답      ├ 작사 코치
 ③ ReAct 루프 ─ Claude Sonnet 4.5 + bind_tools                                 ├ Suno 태그 담당
     ├ retrieve_guides ─┐                                                       └ 뮤비 기획 담당
     ├ recommend_melody │  근거 → contexts
     ├ get_song_structure│                      Chroma(./chroma_db, sds_policies) + BM25 → RRF
     └ search_mv_tools ─┘  (교체 가능한 검색 인터페이스, 지금은 고정 결과)
 ④ output_check ─ 답의 개인정보 다시 가림
                        ▼
 {"answer", "contexts":[{doc_id,text}], "trace":[{step,input,output,ms}]}
```
- 고정 스택: Bedrock `us.anthropic.claude-sonnet-4-5-20250929-v1:0`, 임베딩 `amazon.titan-embed-text-v2:0`, `us-east-1`, Chroma, 버전 기록은 `checkpoints.sqlite`
- 근거 데이터: `data/genre_guides.json`(가사 장르 12개), `data/guides/*.md`(Suno 태그·곡 구조·작사 기초·저작권/출처·뮤비 제작, 18개 절). 모두 교육용 더미 데이터이며 바뀐 조각만 다시 임베딩합니다.

## 실행 방법
```bash
pip install -r requirements.txt
# .env 에 AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION=us-east-1 (커밋 금지)

./run.sh api        # POST /query → http://localhost:8000 (Swagger: /docs)
./run.sh app        # Streamlit 화면 → http://localhost:8501
./run.sh test       # 자동 테스트 93개 (실제 LLM 호출 없음, 가짜 모델)
./run.sh eval 2     # 2차 자체 평가 (실제 Bedrock 호출, 비용 발생)
```
```bash
curl -X POST localhost:8000/query -H "Content-Type: application/json" -d '{"question": "K-pop형 곡 구조 알려줘"}'
```
Docker(선택): `docker build -t lyric-coach .` → `docker run --rm -p 8000:8000 --env-file .env lyric-coach`

## RAGAS 평가 결과
2차(개선 후) · 근거가 있는 14문항 평균 · 공식 `ragas` 0.4.4, 채점 모델도 고정 스택(Sonnet 4.5 + Titan v2)
- context_recall: 0.96
- context_precision: 0.73
- faithfulness: 0.77
- answer_relevancy: 0.53

| 지표 | 1차 | 2차 | 변화 |
|---|---|---|---|
| context_recall | 0.92 | 0.96 | +0.04 |
| context_precision | 0.81 | 0.73 | −0.08 |
| faithfulness | 0.63 | 0.77 | **+0.13** |
| answer_relevancy | 0.54 | 0.53 | −0.01 |

## 인-아웃 세트 통과율 (자체 평가)
- 1차 (Day 9 종료): 16 / 20 통과
- 2차 (Day 10 개선 후): 17 / 20 통과 (85%, guardrail 3/3)
- 개선폭: +1 건 (주요 개선 사항: 근거 엄수·도구 선택 규칙 프롬프트, 하이브리드 검색, 구조 도구의 구간 역할 근거, 채점기에 기준 답 제공)
  - 공정 비교: 1차 답변을 2차 채점기로 다시 채점하면 17/20이라 **에이전트 개선만의 통과 수 변화는 +0**입니다. 대신 도구 누락(5·15번)이 해결되고 faithfulness가 +0.13 올랐으며, 13·16번이 회귀했습니다. 자세한 내용은 [2차 리포트](evaluation/round2_report.md).

## 트라이앤에러 회고
- **시도했지만 실패한 접근 · 왜 실패했는가**
  - ragas 기본 설정으로 Bedrock을 채점 모델로 쓰자 모든 지표가 '생성 미완료' 예외로 비었습니다. ragas는 OpenAI식 종료 신호(`stop`)만 알아서 Bedrock의 `end_turn`을 미완료로 봤기 때문입니다. → 종료 판정 함수를 직접 넘겨 해결
  - 1차 채점에서 정상 답(1번)이 '목록에 없는 장르'로 떨어졌습니다. 심사자 LLM이 앱의 장르 목록을 몰랐기 때문입니다. → 심사자에게 도메인 사실·기준 답을 주고, 1차 답변도 같은 채점기로 재채점해 비교
  - '근거 밖 팁 금지' 규칙은 faithfulness를 올렸지만 13번(메탈 조합 주의점)을 회귀시켰습니다. 근거 문서에 그 내용이 없어서 답이 짧아진 것으로, 프롬프트가 아니라 **데이터 공백** 문제였습니다.
  - 개인정보 마스킹을 `\b` 단어 경계로 짰더니 '010-1234-5678로'처럼 조사가 붙은 번호를 놓쳤습니다(한글도 단어 문자라 경계가 생기지 않음). → 숫자 경계(앞뒤가 숫자가 아님)로 수정, 테스트로 고정
- **최종 채택한 접근 · 왜 그것으로 갔는가**
  - 가드는 **규칙 먼저, 애매하면 LLM 판정**: 명백한 공격은 LLM 호출 없이 0초에 막고(18~20번 0.0초), 우회 표현만 LLM이 봅니다.
  - 검색은 **벡터 + BM25 하이브리드(RRF)**: '7번', 'Love you'처럼 문서에 그대로 있는 표현은 BM25가, 의미가 비슷한 질문은 벡터가 잡습니다.
  - 근거 문서 ID를 절 단위(`파일#절번호`)로 두고 **바뀐 조각만 다시 임베딩**: 문서를 고쳐도 재시작이 0.4초 안팎입니다.
- **남은 한계 · 향후 개선 방향**
  - faithfulness 0.77로 목표 0.80에 0.03 못 미칩니다. → 상반 장르 조합·장르별 태그 예시 문서 보강, 답변 전 근거 항목 체크리스트(Reflexion) 단계
  - context_precision이 하이브리드 도입 후 0.73으로 내려갔습니다. → RRF 뒤 LLM 재순위
  - 뮤비 도구 검색은 고정 결과(더미)입니다. 검색 인터페이스(`SearchProvider`)만 실제 API로 바꾸면 됩니다.
  - 가사 한 줄 다듬기 같은 창작 답은 RAGAS(faithfulness·precision)로 재기 어렵습니다. 별도 품질 지표가 필요합니다.

## 핵심 코드 위치
- `src/qa/agent.py:27` — 메인 에이전트(마스킹 → 가드 → ReAct 도구 루프 → 출력 점검, trace 기록)
- `src/qa/guard.py:35` — 가드(규칙 + LCEL 구조화 판정), `src/qa/guard.py:17` — 개인정보 마스킹
- `src/qa/prompts.py` — 시스템 프롬프트·가드 프롬프트·거절 문구, `src/qa/schemas.py` — 가드 판정·API 스키마
- `src/qa/tools.py:26` — 도메인 도구 4개(`retrieve_guides`, `recommend_melody`, `get_song_structure`, `search_mv_tools`)
- `src/qa/knowledge.py:77` — RAG 파이프라인(문서 동기화, 하이브리드 검색), `src/qa/knowledge.py:67` — BM25 + RRF
- `src/api.py:30` — `POST /query` (표준 API 규약)
- `src/workflows/studio.py:108` — 화면 앱의 LangGraph Supervisor 멀티 에이전트(노드는 coach·suno·mv 도메인 함수 호출)
- `src/lyrics/versions.py:120` — 노래 제목·행 버전·노래 버전 저장소
- `src/shared/llm.py` — LLM·임베딩 클라이언트(고정 스택) 한 곳 관리
- 폴더별 역할과 파일 배치 규칙: [agents.md](agents.md) '소스 폴더 구조 규칙'
- `evaluation/run_eval.py` — 자체 평가(인-아웃 판정 `judge`, RAGAS `run_ragas`)
