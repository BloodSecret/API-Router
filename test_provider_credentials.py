from pathlib import Path


def test_credentials_live_only_in_keyring_and_are_deleted(controller, fake_keyring, tmp_path: Path):
    provider = controller.create_provider({
        "name": "Test API", "adapter": "openai", "base_url": "https://api.example.test/v1",
        "protocol": "openai",
    })
    first = controller.create_credential({
        "provider_id": provider["id"], "name": "Primary", "priority": 2,
        "api_key": "sk-never-write-this-secret",
    })
    second = controller.create_credential({
        "provider_id": provider["id"], "name": "Backup",
        "api_key": "sk-another-secret",
    })
    assert first["keyring_ref"] != second["keyring_ref"]
    assert fake_keyring.get_password(controller.secrets.service_name, first["keyring_ref"]) == "sk-never-write-this-secret"
    assert fake_keyring.get_password(controller.secrets.service_name, second["keyring_ref"]) == "sk-another-secret"
    controller.update_credential(first["id"], {"api_key": "sk-rotated-secret", "priority": 4})
    assert fake_keyring.get_password(controller.secrets.service_name, first["keyring_ref"]) == "sk-rotated-secret"
    assert controller.get_registry().get_credential(first["id"])["priority"] == 4
    db_bytes = (controller.root / "database" / "router.db").read_bytes()
    assert b"sk-never-write-this-secret" not in db_bytes
    assert b"sk-rotated-secret" not in db_bytes
    assert b"sk-another-secret" not in db_bytes
    for path in controller.root.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".json", ".yaml", ".yml", ".log"}:
            content = path.read_bytes()
            assert b"sk-never-write-this-secret" not in content
            assert b"sk-rotated-secret" not in content
            assert b"sk-another-secret" not in content
    controller.delete_credential(first["id"])
    assert fake_keyring.get_password(controller.secrets.service_name, first["keyring_ref"]) is None
    assert controller.get_registry().find_credential_by_ref(first["keyring_ref"]) is None
    assert controller.has_secret(second["keyring_ref"])


def test_provider_cannot_be_deleted_while_it_owns_keys(controller, fake_keyring):
    provider = controller.create_provider({
        "name": "Keep until keys removed", "adapter": "openai",
        "base_url": "https://api.example.test/v1", "protocol": "openai",
    })
    credential = controller.create_credential({
        "provider_id": provider["id"], "name": "Retained", "api_key": "sk-provider-delete-test",
    })
    import pytest
    with pytest.raises(ValueError, match="удалите все API-ключи"):
        controller.delete_provider(provider["id"])
    controller.delete_credential(credential["id"])
    controller.delete_provider(provider["id"])


def test_azure_entra_client_secret_is_keyring_only_and_refreshable(controller, fake_keyring):
    provider = controller.create_provider({
        "name": "Azure OpenAI", "adapter": "azure",
        "base_url": "https://resource.openai.azure.com/", "protocol": "openai",
    })

    credential = controller.create_azure_oauth_credential({
        "provider_id": provider["id"], "name": "Entra primary",
        "tenant_id": "tenant-id-123", "client_id": "client-id-456",
        "client_secret": "do-not-write-this-client-secret", "model": "deployment-a",
    })
    controller.rebuild_config()

    assert credential["auth_type"] == "azure_entra_client_credentials"
    assert credential["auth_config"] == {
        "tenant_id": "tenant-id-123", "client_id": "client-id-456",
        "azure_scope": "https://cognitiveservices.azure.com/.default",
    }
    assert fake_keyring.get_password(controller.secrets.service_name, credential["keyring_ref"]) == "do-not-write-this-client-secret"
    registry_bytes = (controller.root / "database" / "router.db").read_bytes()
    assert b"do-not-write-this-client-secret" not in registry_bytes
    assert b"do-not-write-this-client-secret" not in (controller.root / "config.yaml").read_bytes()
    assert "do-not-write-this-client-secret" not in controller.server._redact(
        "provider exception contained do-not-write-this-client-secret"
    )


