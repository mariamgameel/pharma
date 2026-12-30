import pytest

KEY = "test-service-key"


@pytest.fixture(autouse=True)
def service_settings(monkeypatch):
    monkeypatch.setenv("NEXUS_SERVICE_API_KEY", KEY)
    monkeypatch.setenv("EU_TSE_SIGNING_SECRET", "test-tse-secret")
