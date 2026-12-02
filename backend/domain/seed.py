"""Populate stops, operating days and station throughput without replacing edits."""
from domain.calendars import add_day, add_stop
from domain.stations import add_station
from domain.tour_fixtures import CIXI, NANHU, STATIONS, register_days, register_lender_days


def seed(conn):
    stop_id = add_stop(conn, CIXI, seed=True)["id"]
    for work_on, form, received in register_days():
        add_day(conn, stop_id, work_on, form, seed=True, received=received)
    for station in STATIONS:
        add_station(conn, stop_id, station, seed=True)
    lender_id = add_stop(conn, NANHU, seed=True)["id"]
    for work_on, form, received in register_lender_days():
        add_day(conn, lender_id, work_on, form, seed=True, received=received)
    admin = conn.execute("SELECT id FROM users WHERE username='admin'").fetchone()
    if admin is not None:
        conn.execute(
            """
            INSERT INTO sample_authorizations(stop_id,authorized,actor) VALUES (%s,true,%s)
            ON CONFLICT (stop_id) DO NOTHING
            """,
            (lender_id, admin["id"]),
        )
