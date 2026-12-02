"""Build a continuous calendar record and extract only observed operating days."""
from datetime import timedelta

from core.errors import DomainError
from domain.sample_shares import borrowed_sample

MIN_OPEN_DAYS = 12


def snapshot(conn, stop, target_on):
    if not stop["starts_on"] <= target_on <= stop["ends_on"]:
        raise DomainError(409, "Forecast target falls outside the tour stop")
    rows = conn.execute(
        "SELECT * FROM wash_days WHERE stop_id=%s AND work_on<=%s ORDER BY work_on",
        (stop["id"], target_on),
    ).fetchall()
    indexed = {row["work_on"]: row for row in rows}
    target = indexed.get(target_on)
    if target is None or not target["is_open"]:
        raise DomainError(409, "Forecast target must be a registered open laundry day")
    if target["received_sleeves"] is not None:
        raise DomainError(409, "Forecast target already has an observed intake count")
    data = []
    for offset in range((target_on - stop["starts_on"]).days):
        date = stop["starts_on"] + timedelta(days=offset)
        observed = indexed.get(date)
        if observed is None:
            raise DomainError(409, f"Wash calendar is missing {date.isoformat()}")
        count = observed["received_sleeves"]
        if observed["is_open"] and count is None:
            raise DomainError(409, f"Open day {date.isoformat()} still needs its arrival count")
        data.append({"date": date.isoformat(), "open": observed["is_open"], "sleeves": count})
    open_days = sum(row["open"] for row in data)
    if open_days >= MIN_OPEN_DAYS:
        return {"history": data, "samples": []}
    lent = borrowed_sample(conn, stop["id"], range(open_days + 1, MIN_OPEN_DAYS + 1))
    history = list(data)
    samples = []
    for seq, entry in lent.items():
        history.append({
            "date": None, "open": True, "borrowed": True,
            "sample_seq": seq, "sleeves": entry["mean"],
        })
        samples.extend(
            {"seq_no": seq, "donor_stop_id": donor, "received_sleeves": received}
            for donor, received in entry["donors"]
        )
    return {"history": history, "samples": samples}
