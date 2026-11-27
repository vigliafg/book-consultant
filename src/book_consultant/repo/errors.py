"""Errori dei repository."""

from __future__ import annotations


class RepositoryError(Exception):
    """Base degli errori di persistenza."""


class NotFound(RepositoryError):
    """Entità richiesta assente o cancellata."""


class ValidationError(RepositoryError, ValueError):
    """Dati non validi per l'operazione."""


class Conflict(RepositoryError):
    """Il target è cambiato rispetto alla proposta o alla revisione attesa."""
