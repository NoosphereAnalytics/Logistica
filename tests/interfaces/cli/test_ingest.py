import json
import os
import shutil
import unittest
from pathlib import Path

from logistica.core.types import Entity, EntityRegistry
from logistica.domains.us_county.entity_type import USCountyLocation
import logistica.infrastructure.db.sql.database as db
from logistica.infrastructure.db.sql import configure_engine
from logistica.infrastructure.db.sql.models import (
    Base,
    SQAEntity,
    SQARawData,
    SQAProcessedData,
)
from logistica.infrastructure.downloads.rawdata import RawDataWriter
from logistica.interfaces.cli.ingest import ingest_processed_files, ingest_raw_files


class TestIngestHelpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_url = db.URL
        cls._orig_db_path: Path | None = None
        cls._orig_db_existed = False

        if cls._orig_url.startswith("sqlite:///"):
            relative = cls._orig_url.replace("sqlite:///", "", 1)
            cls._orig_db_path = Path(relative)
            cls._orig_db_existed = cls._orig_db_path.exists()
            if not cls._orig_db_existed and cls._orig_db_path.exists():
                try:
                    cls._orig_db_path.unlink()
                except OSError:
                    pass

        configure_engine("sqlite://")
        os.makedirs("data", exist_ok=True)
        Base.metadata.drop_all(bind=db.engine)
        Base.metadata.create_all(bind=db.engine)
        cls.registry = EntityRegistry()
        cls.registry.ensure_domains_loaded()

    def setUp(self) -> None:
        with db.get_session() as session:
            session.query(SQAProcessedData).delete()
            session.query(SQARawData).delete()
            session.query(SQAEntity).delete()
            session.commit()
        self._cleanup_paths: list[Path] = []

    def tearDown(self) -> None:
        for path in self._cleanup_paths:
            shutil.rmtree(path, ignore_errors=True)
            parent = Path(path).parent
            while parent != Path("data") and parent.exists():
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent

    @classmethod
    def tearDownClass(cls) -> None:
        configure_engine(cls._orig_url)
        if (
            cls._orig_db_path is not None
            and not cls._orig_db_existed
            and cls._orig_db_path.exists()
        ):
            try:
                cls._orig_db_path.unlink()
            except OSError:
                pass

    def test_ingest_raw_then_processed(self) -> None:
        location = USCountyLocation(state="WA", county="King")
        entity = Entity(
            domain="us_county",
            entity_type="school_boards",
            name="test_ingest_board",
            location=location,
        )
        entity_path = Path(entity.datapath(self.registry))
        self._cleanup_paths.append(entity_path)

        raw_dir = entity_path / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        raw_file = raw_dir / "meeting.pdf"
        raw_file.write_bytes(b"agenda")

        writer = RawDataWriter(client_id="cli-test")
        raw_meta = writer.write_metadata(
            str(raw_file),
            download_url="https://example.com/meeting.pdf",
            source_url="https://example.com",
            mime_type="application/pdf",
        )

        raw_sidecar = Path(str(raw_file) + ".download")
        self.assertTrue(raw_sidecar.exists())

        with db.get_session() as session:
            count = ingest_raw_files(session, [raw_sidecar])
            session.commit()
        self.assertEqual(count, 1)

        processed_dir = entity_path / "processed"
        processed_dir.mkdir(exist_ok=True)
        processed_file = processed_dir / "meeting.txt"
        processed_file.write_text("processed", encoding="utf-8")

        processed_payload = {
            "entity_id": None,
            "md5": raw_meta.md5,
            "filename": processed_file.name,
            "datapath": str(processed_file),
            "labels_json": json.dumps({"doctype": "minutes"}),
            "processed_utc": "2024-01-01T00:00:00Z",
        }
        processed_meta = processed_dir / (processed_file.name + ".processed.json")
        processed_meta.write_text(json.dumps(processed_payload), encoding="utf-8")

        with db.get_session() as session:
            count_proc = ingest_processed_files(
                session=session,
                files=[processed_meta],
                registry=self.registry,
                ensure_entity=True,
            )
            session.commit()
        self.assertEqual(count_proc, 1)

        with db.get_session() as session:
            raw_rows = session.query(SQARawData).all()
            processed_rows = session.query(SQAProcessedData).all()
            entity_rows = session.query(SQAEntity).all()

        self.assertEqual(len(raw_rows), 1)
        self.assertEqual(len(processed_rows), 1)
        self.assertEqual(len(entity_rows), 1)
        self.assertEqual(processed_rows[0].entity_id, entity_rows[0].entity_id)
        self.assertEqual(processed_rows[0].md5, raw_meta.md5)


if __name__ == "__main__":
    unittest.main()