def test_azure_entra_source_config_uses_env_secret_and_refreshable_entra_fields(controller, fake_keyring):
    import yaml

    provider = controller.create_provider({
        "name": "Azure OpenAI", "adapter": "azure",
        "base_url": "https://resource.openai.azure.com/", "protocol": "openai",
    })
    credential = controller.create_azure_oauth_credential({
        "provider_id": provider["id"], "name": "Entra primary",
        "tenant_id": "tenant-id-123", "client_id": "client-id-456",
        "client_secret": "azure-secret-marker", "model": "deployment-a",
    })

    controller.rebuild_config()
    config = yaml.safe_load((controller.root / "config.yaml").read_text(encoding="utf-8"))
    source = next(
        item for item in config["model_list"]
        if item["litellm_params"].get("model") == "azure/deployment-a"
    )["litellm_params"]

    assert "api_key" not in source
    assert source["client_secret"] == f"os.environ/{credential['keyring_ref']}"
    assert source["tenant_id"] == "tenant-id-123"
    assert source["client_id"] == "client-id-456"
    assert (controller.root / "config.yaml").read_text(encoding="utf-8").find("azure-secret-marker") == -1

    env = controller.server.build_env(controller.smart_routes(), controller.load_settings())
    assert env[credential["keyring_ref"]] == "azure-secret-marker"


def test_azure_entra_check_validates_oauth_without_exposing_token(controller, monkeypatch):
    provider = controller.create_provider({
        "name": "Azure OpenAI", "adapter": "azure",
        "base_url": "https://resource.openai.azure.com/", "protocol": "openai",
    })
    credential = controller.create_azure_oauth_credential({
        "provider_id": provider["id"], "name": "Entra primary",
        "tenant_id": "tenant-id", "client_id": "client-id", "client_secret": "client-secret",
    })
    requested = []

    def acquire(tenant_id, client_id, client_secret, scope):
        requested.append((tenant_id, client_id, client_secret, scope))
        return "short-lived-access-token"

    monkeypatch.setattr("app.core.oauth.acquire_azure_access_token", acquire)
    result = controller.check_credential(credential["id"])

    assert requested == [(
        "tenant-id", "client-id", "client-secret", "https://cognitiveservices.azure.com/.default",
    )]
    assert "short-lived-access-token" not in repr(result)
    assert "Deployment ID" in result["status"]


def test_azure_entra_discovery_does_not_create_or_hide_non_deployment_model_ids(controller):
    provider = controller.create_provider({
        "name": "Azure OpenAI", "adapter": "azure",
        "base_url": "https://resource.openai.azure.com/", "protocol": "openai",
    })
    credential = controller.create_azure_oauth_credential({
        "provider_id": provider["id"], "name": "Entra primary",
        "tenant_id": "tenant-id", "client_id": "client-id",
        "client_secret": "client-secret", "model": "my-gpt4o-deployment",
    })
    before = controller.get_registry().list_models(include_inactive=True)

    result = controller.discover_models(credential["id"], complete=True)

    assert result[credential["id"]]["manual_required"] is True
    assert [s["model_id"] for model in before for s in model["sources"]] == ["my-gpt4o-deployment"]
    after = controller.get_registry().list_models(include_inactive=True)
    assert [s["model_id"] for model in after for s in model["sources"]] == ["my-gpt4o-deployment"]


def test_azure_entra_requires_https_and_cannot_be_reconfigured_as_another_adapter(controller, fake_keyring):
    provider = controller.create_provider({
        "name": "Azure OpenAI", "adapter": "azure",
        "base_url": "http://resource.openai.azure.com/", "protocol": "openai",
    })
    import pytest
    with pytest.raises(ValueError, match="HTTPS"):
        controller.create_azure_oauth_credential({
            "provider_id": provider["id"], "tenant_id": "tenant", "client_id": "client",
            "client_secret": "secret",
        })
    assert controller.get_registry().list_credentials(provider["id"]) == []
    assert not any(ref == "ROUTE_KEY_0001" for (_service, ref) in fake_keyring.data)

    secure = controller.create_provider({
        "name": "Azure secure", "adapter": "azure",
        "base_url": "https://resource.openai.azure.com/", "protocol": "openai",
    })
    controller.create_azure_oauth_credential({
        "provider_id": secure["id"], "tenant_id": "tenant", "client_id": "client",
        "client_secret": "secret",
    })
    with pytest.raises(ValueError, match="Adapter `azure`"):
        controller.update_provider(secure["id"], {"adapter": "openai"})
