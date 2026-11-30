from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_add_route_writes_config_and_keeps_secret_out_of_files(controller, tmp_path):
    item = controller.add_route("openai", "gpt-4o", "sk-secret-value-123")

    assert item.litellm_model == "openai/gpt-4o"
    assert item.env_name.startswith("ROUTE_KEY_")

    config_text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    routes_text = (tmp_path / "routes.json").read_text(encoding="utf-8")

    assert "sk-secret-value-123" not in config_text
    assert "sk-secret-value-123" not in routes_text
    assert "os.environ/" in config_text
    assert item.env_name in config_text

    assert controller.secrets.get_api_key(item.env_name) == "sk-secret-value-123"


def test_model_prefix_not_duplicated(controller):
    item = controller.add_route("openai", "openai/gpt-4o", "sk-x")
    assert item.litellm_model == "openai/gpt-4o"


def test_custom_provider_requires_api_base(controller):
    with pytest.raises(ValueError):
        controller.add_route("custom", "my-model", "sk-x", api_base="")


def test_remove_route_deletes_secret_and_config(controller, tmp_path):
    item = controller.add_route("openai", "gpt-4o", "sk-secret")
    controller.remove_route(item.env_name)

    assert controller.secrets.get_api_key(item.env_name) is None
    assert controller.list_routes() == []
    config_text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert "model_list: []" in config_text


def test_update_route_changes_model_keeps_key(controller):
    item = controller.add_route("openai", "gpt-4o", "sk-secret")
    updated = controller.update_route(item.env_name, "anthropic", "claude-3-5-sonnet", None)

    assert updated.litellm_model == "anthropic/claude-3-5-sonnet"
    assert updated.env_name == item.env_name
    assert controller.secrets.get_api_key(item.env_name) == "sk-secret"


def test_update_route_replaces_key_when_provided(controller):
    item = controller.add_route("openai", "gpt-4o", "sk-old")
    controller.update_route(item.env_name, "openai", "gpt-4o", "sk-new")
    assert controller.secrets.get_api_key(item.env_name) == "sk-new"


def test_disable_route_excludes_from_config(controller, tmp_path):
    item = controller.add_route("openai", "gpt-4o", "sk-secret")
    controller.set_route_enabled(item.env_name, False)

    config_text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert item.env_name not in config_text
    assert controller.list_routes()[0].enabled is False


def test_master_key_is_generated_and_stored(controller):
    key = controller.master_key()
    assert key.startswith("sk-")
    assert controller.master_key() == key


def test_master_key_not_written_to_files(controller, tmp_path):
    key = controller.master_key()
    controller.add_route("openai", "gpt-4o", "sk-secret")
    config_text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert key not in config_text
    assert "os.environ/LITELLM_MASTER_KEY" in config_text


def test_incompatible_models_rejected_in_same_group(controller):
    controller.add_route("openai", "gpt-4o", "sk-secret", model_alias="unified")
    with pytest.raises(ValueError) as exc:
        controller.add_route("openai", "text-embedding-3-small", "sk-secret2", model_alias="unified")
    assert "несовместим" in str(exc.value).lower()


def test_incompatible_models_allowed_in_different_groups(controller):
    controller.add_route("openai", "gpt-4o", "sk-secret", model_alias="chat")
    item = controller.add_route(
        "openai", "text-embedding-3-small", "sk-secret2", model_alias="embeddings"
    )
    assert item.model_alias == "embeddings"


def test_env_names_are_unique_after_removal(controller):
    first = controller.add_route("openai", "gpt-4o", "sk-1")
    controller.remove_route(first.env_name)
    second = controller.add_route("openai", "gpt-4o-mini", "sk-2")
    assert second.env_name == first.env_name


def test_config_backup_created(controller, tmp_path):
    controller.add_route("openai", "gpt-4o", "sk-secret")
    controller.rebuild_config()
    backups = list((tmp_path / "backups").glob("config.yaml.backup-*"))
    assert backups


def test_routes_json_structure(controller, tmp_path):
    controller.add_route("openai", "gpt-4o", "sk-secret")
    data = json.loads((tmp_path / "routes.json").read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert data[0]["provider"] == "OpenAI"
    assert "api_key" not in data[0]


def test_manual_routing_selects_single_model(controller, tmp_path):
    first = controller.add_route("openai", "gpt-4o", "sk-1")
    controller.add_route("anthropic", "claude-3-5-sonnet", "sk-2")

    settings = controller.load_settings()
    settings.manual_route_env = first.env_name
    controller.save_settings(settings)

    config_text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert first.env_name in config_text
    assert "ROUTE_KEY_0002" not in config_text


def test_routing_strategy_written_to_config(controller, tmp_path):
    controller.add_route("openai", "gpt-4o", "sk-1")
    settings = controller.load_settings()
    settings.routing_strategy = "least-busy"
    settings.num_retries = 5
    controller.save_settings(settings)

    config_text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert "least-busy" in config_text
    assert "num_retries: 5" in config_text


def test_backup_contains_previous_config(controller, tmp_path):
    controller.add_route("openai", "gpt-4o", "sk-1")
    controller.rebuild_config()
    backups = list((tmp_path / "backups").glob("config.yaml.backup-*"))
    assert backups
    assert any(b.stat().st_size > 0 for b in backups)


def test_manual_route_rejects_disabled_connection(controller):
    item = controller.add_route("openai", "gpt-4o", "sk-1")
    settings = controller.load_settings()
    settings.manual_route_env = item.env_name
    controller.save_settings(settings)
    routes = controller.list_routes()
    routes[0].enabled = False
    controller.storage.save_routes(routes)

    with pytest.raises(RuntimeError) as exc:
        controller.storage.resolve_active_routes(controller.list_routes(), controller.load_settings())
    assert "отключён" in str(exc.value)
    with pytest.raises(RuntimeError):
        controller.start_server()


def test_disabling_manual_route_resets_selection(controller):
    item = controller.add_route("openai", "gpt-4o", "sk-1")
    settings = controller.load_settings()
    settings.manual_route_env = item.env_name
    controller.save_settings(settings)
    controller.set_route_enabled(item.env_name, False)
    assert controller.load_settings().manual_route_env == ""


def test_add_route_rolls_back_when_secret_write_fails(controller, monkeypatch, tmp_path):
    def fail(*_args, **_kwargs):
        raise RuntimeError("keyring недоступен")

    monkeypatch.setattr(controller.secrets, "set_api_key", fail)
    with pytest.raises(RuntimeError):
        controller.add_route("openai", "gpt-4o", "sk-secret")
    assert controller.list_routes() == []
    assert "ROUTE_KEY_0001" not in (tmp_path / "config.yaml").read_text(encoding="utf-8")
