"""RAG 파이프라인 테스트: 문서 조각 나누기, BM25 토큰, RRF, 하이브리드 순위. 실제 임베딩은 쓰지 않는다."""
from qa.knowledge import DOC_PREFIX, hybrid, load_chunks, rrf, tokenize


def test_chunks_from_guides_have_title_and_ids():
    chunks = load_chunks()
    assert len(chunks) >= 15 and all(i.startswith(DOC_PREFIX) for i in chunks)
    text, meta = chunks["doc-suno_style_tags#3"]
    assert text.startswith("[Suno 스타일 태그 작성 가이드 > 가사 안의 구간 태그]") and meta["kind"] == "guide"


def test_tokenize_matches_korean_with_particles():
    assert {"태그", "그는"} <= set(tokenize("태그는"))  # 조사가 붙어도 '태그' 2-gram이 겹친다


def test_rrf_merges_rankings():
    assert rrf([["a", "b", "c"], ["c", "d"]]) == ["c", "a", "b", "d"]


def test_hybrid_lifts_exact_phrase_doc():
    """1차 실패 사례: 벡터 검색에서 3위였던 정확한 표현의 절을 BM25가 끌어올린다."""
    corpus = {"x": "구간 태그는 한 줄에 단독", "y": "'Love you 7번'은 9글자", "z": "장르 추천"}
    assert hybrid(["x", "z", "y"], corpus, "Love you 7번 몇 글자")[0] == "y"
