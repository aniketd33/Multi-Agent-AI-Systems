from types import SimpleNamespace

from backend.retrieval_agent import retrieval


def _res(text, page, dist, fname="ABC_Report.pdf", doc="d1"):
    return SimpleNamespace(
        text=text, score=dist,
        metadata={"original_filename": fname, "page_number": page, "document_id": doc},
    )


class FakeStore:
    def __init__(self, results):
        self.results = results

    def search(self, query, top_k=5, document_id=None):
        return self.results


def _patch(monkeypatch, results):
    monkeypatch.setattr(retrieval, "_get_vector_store", lambda cfg: FakeStore(results))


def test_citation_format():
    assert retrieval.format_citation("ABC_Report.pdf", 12) == "Source: ABC_Report.pdf, Page 12"


def test_citation_when_page_missing():
    assert "page unknown" in retrieval.format_citation("ABC_Report.pdf", None)


def test_results_have_citation_and_sorted(monkeypatch):
    _patch(monkeypatch, [_res("b", 5, 0.9), _res("a", 12, 0.2)])
    out = retrieval.retrieve("revenue")
    assert out[0]["citation"] == "Source: ABC_Report.pdf, Page 12"
    assert out[0]["distance"] <= out[1]["distance"]


def test_max_distance_filters(monkeypatch):
    _patch(monkeypatch, [_res("a", 1, 0.2), _res("b", 2, 1.5)])
    assert len(retrieval.retrieve("x", max_distance=1.0)) == 1


def test_duplicates_removed(monkeypatch):
    _patch(monkeypatch, [_res("same", 3, 0.1), _res("same", 3, 0.2)])
    assert len(retrieval.retrieve("x")) == 1


def test_empty_query_returns_empty(monkeypatch):
    _patch(monkeypatch, [_res("a", 1, 0.1)])
    assert retrieval.retrieve("   ") == []