"""Lender authorization and borrowed open-day samples for stops short on history."""
from core.errors import DomainError
from domain.calendars import stop


def authorization(conn, stop_id):
    stop(conn, stop_id)
    row = conn.execute(
        """
        SELECT a.stop_id, a.authorized, u.username AS actor, a.happened_at
        FROM sample_authorizations a JOIN users u ON u.id=a.actor
        WHERE a.stop_id=%s
        """,
        (stop_id,),
    ).fetchone()
    if row is None:
        return {"stop_id": stop_id, "authorized": False, "actor": None, "happened_at": None}
    return row


def authorize(conn, stop_id, user_id):
    stop(conn, stop_id, lock=True)
    current = conn.execute(
        "SELECT authorized FROM sample_authorizations WHERE stop_id=%s FOR UPDATE", (stop_id,)
    ).fetchone()
    if current is not None and current["authorized"]:
        return authorization(conn, stop_id)
    ended = conn.execute(
        "SELECT ends_on < CURRENT_DATE AS ended FROM tour_stops WHERE id=%s", (stop_id,)
    ).fetchone()["ended"]
    if not ended:
        raise DomainError(409, "Only an ended tour stop can lend its wash record")
    conn.execute(
        """
        INSERT INTO sample_authorizations(stop_id,authorized,actor) VALUES (%s,true,%s)
        ON CONFLICT (stop_id) DO UPDATE SET authorized=true, actor=excluded.actor, happened_at=now()
        """,
        (stop_id, user_id),
    )
    return authorization(conn, stop_id)


def revoke(conn, stop_id, user_id):
    stop(conn, stop_id, lock=True)
    current = conn.execute(
        "SELECT authorized FROM sample_authorizations WHERE stop_id=%s FOR UPDATE", (stop_id,)
    ).fetchone()
    if current is None or not current["authorized"]:
        raise DomainError(409, "This stop has no active sample authorization")
    conn.execute(
        "UPDATE sample_authorizations SET authorized=false, actor=%s, happened_at=now() WHERE stop_id=%s",
        (user_id, stop_id),
    )
    voided = conn.execute(
        """
        UPDATE wash_estimates e SET voided_at=now(), void_donor_stop_id=%s
        WHERE e.voided_at IS NULL AND e.result IS NULL
          AND EXISTS (
              SELECT 1 FROM estimate_samples s
              WHERE s.estimate_id=e.id AND s.donor_stop_id=%s
          )
        RETURNING e.id
        """,
        (stop_id, stop_id),
    ).fetchall()
    result = dict(authorization(conn, stop_id))
    result["voided_estimate_ids"] = [row["id"] for row in voided]
    return result


def borrowed_sample(conn, stop_id, sequences):
    """Mean observed intake per open-day sequence across authorized ended stops.

    Closed days never receive a sequence number, an observed zero still counts,
    and every requested sequence needs at least one lender or the order is refused.
    """
    wanted = list(sequences)
    rows = conn.execute(
        """
        WITH numbered AS (
            SELECT w.stop_id, w.received_sleeves,
                   row_number() OVER (PARTITION BY w.stop_id ORDER BY w.work_on) AS seq_no
            FROM wash_days w
            JOIN sample_authorizations a ON a.stop_id=w.stop_id AND a.authorized
            JOIN tour_stops t ON t.id=w.stop_id AND t.ends_on < CURRENT_DATE
            WHERE w.is_open AND w.stop_id <> %s
        )
        SELECT seq_no, stop_id, received_sleeves FROM numbered
        WHERE received_sleeves IS NOT NULL AND seq_no = ANY(CAST(%s AS bigint[]))
        ORDER BY seq_no, stop_id
        """,
        (stop_id, wanted),
    ).fetchall()
    donors = {}
    for row in rows:
        donors.setdefault(row["seq_no"], []).append((row["stop_id"], row["received_sleeves"]))
    sample = {}
    for seq in wanted:
        lent = donors.get(seq)
        if not lent:
            raise DomainError(409, f"No authorized ended stop can lend a sample for open-day sequence {seq}")
        values = [received for _, received in lent]
        sample[seq] = {"mean": round(sum(values) / len(values), 2), "donors": lent}
    return sample


def sample_sources(conn, estimate_id):
    rows = conn.execute(
        """
        SELECT s.donor_stop_id AS stop_id, t.stop_code, t.venue,
               array_agg(DISTINCT s.seq_no) AS sequences
        FROM estimate_samples s JOIN tour_stops t ON t.id=s.donor_stop_id
        WHERE s.estimate_id=%s
        GROUP BY s.donor_stop_id, t.stop_code, t.venue
        ORDER BY t.stop_code
        """,
        (estimate_id,),
    ).fetchall()
    for row in rows:
        row["sequences"] = sorted(row["sequences"])
    return rows
