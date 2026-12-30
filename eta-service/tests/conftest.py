import pytest


@pytest.fixture(autouse=True)
def service_key(monkeypatch):
    monkeypatch.setenv("NEXUS_SERVICE_API_KEY", "test-service-key")
