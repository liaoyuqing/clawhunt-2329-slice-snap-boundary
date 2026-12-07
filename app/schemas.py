"""HTTP schemas for the clip validation endpoint."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator


class WordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def _ordered(self) -> "WordIn":
        if self.end_ms <= self.start_ms:
            raise ValueError("word end_ms must be greater than start_ms")
        return self


class SubtitleLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str
    words: list[WordIn] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ordered(self) -> "SubtitleLineIn":
        if self.end_ms <= self.start_ms:
            raise ValueError("line end_ms must be greater than start_ms")
        return self


class RequestedClipIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: str = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    rank: int = Field(ge=1)
    title: str | None = None

    @model_validator(mode="after")
    def _ordered(self) -> "RequestedClipIn":
        if self.end_ms <= self.start_ms:
            raise ValueError("clip end_ms must be greater than start_ms")
        return self


class SensitiveSpanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    disposition: str = Field(pattern="^(keep|pending|remove|need_license)$")
    label: str | None = None

    @model_validator(mode="after")
    def _ordered(self) -> "SensitiveSpanIn":
        if self.end_ms <= self.start_ms:
            raise ValueError("span end_ms must be greater than start_ms")
        return self


class ClipValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    org_id: uuid.UUID
    site_id: uuid.UUID
    source_task_id: uuid.UUID
    created_by: uuid.UUID | None = None
    subtitles: list[SubtitleLineIn] = Field(min_length=1)
    requested_clips: list[RequestedClipIn] = Field(min_length=1)
    sensitive_spans: list[SensitiveSpanIn] = Field(default_factory=list)
    persist: bool = False


class ClipValidationResponse(BaseModel):
    report: dict
    persisted: bool
    output_version_id: uuid.UUID | None = None
    version_no: int | None = None
