"""Minimal psycopg stand-ins that route canned rows by SQL fragment."""


class Result:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    """Routes each executed statement to a handler by substring match."""

    def __init__(self):
        self.routes = []
        self.executed = []

    def when(self, fragment, rows):
        self.routes.append((fragment, rows))
        return self

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        for fragment, rows in self.routes:
            if fragment in sql:
                return Result(rows(params) if callable(rows) else rows)
        raise AssertionError(f"No fake route for: {sql}")

    def statements(self, fragment):
        return [params for sql, params in self.executed if fragment in sql]
