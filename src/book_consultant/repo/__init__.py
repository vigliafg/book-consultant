"""Repository tipizzati."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .assets import AssetRepository
from .blocks import BlockRepository
from .content import DocumentContentRepository
from .documents import DocumentRepository
from .errors import Conflict, NotFound, RepositoryError, ValidationError
from .index import SearchIndexRepository
from .projects import ProjectRepository
from .revisions import RevisionRepository
from .sections import SectionRepository
from .sessions import SessionRepository
from .sources import SourceRepository

__all__ = [
    "AssetRepository",
    "BlockRepository",
    "Conflict",
    "DocumentContentRepository",
    "DocumentRepository",
    "NotFound",
    "ProjectRepository",
    "Repositories",
    "RepositoryError",
    "RevisionRepository",
    "SearchIndexRepository",
    "SectionRepository",
    "SessionRepository",
    "SourceRepository",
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
    assets: AssetRepository
    sources: SourceRepository
    sessions: SessionRepository
    index: SearchIndexRepository

    @classmethod
    def from_connection(cls, conn: sqlite3.Connection) -> Repositories:
        return cls(
            projects=ProjectRepository(conn),
            documents=DocumentRepository(conn),
            sections=SectionRepository(conn),
            blocks=BlockRepository(conn),
            revisions=RevisionRepository(conn),
            content=DocumentContentRepository(conn),
            assets=AssetRepository(conn),
            sources=SourceRepository(conn),
            sessions=SessionRepository(conn),
            index=SearchIndexRepository(conn),
        )
