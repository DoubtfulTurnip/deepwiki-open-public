from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RepositorySource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["repository"] = "repository"
    id: str = Field(default_factory=lambda: uuid4().hex)
    url: str
    repo_type: Literal["github", "gitlab", "bitbucket", "local"]

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("repository URL or path is required")
        return value


class DocumentationSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["documentation"] = "documentation"
    id: str = Field(default_factory=lambda: uuid4().hex)
    url: str
    max_pages: int = Field(default=200, ge=1, le=2000)
    max_depth: int = Field(default=6, ge=0, le=20)
    use_docling: bool = True
    last_ingested_at: datetime | None = None
    content_hash: str | None = None
    document_count: int = Field(default=0, ge=0)
    last_error: str | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        if not value.startswith("https://"):
            raise ValueError("documentation sources must use HTTPS")
        return value


CollectionSource = Annotated[
    RepositorySource | DocumentationSource, Field(discriminator="kind")
]


class Collection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: uuid4().hex)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    language: str = Field(default="en", min_length=2, max_length=16)
    provider: str = "google"
    model: str | None = None
    sources: list[CollectionSource] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    indexed_at: datetime | None = None
    index_revision: str | None = None
    index_state: Literal["empty", "stale", "indexing", "ready", "failed"] = "empty"

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("collection name is required")
        return value

    @model_validator(mode="after")
    def one_repository_only(self):
        if sum(isinstance(source, RepositorySource) for source in self.sources) > 1:
            raise ValueError("a collection may contain only one repository source")
        source_ids = [source.id for source in self.sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("collection source identifiers must be unique")
        return self

    @computed_field
    @property
    def repository(self) -> RepositorySource | None:
        return next(
            (source for source in self.sources if isinstance(source, RepositorySource)),
            None,
        )

    @computed_field
    @property
    def documentation(self) -> list[DocumentationSource]:
        return [
            source for source in self.sources if isinstance(source, DocumentationSource)
        ]


class CollectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    language: str = "en"
    provider: str = "google"
    model: str | None = None
    repository: RepositorySource | None = None


class DocumentationSourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    max_pages: int = Field(default=200, ge=1, le=2000)
    max_depth: int = Field(default=6, ge=0, le=20)
    use_docling: bool = True
