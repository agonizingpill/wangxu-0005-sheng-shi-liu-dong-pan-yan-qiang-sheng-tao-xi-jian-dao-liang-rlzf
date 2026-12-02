"""Borrowed-sample composition for stops short of twelve observed open days."""
from datetime import date

import pytest

from core.errors import DomainError
from domain.demand_series import MIN_OPEN_DAYS, snapshot
from tests.fake_db import FakeConn

STOP = {"id": 7, "stop_code": "NEW-DEC", "venue": "新站",
        "starts_on": date(2026, 12, 1), "ends_on": date(2026, 12, 20)}


def wash_row(day, is_open=True, received=None):
    return {"stop_id": STOP["id"], "work_on": date(2026, 12, day),
            "is_open": is_open, "closure_note": None if is_open else "转场",
            "received_sleeves": received}


def donor_row(seq, stop_id, received):
    return {"seq_no": seq, "stop_id": stop_id, "received_sleeves": received}


def conn_for(days, donors):
    return (FakeConn()
            .when("WITH numbered", donors)
            .when("FROM wash_days", days))


def test_short_stop_borrows_missing_sequences_by_mean():
    days = [wash_row(d, received=v) for d, v in ((1, 12), (2, 15), (3, 9), (4, 18), (5, 21))]
    days.append(wash_row(6))  # forecast target: open, not yet counted
    donors = [donor_row(seq, 3, seq * 2) for seq in range(6, 13)]
    donors += [donor_row(seq, 4, seq * 4) for seq in range(6, 13)]

    plan = snapshot(conn_for(days, donors), STOP, date(2026, 12, 6))

    own = [row for row in plan["history"] if not row.get("borrowed")]
    borrowed = [row for row in plan["history"] if row.get("borrowed")]
    assert len(own) == 5  # only days before the target enter the history
    assert [row["sample_seq"] for row in borrowed] == [6, 7, 8, 9, 10, 11, 12]
    assert borrowed[0]["sleeves"] == 18.0  # mean of donor values 12 and 24
    assert sum(row["open"] for row in plan["history"]) == MIN_OPEN_DAYS
    assert {(s["seq_no"], s["donor_stop_id"]) for s in plan["samples"]} == {
        (seq, donor) for seq in range(6, 13) for donor in (3, 4)}


def test_zero_intake_lender_day_still_counts():
    days = [wash_row(d, received=10) for d in range(1, 12)]  # eleven open days
    days.append(wash_row(12))
    donors = [donor_row(12, 3, 0), donor_row(12, 4, 8)]

    plan = snapshot(conn_for(days, donors), STOP, date(2026, 12, 12))

    borrowed = [row for row in plan["history"] if row.get("borrowed")]
    assert len(borrowed) == 1
    assert borrowed[0]["sleeves"] == 4.0  # the observed zero stays in the mean


def test_full_history_needs_no_lender():
    days = [wash_row(d, received=10 + d) for d in range(1, 16)]
    days.append(wash_row(16))
    conn = conn_for(days, donors=[])

    plan = snapshot(conn, STOP, date(2026, 12, 16))

    assert plan["samples"] == []
    assert all(not row.get("borrowed") for row in plan["history"])
    assert not conn.statements("WITH numbered")


def test_missing_lender_sequence_rejects_the_order():
    days = [wash_row(d, received=10) for d in range(1, 6)]
    days.append(wash_row(6))
    donors = [donor_row(seq, 3, 20) for seq in range(6, 12)]  # sequence 12 absent

    with pytest.raises(DomainError, match="open-day sequence 12"):
        snapshot(conn_for(days, donors), STOP, date(2026, 12, 6))


def test_calendar_gap_still_rejects_before_borrowing():
    days = [wash_row(1, received=10), wash_row(3, received=12), wash_row(4)]
    with pytest.raises(DomainError, match="missing 2026-12-02"):
        snapshot(conn_for(days, []), STOP, date(2026, 12, 4))


def test_counted_target_still_rejects():
    days = [wash_row(1, received=10), wash_row(2, received=12)]
    with pytest.raises(DomainError, match="observed intake count"):
        snapshot(conn_for(days, []), STOP, date(2026, 12, 2))
