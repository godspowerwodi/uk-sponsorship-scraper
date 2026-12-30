"""Stand-ins for the internet, the clock and Supabase, so the tests never leave this machine."""
import json
import sys
import types


class FakeResponse:
    def __init__(self, status=200, body=None, headers=None, raise_on_read=None):
        self.status = status
        self.headers = headers or {}
        self._body = body
        self._raise_on_read = raise_on_read

    async def text(self):
        if self._raise_on_read is not None:
            raise self._raise_on_read
        return self._body if isinstance(self._body, str) else json.dumps(self._body)

    async def json(self, content_type=None):
        if self._raise_on_read is not None:
            raise self._raise_on_read
        if isinstance(self._body, str):
            return json.loads(self._body)
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class FakeSession:
    """route(url, params) returns a FakeResponse. Every request is written down in .calls."""
    def __init__(self, route):
        self.route, self.calls = route, []

    def get(self, url, params=None, **kw):
        self.calls.append(url)
        return self.route(url, params or {})

    def head(self, url, **kw):
        self.calls.append(url)
        return self.route(url, {})

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _NotProxy:
    def __init__(self, q):
        self._q = q

    def is_(self, c, v):
        if str(v).lower() == "null":
            self._q.tests.append(lambda r: r.get(c) is not None)
        else:
            self._q.tests.append(lambda r: r.get(c) != v)
        return self._q


class Query:
    def __init__(self, db, name, client=None):
        self.db = db
        self.rows = db.setdefault(name, [])
        self.name = name
        self.client = client
        self.tests = []
        self.sorts = []
        self.span = None
        self.act = ("select", None)
        self.select_cols = "*"
        self.returning = None
        self.ignore_duplicates = False

    @property
    def not_(self):
        return _NotProxy(self)

    def select(self, cols="*"):
        self.select_cols = cols
        return self

    def update(self, v, returning=None, **_):
        self.act = ("update", v)
        self.returning = returning
        return self

    def delete(self, returning=None, **_):
        self.act = ("delete", None)
        self.returning = returning
        return self

    def upsert(self, v, on_conflict="id", ignore_duplicates=False, returning=None, **_):
        self.act = ("upsert", (v, on_conflict.split(",")))
        self.ignore_duplicates = bool(ignore_duplicates)
        self.returning = returning
        return self

    def lt(self, c, v):
        self.tests.append(lambda r: r.get(c) is not None and str(r[c]) < str(v))
        return self

    def gt(self, c, v):
        self.tests.append(lambda r: r.get(c) is not None and str(r[c]) > str(v))
        return self

    def eq(self, c, v):
        self.tests.append(lambda r: r.get(c) == v)
        return self

    def neq(self, c, v):
        self.tests.append(lambda r: r.get(c) != v)
        return self

    def in_(self, c, vs):
        vset = set(vs)
        self.tests.append(lambda r: r.get(c) in vset)
        return self

    def order(self, c):
        self.sorts.append(c)
        return self

    def limit(self, n):
        self.span = (0, min(n, 1000))
        return self

    def range(self, a, b):
        self.span = (a, min(b + 1, a + 1000))
        return self

    def filter(self, c, op, v):
        import re
        rx = re.compile(".*".join(re.escape(p).replace("_", ".") for p in v.split("%")), re.I | re.S)
        self.tests.append(lambda r: bool(rx.fullmatch(r.get(c) or "")) != op.startswith("not."))
        return self

    def execute(self):
        if self.client is not None:
            self.client.ops.append({
                "table": self.name,
                "kind": self.act[0],
                "select_cols": self.select_cols,
                "sorts": list(self.sorts),
                "span": self.span,
                "returning": self.returning,
                "ignore_duplicates": self.ignore_duplicates,
            })
            if self.client.hook is not None:
                self.client.hook(self)

        kind, val = self.act
        if kind == "upsert":
            vals, keys = val
            for new in vals:
                old = next((r for r in self.rows if all(r.get(k) == new.get(k) for k in keys)), None)
                if old is not None:
                    if not self.ignore_duplicates:
                        old.update(new)
                else:
                    self.rows.append(dict(new))
            return types.SimpleNamespace(data=[])
        hit = [r for r in self.rows if all(t(r) for t in self.tests)]
        if kind == "update":
            for r in hit:
                r.update(val)
            return types.SimpleNamespace(data=[])
        if kind == "delete":
            gone = {id(r) for r in hit}
            self.rows[:] = [r for r in self.rows if id(r) not in gone]
            return types.SimpleNamespace(data=[])
        for c in reversed(self.sorts):
            hit.sort(key=lambda r: str(r.get(c) or ""))
        if self.span:
            hit = hit[self.span[0]:self.span[1]]
        else:
            hit = hit[:1000]  # Enforce PostgREST 1,000-row default cap!
        return types.SimpleNamespace(data=[dict(r) for r in hit])


class FakeSupabase:
    def __init__(self, hook=None, **tables):
        self.db = tables
        self.ops = []
        self.hook = hook

    def table(self, name):
        return Query(self.db, name, client=self)


def install_supabase(client):
    mod = types.ModuleType("supabase")
    mod.Client, mod.create_client = FakeSupabase, lambda *_: client
    sys.modules["supabase"] = mod


class FakeClock:
    """Sleeping moves the clock at once, so ten minutes of politeness takes no time to test."""
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    async def sleep(self, s):
        self.now += max(0, s)
