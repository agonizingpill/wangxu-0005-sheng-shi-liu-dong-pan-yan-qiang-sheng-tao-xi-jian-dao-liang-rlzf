"""Queue one calculation per pending wash date from an immutable calendar slice."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain.calendars import stop
from domain.demand_series import snapshot
from domain.holt import workload
from domain.sample_shares import sample_sources

KIND = "forecast_wash_arrivals"
STATUS = """
    CASE WHEN e.voided_at IS NOT NULL THEN 'void'
         WHEN j.status = 'queued' THEN 'pending'
         ELSE j.status END
"""
DETAIL = """
    SELECT e.*, j.status AS job_status, j.error,
""" + STATUS + " AS status FROM wash_estimates e JOIN jobs j ON j.id=e.job_id\n"


def request_forecast(conn, stop_id, target_on):
    registered_stop = stop(conn, stop_id, lock=True)
    existing = conn.execute(
        DETAIL + "WHERE e.stop_id=%s AND e.target_on=%s AND e.voided_at IS NULL",
        (stop_id, target_on),
    ).fetchone()
    if existing is not None and existing["job_status"] != "failed":
        return estimate(conn, existing["id"])
    plan = snapshot(conn, registered_stop, target_on)
    job = enqueue(conn, KIND, {"stop_id": stop_id, "target_on": target_on.isoformat()})
    estimate_id = None
    if existing is not None:
        retried = conn.execute(
            """
            UPDATE wash_estimates SET job_id=%s, history=%s, result=NULL
            WHERE id=%s AND voided_at IS NULL RETURNING id
            """,
            (job["id"], Jsonb(plan["history"]), existing["id"]),
        ).fetchone()
        if retried is not None:
            estimate_id = retried["id"]
            conn.execute("DELETE FROM estimate_samples WHERE estimate_id=%s", (estimate_id,))
    if estimate_id is None:
        estimate_id = conn.execute(
            """
            INSERT INTO wash_estimates(stop_id,target_on,job_id,history) VALUES (%s,%s,%s,%s)
            RETURNING id
            """,
            (stop_id, target_on, job["id"], Jsonb(plan["history"])),
        ).fetchone()["id"]
    for sample in plan["samples"]:
        conn.execute(
            """
            INSERT INTO estimate_samples(estimate_id,seq_no,donor_stop_id,received_sleeves)
            VALUES (%s,%s,%s,%s)
            """,
            (estimate_id, sample["seq_no"], sample["donor_stop_id"], sample["received_sleeves"]),
        )
    conn.execute(
        "UPDATE jobs SET payload=payload||%s WHERE id=%s",
        (Jsonb({"estimate_id": estimate_id}), job["id"]),
    )
    return estimate(conn, estimate_id)


def finish_forecast(conn, estimate_id):
    existing = conn.execute(
        "SELECT id,history,result,voided_at FROM wash_estimates WHERE id=%s FOR UPDATE",
        (estimate_id,),
    ).fetchone()
    if existing is None:
        raise DomainError(404, "Wash estimate not found")
    if existing["voided_at"] is not None:
        raise DomainError(409, "Wash estimate was voided when a lender withdrew its sample")
    if existing["result"] is not None:
        return {"estimate_id": existing["id"], "workload": existing["result"]}
    result = workload(existing["history"])
    conn.execute("UPDATE wash_estimates SET result=%s WHERE id=%s", (Jsonb(result), existing["id"]))
    return {"estimate_id": existing["id"], "workload": result}


def estimate(conn, estimate_id):
    row = conn.execute(DETAIL + "WHERE e.id=%s", (estimate_id,)).fetchone()
    if row is None:
        raise DomainError(404, "Wash estimate not found")
    row = dict(row)
    row["sample_sources"] = sample_sources(conn, estimate_id)
    return row


def estimates(conn, stop_id):
    stop(conn, stop_id)
    return conn.execute(
        """
        SELECT e.id,e.target_on,e.result,e.voided_at,e.void_donor_stop_id,
               j.status AS job_status,
        """ + STATUS + """ AS status,
               EXISTS (SELECT 1 FROM estimate_samples s WHERE s.estimate_id=e.id) AS borrowed
        FROM wash_estimates e JOIN jobs j ON j.id=e.job_id
        WHERE e.stop_id=%s ORDER BY e.target_on DESC, e.id DESC
        """,
        (stop_id,),
    ).fetchall()
