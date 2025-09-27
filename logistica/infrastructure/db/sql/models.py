"""Domain-agnostic core models for the pipeline."""

from sqlalchemy import (
    Column,
    Integer,
    String,
    UniqueConstraint,
    Text,
    ForeignKey,
)
from sqlalchemy.orm import relationship, Session

from logistica.infrastructure.db.sql.base import Base
from logistica.core.types.raw_data import RawData as PydRawData
from logistica.core.types.processed_data import ProcessedData as PydProcessedData
from datetime import datetime, timezone


class SQAEntity(Base):
    """Domain-agnostic entity for the pipeline.

    - domain: namespace for entity types (e.g., "www").
    - entity_type: type name within the domain (e.g., "forum").
    - name: the entity's canonical snake_case name.
    - location_json: JSON-serialized, normalized ordered key/value pairs representing Location.
    - url: optional metadata.
    """

    __tablename__ = "entities"

    entity_id = Column(Integer, primary_key=True)
    domain = Column(String, nullable=False)
    entity_type = Column(String, nullable=False)
    name = Column(String, nullable=False)
    location_json = Column(Text, nullable=False)
    url = Column(String, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "domain", "entity_type", "name", "location_json", name="_entity_uc"
        ),
    )


class SQARawData(Base):
    """Metadata tracking for each raw piece of data stored per entity.

    - download_url: url the file was downloaded from.
    - downloaded_utc: ISO8601 string when the download finished on the client.
    - original_filename: the original filename of the file.
    - filename: the name of the file stored in the datastore.
    - datapath: the normalized datastore path where the file lives.
    - md5: the md5 hash of the file's contents.
    - mime_type: the MIME type of the file, if known.
    - client_id: a unique id supplied by the client that downloaded the file or generated this metadata.
    """

    __tablename__ = "download_metadata"

    raw_data_id = Column(Integer, primary_key=True)
    md5 = Column(String, nullable=False, unique=True)
    download_url = Column(String, nullable=False)
    source_url = Column(String, nullable=True)
    downloaded_utc = Column(String, nullable=False)
    original_filename = Column(String, nullable=False)
    filename = Column(String, nullable=False)
    datapath = Column(String, nullable=False)
    mime_type = Column(String, nullable=True)
    client_id = Column(String, nullable=True)

    @classmethod
    def from_pydantic(cls, session: Session, raw: PydRawData) -> "SQARawData":
        """Upsert from a Pydantic RawData instance keyed by md5."""
        if not raw.md5:
            raise ValueError("RawData.md5 is required for upsert")

        found = session.query(cls).filter_by(md5=raw.md5).one_or_none()
        if found is None:
            found = cls(
                md5=raw.md5,
                download_url=raw.download_url,
                source_url=raw.source_url,
                downloaded_utc=raw.downloaded_utc,
                original_filename=raw.original_filename,
                filename=raw.filename,
                datapath=raw.datapath,
                mime_type=raw.mime_type,
                client_id=raw.client_id,
            )
            session.add(found)
        else:
            # Refresh mutable fields
            found.download_url = raw.download_url
            found.source_url = raw.source_url
            found.downloaded_utc = raw.downloaded_utc
            found.original_filename = raw.original_filename
            found.filename = raw.filename
            found.datapath = raw.datapath
            found.mime_type = raw.mime_type
            found.client_id = raw.client_id
        return found


class SQAProcessedData(Base):
    """Metadata tracking for each processed piece of data stored per entity.

    What differentiates Processed from Raw data is: 
        - conversion into text.
        - the addition of classification labels.

    - md5: links back to the raw content (by hash).
    - filename: name of the processed text artifact.
    - datapath: normalized path to the processed text artifact.
    - labels_json: JSON string of labels (optional, for query convenience).
    - processed_utc: timestamp when processing completed.

    Uniqueness: one row per (entity, md5, datapath).
    """

    __tablename__ = "processed_data"

    processed_data_id = Column(Integer, primary_key=True)
    entity_id = Column(Integer, ForeignKey("entities.entity_id"), nullable=False)
    md5 = Column(String, ForeignKey("download_metadata.md5"), nullable=False)
    filename = Column(String, nullable=False)
    datapath = Column(String, nullable=False)
    labels_json = Column(Text, nullable=True)
    processed_utc = Column(String, nullable=False)

    entity = relationship("SQAEntity", backref="processed_items")

    __table_args__ = (
        UniqueConstraint("entity_id", "md5", "datapath", name="_processed_uc"),
    )

    @classmethod
    def from_pydantic(
        cls, session: Session, processed: PydProcessedData
    ) -> "SQAProcessedData":
        """Upsert from a Pydantic ProcessedData instance keyed by (entity_id, md5, datapath)."""
        if not processed.entity_id:
            raise ValueError("ProcessedData.entity_id is required for upsert")
        if not processed.md5:
            raise ValueError("ProcessedData.md5 is required for upsert")

        found = (
            session.query(cls)
            .filter_by(
                entity_id=processed.entity_id,
                md5=processed.md5,
                datapath=processed.datapath,
            )
            .one_or_none()
        )
        if found is None:
            found = cls(
                entity_id=processed.entity_id,
                md5=processed.md5,
                filename=processed.filename,
                datapath=processed.datapath,
                labels_json=processed.labels_json,
                processed_utc=processed.processed_utc,
            )
            session.add(found)
        else:
            found.labels_json = processed.labels_json
            found.processed_utc = processed.processed_utc
            found.filename = processed.filename
            found.datapath = processed.datapath
        return found


