from __future__ import annotations

import hashlib
import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel

from app.llm.providers import Provider

logger = logging.getLogger(__name__)

_MODEL_CACHE: OrderedDict[tuple, BaseChatModel] = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_SIZE = 64


@dataclass(frozen=True)
class ModelConfig:
    provider: Provider
    api_key: str
    model: str
    base_url: str | None = None
    temperature: float = 0.7
    max_tokens: int = 2048

    def cache_key(self) -> tuple:
        key_hash = hashlib.sha256(self.api_key.encode()).hexdigest()
        return (
            self.provider.value,
            key_hash,
            self.base_url,
            self.model,
            self.temperature,
            self.max_tokens,
        )


def get_chat_model(config: ModelConfig) -> BaseChatModel:
    """Return a cached chat model instance for the given user configuration."""
    key = config.cache_key()
    with _CACHE_LOCK:
        cached = _MODEL_CACHE.get(key)
        if cached is not None:
            _MODEL_CACHE.move_to_end(key)
            return cached

    model = _build_chat_model(config)

    with _CACHE_LOCK:
        _MODEL_CACHE[key] = model
        while len(_MODEL_CACHE) > _CACHE_SIZE:
            _MODEL_CACHE.popitem(last=False)
    return model


def _build_chat_model(config: ModelConfig) -> BaseChatModel:
    match config.provider:
        case Provider.OPENAI_COMPATIBLE:
            if not config.base_url:
                raise ValueError("base_url is required for OpenAI-compatible providers")
            from langchain_openai import ChatOpenAI
            from pydantic import SecretStr

            return ChatOpenAI(
                model=config.model,
                api_key=SecretStr(config.api_key),
                base_url=config.base_url,
                temperature=config.temperature,
                max_tokens=config.max_tokens,
                timeout=90,
                max_retries=1,
                stream_usage=True,
            )
        case Provider.ANTHROPIC:
            from langchain_anthropic import ChatAnthropic
            from pydantic import SecretStr

            kwargs: dict[str, object] = {
                "model": config.model,
                "api_key": SecretStr(config.api_key),
                "temperature": config.temperature,
                "max_tokens": config.max_tokens,
                "timeout": 90,
                "max_retries": 1,
            }
            if config.base_url:
                kwargs["base_url"] = config.base_url
            return ChatAnthropic(**kwargs)  # type: ignore[arg-type]
        case Provider.GOOGLE:
            from langchain_google_genai import ChatGoogleGenerativeAI
            from pydantic import SecretStr

            return ChatGoogleGenerativeAI(
                model=config.model,
                google_api_key=SecretStr(config.api_key),
                temperature=config.temperature,
                max_output_tokens=config.max_tokens,
                timeout=90,
                max_retries=1,
            )
        case _:
            raise ValueError(f"Unsupported provider: {config.provider}")
