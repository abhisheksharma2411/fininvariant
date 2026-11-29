"""Minimal in-memory context for unit-testing a service handler."""

import copy
import hashlib
import hmac
import json


class FakeDB:
    def __init__(self):
        self.tables = {}

    def get(self, table, key):
        row = self.tables.get(table, {}).get(str(key))
        return copy.deepcopy(row)

    def put(self, table, key, row):
        self.tables.setdefault(table, {})[str(key)] = copy.deepcopy(row)

    def delete(self, table, key):
        self.tables.get(table, {}).pop(str(key), None)

    def scan(self, table):
        return sorted((k, copy.deepcopy(v)) for k, v in self.tables.get(table, {}).items())

    def next_id(self, prefix):
        n = self.tables.setdefault("_seq", {}).get(prefix, 0) + 1
        self.tables["_seq"][prefix] = n
        return f"{prefix}{n}"


class FakeProvider:
    """Returns scripted responses in order; records every call."""

    def __init__(self, responses=()):
        self.responses = list(responses)
        self.calls = []

    def call(self, method, args):
        self.calls.append((method, args))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class FakeCtx:
    def __init__(self, provider=None, now=1000, secret="whsec_test"):
        self.db = FakeDB()
        self.provider = provider or FakeProvider()
        self.now = now
        self.config = {"webhook_secret": secret}

    def log(self, *a):
        pass


def signed_webhook(event, secret="whsec_test", ts=1000):
    body = json.dumps(event)
    sig = hmac.new(secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()
    return {"kind": "webhook", "headers": {"Stripe-Signature": f"t={ts},v1={sig}"}, "body": body}
