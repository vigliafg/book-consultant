"""Repository tipizzati."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .blocks import BlockRepository
from .content import DocumentContentRepository
from .documents import DocumentRepository
from .errors import NotFound, RepositoryError, ValidationError
from .projects import ProjectRepository
from .revisions import RevisionRepository
from .sections import SectionRepository

__all__ = [
    "BlockRepository",
    "DocumentContentRepository",
    "DocumentRepository",
    "NotFound",
    "ProjectRepository",
    "Repositories",
    "RepositoryError",
    "RevisionRepository",
    "SectionRepository",
    "ValidationError",
]


@dataclass(frozen=True)
class Repositories:
    projects: ProjectRepository
    documents: DocumentRepository
    sections: SectionRepository
    blocks: BlockRepository
    revisions: RevisionRepository
    content: DocumentContentRepository

    @classmethod
    def from_connection(cls, conn: sqlite3.Connection) -> Repositories:
        return cls(
            projects=ProjectRepository(conn),
            documents=DocumentRepository(conn),
            sections=SectionRepository(conn),
            blocks=BlockRepository(conn),
            revisions=RevisionRepository(conn),
            content=DocumentContentRepository(conn),
        )
