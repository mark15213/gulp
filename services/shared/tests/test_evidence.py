from gulp_shared.domain.evidence import excerpts


def test_captions_survive_digest_and_targeted_chat_budgets():
    body = "\f".join("x" * 3100 + f"\nTable {i}: held-out results" for i in range(1, 18))
    digest = excerpts(body, 48_000)
    assert len(digest) <= 48_000
    for i in range(1, 18):
        assert f"Table {i}:" in digest
        chat = excerpts(body, 12_000, f"表 {i} 的结果？")
        assert len(chat) <= 12_000
        assert f"[Page {i}]" in chat and f"Table {i}:" in chat


def test_page_and_figure_search_are_distinct_from_table_refs():
    body = ("Table 2: results\n" + "a" * 7000 + "\f" + "b" * 13000 + "\f"
            + "Figure 2: trajectories\n" + "c" * 5000)
    for q in ("图 2", "Fig. 2", "第 3 页", "page 3", "trajectories"):
        assert "Figure 2: trajectories" in excerpts(body, 12000, q)
    assert excerpts("short", 10) == "short"
    assert not excerpts("body", 0)
