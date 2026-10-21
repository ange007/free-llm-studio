"""An in-memory stand-in for the LiteLLM admin routes the IDE key uses (`rigcore.panel.idekey`), shaped like the real ones (measured on the
gateway's installed LiteLLM 1.99, read-only):

  GET  /key/list?return_full_object=true&key_alias=<a>  -> {"keys": [row with "token" = the key's SHA-256, ...]}
  GET  /key/info?key=<hash or key>                      -> {"key": <as asked>, "info": row WITHOUT "token"}; an unknown key is an error
  POST /key/generate {key_alias, models, max_budget, budget_duration, metadata}  -> {"key": "sk-...", "key_alias": ...}; a taken alias is refused
  POST /key/delete {key_aliases: [...]}
  POST /key/update {key: <hash or key>, max_budget, ...}

`call` has `room_keys.call`'s signature, so a test hands it to `idekey.*` or sets it as `review_server.room_keys.call`. Every request is
recorded in `.calls` as (path, body) so a test can say what was never sent (the key itself, in a URL).
"""
import hashlib
import secrets
import urllib.parse


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class Gateway:
    def __init__(self):
        self.rows = {}                 # hash -> row
        self.calls = []
        self.refuse = {}               # path -> text: raise this for any call to that path (a gateway having a bad minute)
        self.hide_after_generate = 0   # the next N /key/info calls say "not found" (a mint that landed inside a restart)
        self.lose_answer = 0           # the next N /key/generate calls make the key and then fail (the answer is lost with the connection)

    # ---- the way a test sets the scene
    def add(self, alias, spend=0.0, max_budget=2.0, duration="24h", key=None, rpm=None):
        value = key or "sk-" + secrets.token_urlsafe(24)
        self.rows[sha(value)] = {"token": sha(value), "key_alias": alias, "spend": spend, "max_budget": max_budget, "budget_duration": duration,
                                 "budget_reset_at": "2026-10-22T00:00:00Z", "blocked": None, "models": [], "rpm_limit": rpm}
        return value

    def alias(self, alias):
        return next((row for row in self.rows.values() if row["key_alias"] == alias), None)

    def knows(self, value):
        return sha(value) in self.rows

    # ---- room_keys.call
    def call(self, path, body=None, method=None, timeout=45, attempts=None):
        self.calls.append((path, body))
        parsed = urllib.parse.urlparse(path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        if parsed.path in self.refuse:
            raise RuntimeError(self.refuse[parsed.path])
        if parsed.path == "/key/list":
            rows = [dict(r) for r in self.rows.values() if not query.get("key_alias") or r["key_alias"] == query["key_alias"]]
            return {"keys": rows, "total_count": len(rows)}
        if parsed.path == "/key/info":
            ref = query.get("key", "")
            row = self.rows.get(ref) or self.rows.get(sha(ref))
            if self.hide_after_generate > 0:
                self.hide_after_generate -= 1
                row = None
            if row is None:
                raise RuntimeError("GET /key/info -> 404 Key not found in database")
            return {"key": ref, "info": {k: v for k, v in row.items() if k != "token"}}
        if parsed.path == "/key/generate":
            if self.alias(body["key_alias"]):
                raise RuntimeError("POST /key/generate -> 400 Key with alias '%s' already exists" % body["key_alias"])
            value = self.add(body["key_alias"], max_budget=body.get("max_budget"), duration=body.get("budget_duration"), rpm=body.get("rpm_limit"))
            if self.lose_answer > 0:
                self.lose_answer -= 1
                raise RuntimeError("POST /key/generate -> connection reset by peer")     # the key was made; the answer never arrived
            return {"key": value, "key_alias": body["key_alias"]}
        if parsed.path == "/key/delete":
            for ident in [h for h, r in self.rows.items() if r["key_alias"] in body.get("key_aliases", [])]:
                del self.rows[ident]
            return {"deleted_keys": body.get("key_aliases", [])}
        if parsed.path == "/key/update":
            row = self.rows.get(body["key"]) or self.rows.get(sha(body["key"]))
            if row is None:
                raise RuntimeError("POST /key/update -> 404 key not found")
            for field in ("max_budget", "budget_duration", "rpm_limit"):
                if field in body:
                    row[field] = body[field]
            return {"key": body["key"]}
        raise RuntimeError("404 " + path)

    def token(self):
        return "mgmt-key-not-real-0123456789"
