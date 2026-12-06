import pytest


def dom(companion, name="example.org", **kw):
    d = {"name": name, "zone_id": "z1", "target_domain": "lb.example.org", "comment": "managed",
         "prune": False, "excluded_sub_domains": [], "ttl": 1, "proxied": False}
    d.update(kw)
    return d


@pytest.mark.parametrize("name,zone,expected", [
    ("a.example.org", "example.org", True),
    ("example.org", "example.org", True),
    ("A.Example.ORG.", "example.org", True),
    ("a.example.org.evil.net", "example.org", False),
    ("xexample.org", "example.org", False),
])
def test_in_zone(companion, name, zone, expected):
    assert companion.in_zone(name, zone) is expected


def test_excluded_sub_domain_suffix(companion):
    d = dom(companion, excluded_sub_domains=["int"])
    assert companion.is_domain_excluded("a.int.example.org", d)
    assert companion.is_domain_excluded("int.example.org", d)
    assert not companion.is_domain_excluded("a.example.org", d)
    assert not companion.is_domain_excluded("a.print.example.org", d)


def test_point_domain_ignores_lookalike(companion, monkeypatch):
    calls = []

    class Records:
        def list(self, **kw):
            calls.append(("list", kw))
            return type("P", (), {"result": []})()

        def create(self, **kw):
            calls.append(("create", kw))

    monkeypatch.setattr(companion, "cf", type("CF", (), {"dns": type("D", (), {"records": Records()})()})(), raising=False)
    assert companion.point_domain("a.example.org.evil.net", [dom(companion)])
    assert calls == []
    companion.point_domain("a.example.org", [dom(companion)])
    assert [c[0] for c in calls] == ["list", "create"]
    assert calls[1][1]["comment"] == "managed"


def test_prune_parsing(companion, monkeypatch):
    monkeypatch.setenv("DOMAIN7", "example.org")
    monkeypatch.setenv("DOMAIN7_ZONE_ID", "z7")
    monkeypatch.setenv("DOMAIN7_COMMENT", "managed")
    monkeypatch.setenv("DOMAIN7_PRUNE", "true")
    monkeypatch.setenv("DOMAIN8", "example.net")
    monkeypatch.setenv("DOMAIN8_ZONE_ID", "z8")
    doms = {d["name"]: d for d in companion.init_doms_from_env()}
    assert doms["example.org"]["prune"] is True
    assert doms["example.net"]["prune"] is False


def test_validate_prune_ok(companion):
    assert companion.validate_prune([dom(companion, prune=True)]) == []


def test_validate_prune_no_comment(companion):
    errs = companion.validate_prune([dom(companion, prune=True, comment=None)])
    assert len(errs) == 1 and "COMMENT" in errs[0]


def test_validate_prune_needs_traefik(companion, monkeypatch):
    monkeypatch.setattr(companion, "ENABLE_TRAEFIK_POLL", False)
    errs = companion.validate_prune([dom(companion, prune=True)])
    assert len(errs) == 1 and "ENABLE_TRAEFIK_POLL" in errs[0]


def test_validate_prune_rejects_docker_poll(companion, monkeypatch):
    monkeypatch.setattr(companion, "ENABLE_DOCKER_POLL", True)
    errs = companion.validate_prune([dom(companion, prune=True)])
    assert len(errs) == 1 and "ENABLE_DOCKER_POLL" in errs[0]


def test_validate_prune_ignored_when_off(companion, monkeypatch):
    monkeypatch.setattr(companion, "ENABLE_TRAEFIK_POLL", False)
    assert companion.validate_prune([dom(companion, comment=None)]) == []
