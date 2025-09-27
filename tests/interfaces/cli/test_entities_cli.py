import os
import shutil
import unittest
from pathlib import Path

from typer.testing import CliRunner

from logistica.core.types import Entity, EntityRegistry
from logistica.domains.us_county.entity_type import USCountyLocation
import logistica.infrastructure.db.sql.database as db
from logistica.infrastructure.db.sql import configure_engine
from logistica.infrastructure.db.sql.entity_sync import upsert_entity
from logistica.infrastructure.db.sql.models import Base, SQAEntity
from logistica.interfaces.cli.entities import create_app


class TestEntitiesCLI(unittest.TestCase):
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

    def _create_entity(self, name: str, url: str | None = None) -> tuple[str, int]:
        location = USCountyLocation(state="WA", county="King")
        entity = Entity(
            domain="us_county",
            entity_type="school_boards",
            name=name,
            location=location,
        )
        datapath = entity.datapath(self.registry)
        base_path = Path(datapath)
        self._cleanup_paths.append(base_path)

        entity_payload = entity if url is None else entity.model_copy(update={"url": url})
        with db.get_session() as session:
            row = upsert_entity(session, entity_payload)
            session.flush()
            entity_id = row.entity_id
            session.commit()

        return datapath, entity_id

    def test_set_url_updates_existing_entity(self) -> None:
        datapath, entity_id = self._create_entity("set_url_updates")

        new_url = "https://example.com/entities/set_url_updates"
        result = self.runner.invoke(self.app, ["set-url", datapath, "--url", new_url])

        self.assertEqual(result.exit_code, 0, msg=result.output)
        self.assertEqual(result.stdout.strip(), new_url)

        with db.get_session() as session:
            row = session.query(SQAEntity).filter_by(entity_id=entity_id).one()
            self.assertEqual(row.url, new_url)

    def test_set_url_can_clear_value(self) -> None:
        datapath, entity_id = self._create_entity(
            "set_url_clears", url="https://initial.example.com"
        )

        result = self.runner.invoke(self.app, ["set-url", datapath, "--clear"])

        self.assertEqual(result.exit_code, 0, msg=result.output)
        self.assertEqual(result.stdout.strip(), "")

        with db.get_session() as session:
            row = session.query(SQAEntity).filter_by(entity_id=entity_id).one()
            self.assertIsNone(row.url)


if __name__ == "__main__":
    unittest.main()
