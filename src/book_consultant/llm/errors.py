"""Errori del gateway LLM, con messaggi per l'utente e senza segreti."""

from __future__ import annotations


class GatewayError(Exception):
    """Errore del provider o del trasporto, già pronto per l'utente."""

    kind = "gateway"
    retryable = False

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class MissingKeyError(GatewayError):
    kind = "missing_key"


class AuthenticationError(GatewayError):
    kind = "authentication"


class AccessDeniedError(GatewayError):
    kind = "access_denied"


class CreditError(GatewayError):
    kind = "credit"


class RateLimitError(GatewayError):
    kind = "rate_limit"
    retryable = True

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, status=status)
        self.retry_after = retry_after


class ProviderUnavailableError(GatewayError):
    kind = "unavailable"
    retryable = True


class GatewayTimeoutError(GatewayError):
    kind = "timeout"
    retryable = True


class NetworkError(GatewayError):
    kind = "network"
    retryable = True


class InvalidResponseError(GatewayError):
    kind = "invalid_response"
