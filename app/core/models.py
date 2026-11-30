from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

DEFAULT_MODEL_ALIAS = "unified"

PROVIDERS: dict[str, tuple[str, str]] = {
    "openai": ("OpenAI", "openai"),
    "anthropic": ("Anthropic", "anthropic"),
    "gemini": ("Google Gemini", "gemini"),
    "openrouter": ("OpenRouter", "openrouter"),
    "deepseek": ("DeepSeek", "deepseek"),
    "mistral": ("Mistral", "mistral"),
    "groq": ("Groq", "groq"),
    "together_ai": ("Together AI", "together_ai"),
    "custom": ("Другой OpenAI-compatible", "openai"),
}

ROUTING_STRATEGIES: dict[str, str] = {
    "simple-shuffle": "Автоматическая балансировка (simple-shuffle)",
    "least-busy": "Наименее загруженный (least-busy)",
    "latency-based-routing": "Минимальная задержка (latency-based-routing)",
}

MODEL_CAPABILITY_LABELS: dict[str, str] = {
    "chat": "Chat / Text",
    "embedding": "Embeddings",
    "image": "Image Generation",
    "audio": "Audio / Speech",
}


def infer_model_capability(litellm_model: str) -> str:
    """Определяет тип модели для предотвращения смешивания несовместимых моделей в одной группе."""
    name = litellm_model.lower()
    if any(token in name for token in ("embedding", "embed-", "/embed", "bge-", "e5-")):
        return "embedding"
    if any(token in name for token in ("dall-e", "imagen", "flux", "stable-diffusion", "gpt-image")):
        return "image"
    if any(token in name for token in ("whisper", "tts-", "audio", "speech")):
        return "audio"
    return "chat"


@dataclass
class RouteItem:
    provider: str
    litellm_model: str
    env_name: str
    api_base: str = ""
    model_alias: str = DEFAULT_MODEL_ALIAS
    enabled: bool = True
    capability: str = ""

    def __post_init__(self) -> None:
        if not self.model_alias:
            self.model_alias = DEFAULT_MODEL_ALIAS
        if not self.capability:
            self.capability = infer_model_capability(self.litellm_model)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RouteItem":
        litellm_model = str(data.get("litellm_model", "")).strip()
        return cls(
            provider=str(data.get("provider", "")).strip(),
            litellm_model=litellm_model,
            env_name=str(data.get("env_name", "")).strip(),
            api_base=str(data.get("api_base", "") or "").strip(),
            model_alias=str(data.get("model_alias", DEFAULT_MODEL_ALIAS) or DEFAULT_MODEL_ALIAS).strip(),
            enabled=bool(data.get("enabled", True)),
            capability=str(data.get("capability", "") or infer_model_capability(litellm_model)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RouterSettings:
    host: str = "127.0.0.1"
    port: int = 4000
    routing_strategy: str = "simple-shuffle"
    num_retries: int = 2
    auto_start_server: bool = False
    manual_route_env: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RouterSettings":
        port_raw = data.get("port", 4000)
        try:
            port = int(port_raw)
        except (TypeError, ValueError):
            port = 4000
        if not (1 <= port <= 65535):
            port = 4000

        retries_raw = data.get("num_retries", 2)
        try:
            num_retries = max(0, min(10, int(retries_raw)))
        except (TypeError, ValueError):
            num_retries = 2

        strategy = str(data.get("routing_strategy", "simple-shuffle") or "simple-shuffle")
        if strategy not in ROUTING_STRATEGIES:
            strategy = "simple-shuffle"

        return cls(
            host=str(data.get("host", "127.0.0.1") or "127.0.0.1").strip(),
            port=port,
            routing_strategy=strategy,
            num_retries=num_retries,
            auto_start_server=bool(data.get("auto_start_server", False)),
            manual_route_env=str(data.get("manual_route_env", "") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
