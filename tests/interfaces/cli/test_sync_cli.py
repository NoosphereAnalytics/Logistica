import os
import shutil
import unittest
from pathlib import Path

from typer.testing import CliRunner

from logistica.core.types import Entity, EntityRegistry
from logistica.core.types.raw_data import RawData
from logistica.domains.us_county.entity_type import USCountyLocation
import logistica.infrastructure.db.sql.database as db
from logistica.infrastructure.db.sql import configure_engine
from logistica.infrastructure.db.sql.entity_sync import upsert_entity
from logistica.infrastructure.db.sql.models import (
    Base,
    SQARawData,
    SQARawDataSync,
)
from logistica.cli.app import create_app


class TestSyncCLI(unittest.TestCase):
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
        cls.app = create_app(cls.registry)
        cls.runner = CliRunner()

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

    def setUp(self) -> None:
        with db.get_session() as session:
            session.query(SQARawDataSync).delete()
            session.query(SQARawData).delete()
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

    def _seed_raw_metadata(self, name: str) -> Path:
        location = USCountyLocation(state="WA", county="King")
        entity = Entity(
            domain="us_county",
            entity_type="school_boards",
            name=f"sync_{name}",
            location=location,
        )

        entity_path = Path(entity.datapath(self.registry))
        self._cleanup_paths.append(entity_path)

        raw_dir = entity_path / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{name}.pdf"
        datapath = raw_dir / filename
        datapath.write_bytes(b"data")

        raw_metadata = RawData(
            filename=filename,
            original_filename=filename,
            datapath=str(datapath),
            download_url=f"https://example.com/{name}.pdf",
            source_url=None,
            mime_type="application/pdf",
            md5=f"{name}_md5",
        )

        metadata_path = Path(str(datapath) + ".download")
        metadata_path.write_text(raw_metadata.model_dump_json(indent=2), encoding="utf-8")

        with db.get_session() as session:
            upsert_entity(session, entity)
            session.flush()
            SQARawData.from_pydantic(session, raw_metadata)
            session.commit()

        return metadata_path

    def test_raw_set_accepts_download_metadata_list(self) -> None:
        meta_a = self._seed_raw_metadata("alpha")
        meta_b = self._seed_raw_metadata("beta")

        result = self.runner.invoke(
            self.app,
            [
                "sync",
                "raw",
                "set",
                str(meta_a),
                str(meta_b),
                "--target",
                "warehouse",
                "--handle",
                "uuid-123",
            ],
        )

        self.assertEqual(result.exit_code, 0, msg=result.output)
        self.assertIn("ok", result.stdout)

        with db.get_session() as session:
            rows = (
                session.query(SQARawDataSync)
                .filter_by(target="warehouse")
                .order_by(SQARawDataSync.raw_data_id)
                .all()
            )

        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row.handle, "uuid-123")

    def test_raw_get_returns_handles_for_metadata_list(self) -> None:
        meta_a = self._seed_raw_metadata("gamma")
        meta_b = self._seed_raw_metadata("delta")

        set_result = self.runner.invoke(
            self.app,
            [
                "sync",
                "raw",
                "set",
                str(meta_a),
                str(meta_b),
                "--target",
                "analytics",
                "--handle",
                "h-456",
            ],
        )
        self.assertEqual(set_result.exit_code, 0, msg=set_result.output)

        get_result = self.runner.invoke(
            self.app,
            [
                "sync",
                "raw",
                "get",
                str(meta_a),
                str(meta_b),
                "--target",
                "analytics",
            ],
        )

        self.assertEqual(get_result.exit_code, 0, msg=get_result.output)
        lines = [line for line in get_result.stdout.strip().splitlines() if line]
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].endswith("\th-456"))
        self.assertTrue(lines[1].endswith("\th-456"))

    def test_raw_delete_with_metadata_paths_removes_sync_rows(self) -> None:
        meta = self._seed_raw_metadata("epsilon")

        self.runner.invoke(
            self.app,
            [
                "sync",
                "raw",
                "set",
                str(meta),
                "--target",
                "archive",
                "--handle",
                "h-789",
            ],
        )

        delete_result = self.runner.invoke(
            self.app,
            [
                "sync",
                "raw",
                "delete",
                str(meta),
                "--target",
                "archive",
            ],
        )

        self.assertEqual(delete_result.exit_code, 0, msg=delete_result.output)
        self.assertEqual(delete_result.stdout.strip(), "1")

        with db.get_session() as session:
            remaining = session.query(SQARawDataSync).all()

        self.assertEqual(len(remaining), 0)


if __name__ == "__main__":
    unittest.main()
