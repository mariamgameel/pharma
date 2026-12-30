import pytest


@pytest.fixture(autouse=True)
def service_settings(monkeypatch):
    monkeypatch.setenv("NEXUS_SERVICE_API_KEY", "test-service-key")
    monkeypatch.setenv("SAUDI_PHI_ENCRYPTION_KEY", "test-phi-key")
