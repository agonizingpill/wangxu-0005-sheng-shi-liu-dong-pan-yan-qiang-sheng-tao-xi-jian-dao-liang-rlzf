"""Order intake fixes the borrowed sample and keeps voided orders terminal."""
from datetime import date

from domain import forecasts
from tests.fake_db import FakeConn

STOP = {"id": 7, "stop_code": "NEW-DEC", "venue": "新站",
        "starts_on": date(2026, 12, 1), "ends_on": date(2026, 12, 20)}
TARGET = date(2026, 12, 6)


def wash_row(day, received):
    return {"stop_id": 7, "work_on": date(2026, 12, day), "is_open": True,
            "closure_note": None, "received_sleeves": received}


def detail_row(estimate_id=9, job_id=100, job_status="queued", status="pending"):
    return {"id": estimate_id, "stop_id": 7, "target_on": TARGET, "job_id": job_id,
            "history": [], "result": None, "voided_at": None, "void_donor_stop_id": None,
            "job_status": job_status, "error": None, "status": status}


def base_conn(detail_responses):
    details = iter(detail_responses)
    return (FakeConn()
            .when("SELECT * FROM tour_stops", [STOP])
            .when("FROM wash_estimates e JOIN jobs j", lambda _p: next(details))
            .when("WITH numbered", [{"seq_no": s, "stop_id": 3, "received_sleeves": s * 2}
                                    for s in range(6, 13)])
            .when("FROM wash_days", [wash_row(d, 10 + d) for d in range(1, 6)]
                  + [wash_row(6, None)])
            .when("INSERT INTO jobs", [{"id": 100, "kind": forecasts.KIND, "status": "queued"}])
            .when("INSERT INTO wash_estimates", [{"id": 9}])
            .when("INSERT INTO estimate_samples", [])
            .when("UPDATE jobs SET payload", [])
            .when("UPDATE wash_estimates SET job_id", [{"id": 9}])
            .when("DELETE FROM estimate_samples", [])
            .when("FROM estimate_samples s JOIN tour_stops",
                  [{"stop_id": 3, "stop_code": "JX-NANHU-OCT", "venue": "嘉兴南湖",
                    "sequences": [12, 6, 7, 8, 9, 10, 11]}]))


def test_new_order_fixes_sample_and_reports_the_lender():
    conn = base_conn([[], [detail_row()]])

    result = forecasts.request_forecast(conn, 7, TARGET)

    sample_inserts = conn.statements("INSERT INTO estimate_samples")
    assert len(sample_inserts) == 7  # sequences 6..12 borrowed from the lender
    assert {params[1] for params in sample_inserts} == set(range(6, 13))
    assert all(params[0] == 9 and params[2] == 3 for params in sample_inserts)
    assert len(conn.statements("INSERT INTO wash_estimates")) == 1
    assert not conn.statements("UPDATE wash_estimates SET job_id")
    assert result["status"] == "pending"
    assert result["sample_sources"] == [
        {"stop_id": 3, "stop_code": "JX-NANHU-OCT", "venue": "嘉兴南湖",
         "sequences": [6, 7, 8, 9, 10, 11, 12]}]


def test_live_order_is_returned_without_resampling():
    conn = base_conn([[detail_row(job_status="succeeded", status="succeeded")],
                      [detail_row(job_status="succeeded", status="succeeded")]])

    result = forecasts.request_forecast(conn, 7, TARGET)

    assert result["id"] == 9
    assert not conn.statements("INSERT INTO jobs")
    assert not conn.statements("WITH numbered")


def test_failed_order_is_retried_in_place_with_a_fresh_sample():
    failed = detail_row(job_status="failed", status="failed")
    conn = base_conn([[failed], [detail_row(job_id=100)]])

    forecasts.request_forecast(conn, 7, TARGET)

    assert not conn.statements("INSERT INTO wash_estimates")
    assert len(conn.statements("UPDATE wash_estimates SET job_id")) == 1
    assert conn.statements("DELETE FROM estimate_samples") == [(9,)]
    assert len(conn.statements("INSERT INTO estimate_samples")) == 7
