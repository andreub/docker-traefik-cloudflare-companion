from types import SimpleNamespace

import pytest

COMMENT = "managed"
TARGET = "lb.example.org"


class Records:
    def __init__(self, existing):
        self.existing = list(existing)  # SimpleNamespace(id, name, content, comment)
        self.calls = []

    def list(self, zone_id, name=None, type=None, comment=None, **kw):
        self.calls.append(("list", name, type, comment))
        recs = self.existing
        if name is not None:
            recs = [r for r in recs if r.name == name]
        if comment is not None:
            recs = [r for r in recs if r.comment == comment["exact"]]
        return SimpleNamespace(result=recs) if name is not None else list(recs)

    def create(self, zone_id, **data):
        self.calls.append(("create", data["name"], data["comment"]))
        self.existing.append(rec(data["name"], data["content"], data["comment"]))

    def update(self, zone_id, dns_record_id, **data):
        self.calls.append(("update", dns_record_id, data["comment"]))

    def delete(self, dns_record_id, zone_id):
        self.calls.append(("delete", dns_record_id))
        self.existing = [r for r in self.existing if r.id != dns_record_id]

    def deletes(self):
        return [c[1] for c in self.calls if c[0] == "delete"]


def rec(name, content=TARGET, comment=COMMENT):
    return SimpleNamespace(id="id-" + name, name=name, content=content, comment=comment)


@pytest.fixture
def env(companion, monkeypatch):
    records = Records([rec("a.example.org"), rec("b.example.org")])
    cf = SimpleNamespace(dns=SimpleNamespace(records=records))
    monkeypatch.setattr(companion, "cf", cf, raising=False)
    dom = {"name": "example.org", "zone_id": "z1", "target_domain": TARGET, "comment": COMMENT,
           "prune": True, "excluded_sub_domains": [], "ttl": 1, "proxied": False}
    polls = []

    def fake_poll(included, excluded):
        return polls.pop(0)

    monkeypatch.setattr(companion, "poll_traefik", fake_poll)

    def cycle(result):
        polls.append(result)
        companion.check_traefik_and_sync_mappings([], [], [dom])

    return SimpleNamespace(c=companion, records=records, dom=dom, cycle=cycle)


def ok(*hosts):
    return ({h: 2 for h in hosts}, True)


def test_delete_after_two_successful_polls(env):
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == []
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == ["id-b.example.org"]


def test_not_deleted_after_one(env):
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == []


def test_counter_resets_when_host_returns(env):
    env.cycle(ok("a.example.org"))
    env.cycle(ok("a.example.org", "b.example.org"))
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == []
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == ["id-b.example.org"]


def test_failed_poll_does_not_prune_or_advance(env):
    env.cycle(ok("a.example.org"))
    env.cycle(({}, False))
    env.cycle(({}, False))
    assert env.records.deletes() == []
    assert env.c.prune_misses[("z1", "b.example.org")] == 1
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == ["id-b.example.org"]


def test_zero_routers_does_not_prune(env):
    env.cycle(({}, False))
    env.cycle(({}, False))
    assert env.records.deletes() == []
    assert env.c.prune_misses == {}


def test_untouched_other_comment_or_content(env):
    env.records.existing += [
        rec("tunnel.example.org", content="abc.cfargotunnel.com"),
        rec("other.example.org", comment="someone-else"),
        rec("nocomment.example.org", comment=None),
    ]
    for _ in range(3):
        env.cycle(ok("a.example.org"))
    assert env.records.deletes() == ["id-b.example.org"]
    names = {r.name for r in env.records.existing}
    assert {"tunnel.example.org", "other.example.org", "nocomment.example.org"} <= names


def test_other_zone_records_untouched(env):
    env.records.existing.append(rec("a.example.net"))
    for _ in range(3):
        env.cycle(ok("a.example.org"))
    assert "id-a.example.net" not in env.records.deletes()


def test_dry_run_does_not_delete(env, monkeypatch):
    monkeypatch.setattr(env.c, "DRY_RUN", True)
    env.cycle(ok("a.example.org"))
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == []
    assert env.c.prune_misses[("z1", "b.example.org")] == 0


def test_prune_off_does_nothing(env):
    env.dom["prune"] = False
    for _ in range(3):
        env.cycle(ok("a.example.org"))
    assert env.records.deletes() == []


def test_deleted_host_removed_from_synced_and_recreated(env):
    env.cycle(ok("a.example.org", "b.example.org"))
    assert "b.example.org" in env.c.synced_mappings
    env.cycle(ok("a.example.org"))
    env.cycle(ok("a.example.org"))
    assert env.records.deletes() == ["id-b.example.org"]
    assert "b.example.org" not in env.c.synced_mappings
    env.cycle(ok("a.example.org", "b.example.org"))
    creates = [c for c in env.records.calls if c[0] == "create"]
    assert creates == [("create", "b.example.org", COMMENT)]


def test_list_error_does_not_crash(env, monkeypatch):
    def fail(**kw):
        raise env.c.CloudflareAPIError("nope", request=None, body=None)
    monkeypatch.setattr(env.records, "list", fail)
    env.cycle(ok("a.example.org"))  # must not raise


def test_delete_error_is_logged_and_retried(env, monkeypatch):
    def fail(dns_record_id, zone_id):
        raise env.c.CloudflareAPIError("nope", request=None, body=None)
    monkeypatch.setattr(env.records, "delete", fail)
    env.cycle(ok("a.example.org"))
    env.cycle(ok("a.example.org"))  # delete fails -> no crash, counter kept
    assert env.c.prune_misses[("z1", "b.example.org")] == 2
