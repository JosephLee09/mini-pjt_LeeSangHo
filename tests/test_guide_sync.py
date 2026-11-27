"""장르 가이드 동기화 테스트: 가짜 임베딩으로 Chroma를 임시 폴더에 만든다. 실제 Titan API는 부르지 않는다.

- 같은 문서면 다시 임베딩하지 않는다(앱을 다시 띄워도 빠름).
- 장르가 늘면 새 문서만, 내용이 바뀌면 그 문서만 임베딩한다.
- 장르가 줄면 사라진 문서를 지워 검색에 나오지 않는다.
"""
import pytest

pytest.importorskip("langchain_chroma")

from genres.catalog import GUIDE_DOCS  # noqa: E402
from genres.retriever import build_chroma_retriever  # noqa: E402
from genres.schemas import GuideDoc  # noqa: E402


class CountingEmbeddings:
    """글자 코드로 만든 결정적 가짜 벡터. 문서 임베딩 횟수를 센다."""
    def __init__(self):
        self.doc_count = 0

    def _vec(self, t):
        v = [0.0] * 16
        for i, ch in enumerate(t):
            v[i % 16] += ord(ch) % 97
        return v

    def embed_documents(self, texts):
        self.doc_count += len(texts)
        return [self._vec(t) for t in texts]

    def embed_query(self, t):
        return self._vec(t)


def test_sync_embeds_only_what_changed(tmp_path):
    path = str(tmp_path / "chroma_db")
    emb = CountingEmbeddings()
    build_chroma_retriever(emb, path)
    assert emb.doc_count == 12  # 처음에는 12개 모두

    emb2 = CountingEmbeddings()
    build_chroma_retriever(emb2, path)
    assert emb2.doc_count == 0  # 다시 띄워도 같은 문서는 건너뜀

    new = GuideDoc("동요·가족", "[교육용 더미 데이터입니다] 가사 장르 '동요·가족': 아이와 가족의 노래.",
                   ("팝",), ("메탈",))
    edited = [GuideDoc(d.genre, d.text + " (수정)", d.fit, d.contrast) if d.genre == "위로·힐링" else d
              for d in GUIDE_DOCS]
    emb3 = CountingEmbeddings()
    r = build_chroma_retriever(emb3, path, docs=edited + [new])  # 13개: 1개 추가 + 1개 수정
    assert emb3.doc_count == 2
    assert {d.genre for d in r("가사 장르", 20)} == {d.genre for d in GUIDE_DOCS} | {"동요·가족"}

    fewer = [d for d in GUIDE_DOCS if d.genre != "축하·파티"]  # 11개로 줄이기
    emb4 = CountingEmbeddings()
    r = build_chroma_retriever(emb4, path, docs=fewer)
    genres_now = {d.genre for d in r("가사 장르", 20)}
    assert "축하·파티" not in genres_now and "동요·가족" not in genres_now and len(genres_now) == 11
    assert emb4.doc_count == 1  # 위로·힐링이 원래 내용으로 돌아가 다시 임베딩
