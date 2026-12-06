import importlib.machinery
import importlib.util
import os
import pathlib

import pytest

# Must be set before the script is imported: it configures logging at import time.
os.environ.setdefault("LOG_TYPE", "CONSOLE")
os.environ.setdefault("LOG_LEVEL", "DEBUG")

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "install/usr/sbin/cloudflare-companion"


@pytest.fixture(scope="session")
def _module():
    loader = importlib.machinery.SourceFileLoader("companion", str(SCRIPT))
    spec = importlib.util.spec_from_loader("companion", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture
def companion(_module, monkeypatch):
    """The script module with clean mutable state for each test."""
    monkeypatch.setattr(_module, "synced_mappings", {})
    monkeypatch.setattr(_module, "prune_misses", {})
    monkeypatch.setattr(_module, "DRY_RUN", False)
    monkeypatch.setattr(_module, "REFRESH_ENTRIES", False)
    monkeypatch.setattr(_module, "ENABLE_DOCKER_POLL", False)
    monkeypatch.setattr(_module, "ENABLE_TRAEFIK_POLL", True)
    monkeypatch.setattr(_module, "target_domain", "tunnel.example.org", raising=False)
    return _module
