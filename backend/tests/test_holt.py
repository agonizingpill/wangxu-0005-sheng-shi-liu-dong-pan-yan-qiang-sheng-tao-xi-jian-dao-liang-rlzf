"""The workload fit accepts a hybrid own-plus-borrowed history."""
from domain.holt import workload


def own_history():
    return [{"date": f"2026-11-{day:02d}", "open": True, "sleeves": 20 + day}
            for day in range(1, 13)]


def test_borrowed_rows_feed_the_same_fit():
    history = own_history()[:5] + [
        {"date": None, "open": True, "borrowed": True, "sample_seq": seq, "sleeves": 30.5}
        for seq in range(6, 13)]
    result = workload(history)
    assert result["history_open_days"] == 12
    assert result["borrowed_open_days"] == 7
    assert [row["date"] for row in result["validation"]] == ["sample-10", "sample-11", "sample-12"]
    assert result["recommended_sleeves"] >= result["reserve_sleeves"] >= 0


def test_own_history_marks_nothing_borrowed():
    result = workload(own_history())
    assert result["borrowed_open_days"] == 0
    assert all(row["date"].startswith("2026-11") for row in result["validation"])