class SQARawDataSync(Base):
    """Records external synchronization identifiers for raw data artifacts.

    - raw_data_id: FK to download_metadata.raw_data_id
    - target: external system identifier (e.g., "s3", "chromadb")
    - handle: the address/handle within the target (e.g., "s3://bucket/key", "UUID...")
    - synced_utc: ISO8601 string when the sync occurred

    Uniqueness: one row per (raw_data_id, target). Upsert updates the handle for that target.
    """

    __tablename__ = "raw_data_sync"

    raw_data_sync_id = Column(Integer, primary_key=True)
    raw_data_id = Column(
        Integer, ForeignKey("download_metadata.raw_data_id"), nullable=False
    )
    target = Column(String, nullable=False)
    handle = Column(String, nullable=False)
    synced_utc = Column(String, nullable=False)

    __table_args__ = (
        UniqueConstraint("raw_data_id", "target", name="_raw_sync_uc"),
    )

    @classmethod
    def upsert(
        cls,
        session: Session,
        raw_data_id: int,
        target: str,
        handle: str,
        synced_utc: str | None = None,
    ) -> "SQARawDataSync":
        ts = synced_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = (
            session.query(cls)
            .filter_by(raw_data_id=raw_data_id, target=target)
            .one_or_none()
        )
        if found is None:
            found = cls(
                raw_data_id=raw_data_id, target=target, handle=handle, synced_utc=ts
            )
            session.add(found)
        else:
            found.synced_utc = ts
            found.handle = handle
        return found

    @classmethod
    def get_handle(cls, session: Session, raw_data_id: int, target: str) -> str | None:
        row = session.query(cls).filter_by(raw_data_id=raw_data_id, target=target).one_or_none()
        return row.handle if row else None

    @classmethod
    def delete(cls, session: Session, raw_data_id: int, target: str) -> int:
        return (
            session.query(cls)
            .filter_by(raw_data_id=raw_data_id, target=target)
            .delete(synchronize_session=False)
        )


class SQAProcessedDataSync(Base):
    """Records external synchronization identifiers for processed data artifacts.

    - processed_data_id: FK to processed_data.processed_data_id
    - target: external system identifier (e.g., "s3", "chromadb")
    - handle: the address/handle within the target (e.g., "s3://bucket/key", "UUID...")
    - synced_utc: ISO8601 string when the sync occurred

    Uniqueness: one row per (processed_data_id, target). Upsert updates the handle for that target.
    """

    __tablename__ = "processed_data_sync"

    processed_data_sync_id = Column(Integer, primary_key=True)
    processed_data_id = Column(
        Integer, ForeignKey("processed_data.processed_data_id"), nullable=False
    )
    target = Column(String, nullable=False)
    handle = Column(String, nullable=False)
    synced_utc = Column(String, nullable=False)

    __table_args__ = (
        UniqueConstraint("processed_data_id", "target", name="_processed_sync_uc"),
    )

    @classmethod
    def upsert(
        cls,
        session: Session,
        processed_data_id: int,
        target: str,
        handle: str,
        synced_utc: str | None = None,
    ) -> "SQAProcessedDataSync":
        ts = synced_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = (
            session.query(cls)
            .filter_by(processed_data_id=processed_data_id, target=target)
            .one_or_none()
        )
        if found is None:
            found = cls(
                processed_data_id=processed_data_id,
                target=target,
                handle=handle,
                synced_utc=ts,
            )
            session.add(found)
        else:
            found.synced_utc = ts
            found.handle = handle
        return found

    @classmethod
    def get_handle(
        cls, session: Session, processed_data_id: int, target: str
    ) -> str | None:
        row = (
            session.query(cls)
            .filter_by(processed_data_id=processed_data_id, target=target)
            .one_or_none()
        )
        return row.handle if row else None

    @classmethod
    def delete(cls, session: Session, processed_data_id: int, target: str) -> int:
        return (
            session.query(cls)
            .filter_by(processed_data_id=processed_data_id, target=target)
            .delete(synchronize_session=False)
        )
