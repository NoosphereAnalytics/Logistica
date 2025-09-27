"""Metadata useful for tracking downloaded files."""

from datetime import datetime, UTC
from typing import Optional
from pydantic import BaseModel, Field


class RawData(BaseModel):
    """
    Uniform metadata stored next to every binary you fetch.

    .download files now contain this JSON (pretty-printed).
    """

    filename: str = Field(..., description="Filename on disk.")
    original_filename: str = Field(..., description="Name prior to appending hashes or other markers for bookkeeping.")
    datapath: str = Field(..., description="The path to this file in the datastore.")
    download_url: str = Field(..., description="Where we fetched it.")
    source_url: Optional[str] = Field(
        default=None, description="HTML page that linked to the download, if known."
    )
    mime_type: Optional[str] = Field(
        default=None, description="MIME type."
    )
    downloaded_utc: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds") + "Z"
    )
    md5: Optional[str] = Field(
        default=None, description="MD5 hash of the saved file."
    )
    client_id: Optional[str] = Field(
        default=None, description="Identifier for the client that downloaded this file."
    )
