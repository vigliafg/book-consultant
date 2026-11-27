"""Gateway LLM dell'applicazione (OpenRouter come default)."""

from .client import (
    DEFAULT_MAX_TOKENS,
    ChatMessage,
    ChatResult,
    LLMGateway,
    ProviderConfig,
    StreamEvent,
    Usage,
)
from .errors import (
    AccessDeniedError,
    AuthenticationError,
    CreditError,
    GatewayError,
    GatewayTimeoutError,
    InvalidResponseError,
    MissingKeyError,
    NetworkError,
    ProviderUnavailableError,
    RateLimitError,
)

__all__ = [
    "DEFAULT_MAX_TOKENS",
    "AccessDeniedError",
    "AuthenticationError",
    "ChatMessage",
    "ChatResult",
    "CreditError",
    "GatewayError",
    "GatewayTimeoutError",
    "InvalidResponseError",
    "LLMGateway",
    "MissingKeyError",
    "NetworkError",
    "ProviderConfig",
    "ProviderUnavailableError",
    "RateLimitError",
    "StreamEvent",
    "Usage",
]
