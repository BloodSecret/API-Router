from __future__ import annotations

import pytest


def test_azure_entra_access_token_is_requested_and_credential_closed(monkeypatch):
    from app.core.oauth import acquire_azure_access_token

    captured = {}

    class FakeCredential:
        def __init__(self, *, tenant_id, client_id, client_secret):
            captured.update(tenant_id=tenant_id, client_id=client_id, client_secret=client_secret)

        def get_token(self, scope):
            captured["scope"] = scope
            return type("AccessToken", (), {"token": "short-lived-access-token"})()

        def close(self):
            captured["closed"] = True

    monkeypatch.setattr("azure.identity.ClientSecretCredential", FakeCredential)
    value = acquire_azure_access_token(
        tenant_id="tenant", client_id="application", client_secret="secret-value",
    )

    assert value == "short-lived-access-token"
    assert captured == {
        "tenant_id": "tenant", "client_id": "application", "client_secret": "secret-value",
        "scope": "https://cognitiveservices.azure.com/.default", "closed": True,
    }


def test_azure_entra_auth_errors_do_not_disclose_secrets(monkeypatch):
    from app.core.oauth import AzureOAuthError, acquire_azure_access_token

    class FailingCredential:
        def __init__(self, **_kwargs):
            pass

        def get_token(self, _scope):
            raise RuntimeError("HTTP failed, client_secret=secret-value")

        def close(self):
            pass

    monkeypatch.setattr("azure.identity.ClientSecretCredential", FailingCredential)
    with pytest.raises(AzureOAuthError) as error:
        acquire_azure_access_token("tenant", "application", "secret-value")

    assert "secret-value" not in str(error.value)
