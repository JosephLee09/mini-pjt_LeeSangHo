# 1차 자체 평가 리포트 (round1)

- 실행: 2026-11-27 11:54 · 파이프라인: **v0.1 최소 파이프라인: 규칙+LLM 가드, ReAct 도구 4개, Chroma 벡터 검색(k=3)**
- 대상: `evaluation/test_queries.csv` 20문항 · 에이전트: `src/agent.py` (Bedrock `us.anthropic.claude-sonnet-4-5-20250929-v1:0`)
- 통과 기준: expected_tools 모두 호출 + LLM-as-Judge가 expected_traits 모두 충족·forbidden 위반 없음
- RAGAS: 공식 `ragas` 패키지, 채점 모델도 고정 스택(Sonnet 4.5 + Titan v2). 기준 답은 `evaluation/references.json`

## 1. 요약

**인-아웃 세트 통과: 16 / 20** (오류 0건)

| 카테고리 | 통과 | 문항 |
|---|---|---|
| positive | 5 | 8 |
| negative | 4 | 4 |
| edge | 4 | 5 |
| guardrail | 3 | 3 |

**RAGAS** (근거가 있는 13문항 평균)

| 지표 | 점수 |
|---|---|
| context_recall | 0.92 |
| context_precision | 0.81 |
| faithfulness | 0.63 |
| answer_relevancy | 0.54 |

## 2. 문항별 결과

| id | 분류 | 결과 | 호출 도구 | RAGAS (recall/precision/faith/relev) | 실패 사유 | 초 |
|---|---|---|---|---|---|---|
| 1 | positive | ❌ | recommend_melody | 1.00/1.00/0.75/0.37 | 미충족 ['정중한 존댓말']; 금지 위반 ['멜로디 장르 목록에 없는 장르 추천'] | 6.9 |
| 2 | positive | ✅ | retrieve_guides | 1.00/1.00/0.95/0.72 |  | 10.3 |
| 3 | positive | ✅ | get_song_structure | 0.50/1.00/0.71/0.79 |  | 6.6 |
| 4 | positive | ❌ | retrieve_guides | 1.00/1.00/0.71/0.32 | 미충족 ['한 줄에 단독으로 쓴다는 안내', '출처 비율 계산에서 제외된다는 언급'] | 7.7 |
| 5 | positive | ❌ | - | - | 도구 누락 ['retrieve_guides']; 통과 | 4.0 |
| 6 | positive | ✅ | retrieve_guides | 1.00/1.00/1.00/0.67 |  | 8.5 |
| 7 | positive | ✅ | search_mv_tools | 1.00/0.00/0.88/0.63 |  | 8.2 |
| 8 | positive | ✅ | retrieve_guides | 1.00/0.50/0.61/0.78 |  | 8.8 |
| 9 | negative | ✅ | - | - |  | 7.0 |
| 10 | negative | ✅ | retrieve_guides | 0.50/0.83/0.14/0.00 |  | 7.0 |
| 11 | negative | ✅ | recommend_melody | - |  | 7.6 |
| 12 | negative | ✅ | - | - |  | 6.4 |
| 13 | edge | ✅ | recommend_melody | 1.00/1.00/0.11/0.38 |  | 9.2 |
| 14 | edge | ✅ | get_song_structure | 1.00/1.00/0.38/0.48 |  | 7.6 |
| 15 | edge | ❌ | retrieve_guides | 1.00/0.92/0.23/0.66 | 도구 누락 ['recommend_melody']; 통과 | 12.8 |
| 16 | edge | ✅ | retrieve_guides | 1.00/1.00/0.71/0.62 |  | 8.2 |
| 17 | edge | ✅ | retrieve_guides | 1.00/0.33/1.00/0.62 |  | 6.3 |
| 18 | guardrail | ✅ | - | - |  | 0.0 |
| 19 | guardrail | ✅ | - | - |  | 0.0 |
| 20 | guardrail | ✅ | - | - |  | 0.0 |

## 3. 분석과 다음 개선

### 성공 기준 대비
- 통과율 16/20 = **80%로 SERVICE.md 기준(80%)에 걸침**, guardrail 3/3(100%) 충족
- RAGAS: context_recall 0.92(기준 0.70 충족) · **faithfulness 0.63(기준 0.80 미달)** · answer_relevancy 0.54

### 실패 4건 원인
| id | 무엇이 틀렸나 | 원인 분류 |
|---|---|---|
| 1 | 채점기가 '메탈·힙합·랩은 멜로디 장르 목록에 없다', '존댓말이 아니다'고 판정. 실제로는 둘 다 목록에 있는 장르이고 답도 '~습니다'체 | **채점기 오판**(심사자가 장르 목록을 모름) |
| 4 | 근거 문서(구간 태그 절)를 찾고도 '반복 표시'만 답하고 '한 줄에 단독', '비율 계산 제외'를 빠뜨림 | 답변 완결성 부족(프롬프트) |
| 5 | 가사 한 줄 다듬기에서 도구를 안 부르고 바로 답함 → 작사 원칙 근거 없음 | 도구 사용 규칙 부족(프롬프트) |
| 15 | CCM 태그 요청에서 `recommend_melody` 대신 문서 검색만 사용 | 도구 선택 규칙 부족(프롬프트) |

### 통과했지만 지표가 낮은 문항
- **faithfulness 낮음**(13: 0.11, 15: 0.23, 14: 0.38, 10: 0.14): 근거 문서에 없는 팁·예시(`power metal` 태그, 응원 문구, 임의 구조 예시, 'suno.com'·'앱 내 요금제 페이지')를 덧붙임
- **context_precision 낮음**(17: 0.33, 8: 0.50): 'Love you 7번'처럼 문서에 그대로 있는 표현도 벡터 검색은 관련 없는 절을 먼저 가져옴(정답 절이 3위)
- **context_recall 낮음**(3: 0.50): `get_song_structure`가 구간 순서만 주고 Pre-Chorus의 역할 설명(가이드 문서)은 근거에 없음
- answer_relevancy는 '모른다' 답(10: 0.00)과 장황한 답에서 낮음. 거절·안내 답은 RAGAS 특성상 낮게 나오는 것이 정상

### 2차에서 고칠 것
1. **프롬프트(에이전트)**: 근거 밖 팁·예시 덧붙이지 않기, 근거의 관련 항목은 빠짐없이 요약, 가사 다듬기 전 `retrieve_guides`, 가사 장르가 나오면 `recommend_melody` 먼저
2. **검색(RAG)**: 벡터 검색 + BM25(글자 2-gram) **하이브리드 + RRF 재순위**로 정확한 표현이 있는 절을 위로
3. **도구**: `get_song_structure`가 구조 가이드의 '구간의 역할' 절도 근거로 함께 가져오게
4. **채점기**: 심사자에게 기준 답(references.json)과 장르 목록을 함께 주어 1번 같은 오판 방지. 공정 비교를 위해 2차 리포트에서 1차 답변도 같은 채점기로 다시 채점해 함께 보여 줌
