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
)
from logistica.core.types.raw_data import RawData
from logistica.core.types.processed_data import ProcessedData


class TestRawProcessedUpsert(unittest.TestCase):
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
        # Fresh DB schema for tests
        Base.metadata.drop_all(bind=db.engine)
        Base.metadata.create_all(bind=db.engine)

    def setUp(self) -> None:
        # Clean tables between tests
        with db.get_session() as s:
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

    def test_rawdata_upsert_inserts_and_updates(self):
        raw1 = RawData(
            filename="fileA.pdf",
            original_filename="fileA.pdf",
            datapath="data/test/entity/raw/fileA.pdf",
            download_url="http://example.com/fileA.pdf",
            source_url="http://example.com/page",
            md5="abc123",
            client_id="test_client",
        )
        with db.get_session() as s:
            row = SQARawData.from_pydantic(s, raw1)
            s.commit()

            fetched = s.query(SQARawData).filter_by(md5="abc123").one()
            self.assertEqual(fetched.filename, "fileA.pdf")
            self.assertEqual(s.query(SQARawData).count(), 1)

            # Update some fields and upsert again
            raw2 = raw1.model_copy(
                update={"filename": "fileA_renamed.pdf", "client_id": "test_client_v2"}
            )
            row2 = SQARawData.from_pydantic(s, raw2)
            s.commit()

            fetched2 = s.query(SQARawData).filter_by(md5="abc123").one()
            self.assertEqual(fetched2.filename, "fileA_renamed.pdf")
            self.assertEqual(fetched2.client_id, "test_client_v2")
            self.assertEqual(s.query(SQARawData).count(), 1)

    def test_processeddata_upsert_inserts_and_updates(self):
        # Seed an entity and a raw item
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
                md5="def456",
                download_url="http://example.com/fileB.pdf",
                source_url=None,
                downloaded_utc="2024-01-01T00:00:00Z",
                original_filename="fileB.pdf",
                filename="fileB.pdf",
                datapath="data/test/entity/raw/fileB.pdf",
                client_id=None,
            )
            s.add(raw)
            s.commit()

            pd1 = ProcessedData(
                entity_id=entity.entity_id,
                md5="def456",
                filename="fileB.txt",
                datapath="data/test/.../processed/fileB.txt",
                labels_json=None,
            )
            row = SQAProcessedData.from_pydantic(s, pd1)
            s.commit()

            fetched = (
                s.query(SQAProcessedData)
                .filter_by(entity_id=entity.entity_id, md5="def456", datapath=pd1.datapath)
                .one()
            )
            self.assertIsNone(fetched.labels_json)
            self.assertEqual(s.query(SQAProcessedData).count(), 1)

            # Update labels and upsert again
            pd2 = pd1.model_copy(update={"labels_json": '{"doctype": "minutes"}'})
            row2 = SQAProcessedData.from_pydantic(s, pd2)
            s.commit()

            fetched2 = (
                s.query(SQAProcessedData)
                .filter_by(entity_id=entity.entity_id, md5="def456", datapath=pd1.datapath)
                .one()
            )
            self.assertEqual(fetched2.labels_json, '{"doctype": "minutes"}')
            self.assertEqual(s.query(SQAProcessedData).count(), 1)


if __name__ == "__main__":
    unittest.main()
