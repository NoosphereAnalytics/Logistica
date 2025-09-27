"""Pydantic model for processed artifacts stored per entity."""

from datetime import datetime, UTC
from typing import Optional

from pydantic import BaseModel, Field


class ProcessedData(BaseModel):
    """Metadata for a processed text artifact and its labels.

    This mirrors the DB `processed_data` with a focus on stable identifiers.
    """

    entity_id: int = Field(..., description="FK to entities.entity_id")
    md5: str = Field(..., description="MD5 of the original raw content")
    filename: str = Field(..., description="Name of the processed file.")
    datapath: str = Field(..., description="The path to this file in the datastore.")
    labels_json: Optional[str] = Field(
        default=None, description="Optional labels JSON string for convenience"
    )
    processed_utc: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds") + "Z"
    )

