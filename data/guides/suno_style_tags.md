# Suno 스타일 태그 작성 가이드

> 교육용 더미 데이터입니다. 작사 코치 앱의 RAG 근거 문서로 쓰기 위해 일반적인 사용법을 요약해 직접 작성했습니다.

## 스타일 입력란 태그
- Suno의 스타일(Style of Music) 입력란에는 곡의 장르·분위기·악기·보컬을 쉼표로 나열합니다. 예: `ballad, warm piano, soft female vocal, slow tempo`
- 앞에 쓴 태그일수록 영향이 크다고 보고, 가장 중요한 장르를 맨 앞에 둡니다.
- 태그는 4~8개 정도가 다루기 쉽습니다. 너무 많으면 서로 부딪혀 결과가 흐려집니다.
- 영어 태그가 가장 안정적으로 인식됩니다. 한국어 가사라도 스타일 태그는 영어로 씁니다.
- 실존 가수·밴드 이름을 태그로 넣지 않습니다. 대신 그 느낌을 장르·악기·보컬 묘사로 풀어 씁니다.

## 멜로디 장르별 태그 예시
- 발라드: `korean ballad, emotional piano, string pad, slow tempo, heartfelt vocal`
- 포크·어쿠스틱: `acoustic folk, fingerpicked guitar, warm, intimate vocal`
- 인디·로파이: `lo-fi indie, mellow beat, vinyl crackle, dreamy`
- 시티팝: `city pop, 80s funk bass, bright synth, groovy`
- 워십(찬양 밴드): `worship, contemporary christian, building drums, congregational chorus`
- 댄스·EDM: `edm, four on the floor, energetic synth lead, drop`
- 록: `pop rock, driving electric guitar, live drums, anthemic chorus`

## 가사 안의 구간 태그
- 가사 입력란에는 대괄호 구간 태그로 곡의 구조를 알려 줍니다. 예: `[Intro]`, `[Verse 1]`, `[Pre-Chorus]`, `[Chorus]`, `[Bridge]`, `[Outro]`
- 구간 태그는 한 줄에 단독으로 쓰고, 그 아래에 해당 구간의 가사를 씁니다.
- 같은 후렴은 매번 `[Chorus]`로 다시 표시하고 가사를 반복해 적어야 반복으로 인식됩니다.
- 구간 태그는 노래로 불리지 않는 표시입니다. 가사 글자 수나 출처 비율 계산에서 뺍니다.

## 자주 하는 실수
- 스타일 태그에 가사 문장을 넣는 것: 스타일 입력란은 소리의 묘사만 담습니다.
- 서로 반대되는 태그를 함께 쓰는 것: `slow tempo`와 `fast tempo`를 같이 쓰지 않습니다.
- 구간 태그 없이 긴 가사를 한 덩어리로 넣는 것: 후렴 구분이 안 돼 곡 구성이 흐트러집니다.
