"""장르 선택·추천 테스트 (가짜 검색기, 실호출·Chroma 없음)."""
from genres.catalog import (DUMMY_NOTICE, GUIDE_DOCS, LYRIC_GENRES, MELODY_GENRES, USER_INPUT,
                            recommend_melody, select_lyric_genre, select_melody_genre)
from genres.schemas import GuideDoc


def fake_retriever(query, k):
    """질의에 장르 이름이 들어 있는 가이드 문서를 돌려주는 가짜 검색기."""
    return [d for d in GUIDE_DOCS if d.genre in query][:k]


def test_genre_counts_and_ccm():
    assert len(LYRIC_GENRES) == 12 and len(MELODY_GENRES) == 16
    assert "CCM(찬양·감사)" in LYRIC_GENRES and "CCM(묵상·기도)" in LYRIC_GENRES


def test_independent_selection():
    assert select_lyric_genre("자기성찰")["user_input"] is False
    assert select_melody_genre("록") == {"name": "록", "user_input": False, "label": "록"}


def test_custom_genre_marked_user_input():
    g = select_melody_genre("보사노바")
    assert g["user_input"] is True and USER_INPUT in g["label"]
    assert select_lyric_genre("우주 여행")["user_input"] is True


def test_every_lyric_genre_gets_fit_and_contrast():
    for g in LYRIC_GENRES:
        r = recommend_melody(g, fake_retriever)
        assert r["fit"] and r["contrast"], g
        assert not set(r["fit"]) & set(r["contrast"])
        assert set(r["fit"] + r["contrast"]) <= set(MELODY_GENRES)


def test_recommend_uses_retrieved_guide_only():
    custom = GuideDoc("사랑·설렘", f"{DUMMY_NOTICE}", ("재즈", "엉뚱한장르"), ("메탈",))
    r = recommend_melody("사랑·설렘", lambda q, k: [custom])
    assert r["fit"] == ["재즈"] and r["contrast"] == ["메탈"]  # 목록 밖 값은 걸러진다


def test_custom_lyric_genre_no_guide_is_empty_but_marked():
    r = recommend_melody("우주 여행", fake_retriever)
    assert r["fit"] == [] and r["contrast"] == []
    assert r["lyric_genre"]["label"].endswith(f"({USER_INPUT})")


def test_dummy_notice_in_all_guide_docs():
    assert len(GUIDE_DOCS) == 12
    assert all(DUMMY_NOTICE in d.text for d in GUIDE_DOCS)
