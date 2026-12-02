"""Order lifecycle around lender revocation: voiding, publishing and re-opening."""
from datetime import date

import pytest

from core.errors import DomainError
from domain import forecasts, sample_shares
from tests.fake_db import FakeConn

STOP = {"id": 3, "stop_code": "JX-NANHU-OCT", "venue": "嘉兴南湖",
        "starts_on": date(2026, 10, 5), "ends_on": date(2026, 10, 24)}


def test_revoke_voids_only_unpublished_orders_using_that_lender():
    conn = (FakeConn()
            .when("SELECT * FROM tour_stops", [STOP])
            .when("FROM sample_authorizations a JOIN users",
                  [{"stop_id": 3, "authorized": False, "actor": "admin", "happened_at": "ts"}])
            .when("SELECT authorized FROM sample_authorizations", [{"authorized": True}])
            .when("RETURNING e.id", [{"id": 41}, {"id": 42}]))
    conn.when("UPDATE sample_authorizations", [])

    result = sample_shares.revoke(conn, stop_id=3, user_id=1)

    assert result["voided_estimate_ids"] == [41, 42]
    void_updates = conn.statements("UPDATE wash_estimates e SET voided_at=now()")
    assert len(void_updates) == 1
    # both the void marker and the lender match refer to the revoked stop
    assert void_updates[0] == (3, 3)


def test_revoke_without_active_authorization_rejects():
    conn = (FakeConn()
            .when("SELECT * FROM tour_stops", [STOP])
            .when("SELECT authorized FROM sample_authorizations", []))
    with pytest.raises(DomainError, match="no active sample authorization"):
        sample_shares.revoke(conn, stop_id=3, user_id=1)


def test_authorize_requires_an_ended_stop():
    ongoing = dict(STOP, ends_on=date(2999, 1, 1))
    conn = (FakeConn()
            .when("SELECT * FROM tour_stops", [ongoing])
            .when("SELECT authorized FROM sample_authorizations", [])
            .when("ends_on < CURRENT_DATE", [{"ended": False}]))
    with pytest.raises(DomainError, match="ended tour stop"):
        sample_shares.authorize(conn, stop_id=3, user_id=1)


def test_authorize_is_idempotent_while_active():
    conn = (FakeConn()
            .when("SELECT * FROM tour_stops", [STOP])
            .when("SELECT authorized FROM sample_authorizations", [{"authorized": True}])
            .when("FROM sample_authorizations a JOIN users",
                  [{"stop_id": 3, "authorized": True, "actor": "admin", "happened_at": "ts"}]))
    assert sample_shares.authorize(conn, stop_id=3, user_id=1)["authorized"] is True
    assert not conn.statements("INSERT INTO sample_authorizations")


def test_finish_refuses_to_publish_a_voided_order():
    conn = FakeConn().when(
        "FROM wash_estimates WHERE id=%s FOR UPDATE",
        [{"id": 9, "history": [], "result": None, "voided_at": "ts"}])
    with pytest.raises(DomainError, match="voided"):
        forecasts.finish_forecast(conn, 9)
    assert not conn.statements("UPDATE wash_estimates SET result")


def test_finish_is_idempotent_once_published():
    published = {"recommended_sleeves": 50}
    conn = FakeConn().when(
        "FROM wash_estimates WHERE id=%s FOR UPDATE",
        [{"id": 9, "history": [], "result": published, "voided_at": None}])
    assert forecasts.finish_forecast(conn, 9)["workload"] == published
    assert not conn.statements("UPDATE wash_estimates SET result")


def test_finish_publishes_workload_for_a_live_order():
    history = [{"date": f"2026-11-{day:02d}", "open": True, "sleeves": 20 + day}
               for day in range(1, 13)]
    conn = FakeConn().when(
        "FROM wash_estimates WHERE id=%s FOR UPDATE",
        [{"id": 9, "history": history, "result": None, "voided_at": None}])
    conn.when("UPDATE wash_estimates SET result", [])

    outcome = forecasts.finish_forecast(conn, 9)

    assert outcome["estimate_id"] == 9
    assert outcome["workload"]["recommended_sleeves"] > 0
    assert len(conn.statements("UPDATE wash_estimates SET result")) == 1
