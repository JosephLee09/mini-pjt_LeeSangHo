"""줄별 출처 비율 계산 테스트 (가짜 모델·실호출 없음)."""
from provenance import (COACH, USER, edit_line, merge_lines, new_line,
                        provenance_label, ratio_text, split_line, user_ratio)


def test_example1_chain_33():
    ln = new_line("L1", "주님 품에 안겨", COACH)
    ln = edit_line(ln, "주님 손에 안겨", USER)
    ln = edit_line(ln, "주님 손 잡고 걸어", COACH)
    ln = edit_line(ln, "그 손 잡고 걸어", USER)
    assert user_ratio(ln) == 33


def test_example2_accept_suggestion_direct_mode():
    ln = new_line("L1", "내 마음 가만히 내려놓네", USER)
    ln = edit_line(ln, "무거운 짐 두 손에서 내려놓네", COACH)
    assert user_ratio(ln) == 33
    assert provenance_label(ln, "direct") == "사용자 작성 · AI 수정 67%"


def test_example3_english_digits_counted():
    ln = edit_line(new_line("L1", "Love you 7번", COACH), "Love me 7번", USER)
    assert user_ratio(ln) == 25


def test_spaces_punct_excluded():
    assert user_ratio(new_line("L1", "  ,, 사랑! ", USER)) == 100


def test_tag_and_empty_lines():
    tag = new_line("T", "[Chorus]", USER)
    assert user_ratio(tag) is None and provenance_label(tag, "ai") == "" and ratio_text(tag) == ""
    empty = new_line("E", " ... ", USER)
    assert ratio_text(empty) == "-"


def test_new_line_100_and_labels():
    u = new_line("L", "새 줄", USER)
    assert provenance_label(u, "ai") == "사용자 작성 100%"
    assert provenance_label(u, "direct") == "사용자 작성"
    a = edit_line(new_line("L", "하늘 아래", COACH), "하늘 위로", USER)
    assert provenance_label(a, "ai") == f"AI 제안 · 사용자 수정 {user_ratio(a)}%"


def test_coach_rewrite_of_user_char_not_user():
    ln = edit_line(new_line("L", "가나다", USER), "가라다", COACH)
    assert user_ratio(ln) == 67


def test_merge_split_keep_provenance():
    a = edit_line(new_line("A", "가나", COACH), "가다", USER)  # 가(coach) 다(user)
    b = new_line("B", "라마", USER)
    m = merge_lines(a, b)
    assert [w for _, w in m.cells] == [COACH, USER, USER, USER] and user_ratio(m) == 75
    h, t = split_line(m, 2, "C")
    assert (h.id, t.id) == ("A", "C") and user_ratio(h) == 50 and user_ratio(t) == 100


def test_deterministic():
    runs = {tuple(edit_line(new_line("L", "가가나", COACH), "가나가", USER).cells) for _ in range(20)}
    assert len(runs) == 1
