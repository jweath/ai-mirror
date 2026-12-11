"""Read-only final-delivery links, separately supplied on an approved private mount.

No roster, submissions or source URLs belong in the repository or static assets.
An unset path is deliberately disconnected, not evidence of missing work.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import ROOT

FIELDS = ("final_commit", "presentation", "promo_video", "reflection")


class FinalDelivery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    final_commit: list[str] = Field(default_factory=list, max_length=12)
    presentation: list[str] = Field(default_factory=list, max_length=12)
    promo_video: list[str] = Field(default_factory=list, max_length=12)
    reflection: list[str] = Field(default_factory=list, max_length=12)

    @field_validator(*FIELDS, mode="before")
    @classmethod
    def link_list(cls, value):
        return [value] if isinstance(value, str) and value else [] if value == "" else value

    @field_validator(*FIELDS)
    @classmethod
    def safe_url(cls, values):
        for value in values:
            parts = urlsplit(value)
            if (len(value) > 2000 or parts.scheme != "https" or not parts.hostname
                    or parts.username or parts.password or any(char.isspace() for char in value)):
                raise ValueError("Use a plain HTTPS artifact URL")
            # Tokens and signed-download URLs are not durable submission references.
            if any(key in parts.query.lower() for key in ("token=", "signature=", "credential=", "key=")):
                raise ValueError("Use the original artifact page, not a credential-bearing download URL")
        return list(dict.fromkeys(values))


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    projects: dict[str, FinalDelivery]


def read_delivery(catalog_path: str, project_id: str):
    empty = {key: [] for key in FIELDS}
    if not catalog_path:
        return {"status": "not_connected", "links": empty}
    path = Path(catalog_path)
    # Never permit the private catalog in the source tree or an assets directory.
    resolved = path.resolve()
    if not path.is_absolute() or resolved.is_relative_to(ROOT.resolve()):
        raise ValueError("Final-delivery catalog requires a separate private mount")
    if path.stat().st_size > 1_000_000:
        raise ValueError("Final-delivery catalog exceeds its read limit")
    catalog = Catalog.model_validate(json.loads(path.read_text(encoding="utf-8")))
    delivery = catalog.projects.get(project_id)
    return {"status": "cataloged_links" if delivery else "not_cataloged",
            "links": delivery.model_dump() if delivery else empty}
