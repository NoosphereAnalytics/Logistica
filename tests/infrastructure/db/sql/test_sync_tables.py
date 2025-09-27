import os
import unittest
from pathlib import Path

import logistica.infrastructure.db.sql.database as db
from logistica.infrastructure.db.sql import configure_engine
from logistica.infrastructure.db.sql.models import (
    Base,
    SQARawData,
    SQAProcessedData,
    SQAEntity,
    SQARawDataSync,
    SQAProcessedDataSync,
)


class TestSyncTables(unittest.TestCase):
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

    def setUp(self) -> None:
        # Clean tables between tests
        with db.get_session() as s:
            s.query(SQAProcessedDataSync).delete()
            s.query(SQARawDataSync).delete()
            s.query(SQAProcessedData).delete()
            s.query(SQARawData).delete()
            s.query(SQAEntity).delete()
            s.commit()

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

    def test_raw_data_sync_upsert(self):
        with db.get_session() as s:
            raw = SQARawData(
                md5="xyz789",
                download_url="http://example.com/fileC.pdf",
                source_url=None,
                downloaded_utc="2024-01-01T00:00:00Z",
                original_filename="fileC.pdf",
                filename="fileC.pdf",
                datapath="data/test/entity/raw/fileC.pdf",
                client_id=None,
            )
            s.add(raw)
            s.commit()

            # Insert sync record (target-scoped)
            row = SQARawDataSync.upsert(
                s, raw.raw_data_id, "chromadb", "1111", "2024-02-01T00:00:00Z"
            )
            s.commit()

            fetched = (
                s.query(SQARawDataSync)
                .filter_by(raw_data_id=raw.raw_data_id, target="chromadb")
                .one()
            )
            self.assertEqual(fetched.synced_utc, "2024-02-01T00:00:00Z")
            self.assertEqual(fetched.handle, "1111")
            self.assertEqual(s.query(SQARawDataSync).count(), 1)

            # Upsert same target updates handle and timestamp
            row2 = SQARawDataSync.upsert(
                s, raw.raw_data_id, "chromadb", "9999", "2024-03-01T00:00:00Z"
            )
            s.commit()

            fetched2 = (
                s.query(SQARawDataSync)
                .filter_by(raw_data_id=raw.raw_data_id, target="chromadb")
                .one()
            )
            self.assertEqual(fetched2.synced_utc, "2024-03-01T00:00:00Z")
            self.assertEqual(fetched2.handle, "9999")
            self.assertEqual(s.query(SQARawDataSync).count(), 1)

    def test_processed_data_sync_upsert(self):
        with db.get_session() as s:
            entity = SQAEntity(
                domain="test",
                entity_type="thing",
                name="example",
                location_json="[]",
                url=None,
            )
            s.add(entity)
            s.commit()

            raw = SQARawData(
                md5="pqr999",
                download_url="http://example.com/fileD.pdf",
                source_url=None,
                downloaded_utc="2024-01-01T00:00:00Z",
                original_filename="fileD.pdf",
                filename="fileD.pdf",
                datapath="data/test/entity/raw/fileD.pdf",
                client_id=None,
            )
            s.add(raw)
            s.commit()

            processed = SQAProcessedData(
                entity_id=entity.entity_id,
                md5="pqr999",
                filename="fileD.txt",
                datapath="data/test/.../processed/fileD.txt",
                labels_json=None,
                processed_utc="2024-01-05T00:00:00Z",
            )
            s.add(processed)
            s.commit()

            # Insert sync record
            row = SQAProcessedDataSync.upsert(
                s, processed.processed_data_id, "chromadb", "2222", "2024-02-02T00:00:00Z"
            )
            s.commit()

            fetched = (
                s.query(SQAProcessedDataSync)
                .filter_by(
                    processed_data_id=processed.processed_data_id,
                    target="chromadb",
                )
                .one()
            )
            self.assertEqual(fetched.synced_utc, "2024-02-02T00:00:00Z")
            self.assertEqual(fetched.handle, "2222")
            self.assertEqual(s.query(SQAProcessedDataSync).count(), 1)

            # Upsert same target updates handle and timestamp
            row2 = SQAProcessedDataSync.upsert(
                s, processed.processed_data_id, "chromadb", "3333", "2024-03-02T00:00:00Z"
            )
            s.commit()

            fetched2 = (
                s.query(SQAProcessedDataSync)
                .filter_by(
                    processed_data_id=processed.processed_data_id,
                    target="chromadb",
                )
                .one()
            )
            self.assertEqual(fetched2.synced_utc, "2024-03-02T00:00:00Z")
            self.assertEqual(fetched2.handle, "3333")
            self.assertEqual(s.query(SQAProcessedDataSync).count(), 1)


if __name__ == "__main__":
    unittest.main()
