from __future__ import annotations

import json
from pathlib import Path
import typing as t

import typer
from pydantic import ValidationError

from logistica.core.types import Entity, EntityRegistry
from logistica.core.types.processed_data import ProcessedData
from logistica.core.types.raw_data import RawData
from logistica.infrastructure.db.sql.database import get_session
from logistica.infrastructure.db.sql.entity_sync import upsert_entity
from logistica.infrastructure.db.sql.models import SQAEntity, SQARawData, SQAProcessedData


def _discover(paths: t.Sequence[Path], pattern: str) -> list[Path]:
    matches: list[Path] = []
    for original in paths:
        path = original.expanduser()
        if not path.exists():
            raise typer.BadParameter(f"Path not found: {path}")
        if path.is_dir():
            matches.extend(sorted(path.rglob(pattern)))
        elif path.is_file():
            matches.append(path)
    return matches


def _entity_root_from_datapath(datapath: str) -> str:
    path = Path(datapath)
    parts = path.parts
    if "processed" in parts:
        idx = parts.index("processed")
    elif "raw" in parts:
        idx = parts.index("raw")
    else:
        return str(path.parent)
    return str(Path(*parts[:idx]))


def ingest_raw_files(session, files: t.Iterable[Path]) -> int:
    count = 0
    for file_path in files:
        data = file_path.read_text(encoding="utf-8")
        raw = RawData.model_validate_json(data)
        SQARawData.from_pydantic(session, raw)
        count += 1
    return count


def ingest_processed_files(
    session,
    files: t.Iterable[Path],
    registry: EntityRegistry,
    ensure_entity: bool = True,
) -> int:
    registry.ensure_domains_loaded()
    count = 0
    for file_path in files:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
        datapath = payload.get("datapath")
        if not datapath:
            raise typer.BadParameter(
                f"Processed metadata missing 'datapath': {file_path}"
            )

        entity_path = _entity_root_from_datapath(datapath)
        entity = Entity.from_datapath(entity_path, registry)

        if ensure_entity:
            row = upsert_entity(session, entity)
            session.flush()
        else:
            loc_json = entity.to_location_json()
            row = (
                session.query(SQAEntity)
                .filter(
                    SQAEntity.domain == entity.domain,
                    SQAEntity.entity_type == entity.entity_type,
                    SQAEntity.name == entity.name,
                    SQAEntity.location_json == loc_json,
                )
                .one_or_none()
            )
            if row is None:
                raise typer.BadParameter(
                    f"Entity not found for datapath {entity_path}; rerun with --ensure-entity"
                )

        if payload.get("entity_id") in (None, ""):
            payload["entity_id"] = row.entity_id

        processed = ProcessedData(**payload)
        SQAProcessedData.from_pydantic(session, processed)
        count += 1
    return count


def create_app(registry: EntityRegistry) -> typer.Typer:
    """Create the ingestion CLI."""

    app = typer.Typer(help="Ingest RawData/ProcessedData JSON metadata into the DB")

    @app.command("raw")
    def ingest_raw(
        paths: list[Path] = typer.Argument(
            ..., help="Files or directories containing *.download metadata"
        ),
        pattern: str = typer.Option(
            "*.download",
            "--pattern",
            help="Glob used when searching directories",
        ),
    ) -> None:
        files = _discover(paths, pattern)
        if not files:
            typer.echo("No metadata files found", err=True)
            raise typer.Exit(code=1)

        with get_session() as session:
            try:
                count = ingest_raw_files(session, files)
            except (ValidationError, json.JSONDecodeError) as exc:
                typer.echo(f"Validation error: {exc}", err=True)
                raise typer.Exit(code=1)
            session.commit()
        typer.echo(f"raw_ingested={count}")

    @app.command("processed")
    def ingest_processed(
        paths: list[Path] = typer.Argument(
            ..., help="Files or directories containing ProcessedData JSON"
        ),
        pattern: str = typer.Option(
            "*.processed.json",
            "--pattern",
            help="Glob used when searching directories",
        ),
        ensure_entity: bool = typer.Option(
            True,
            "--ensure-entity/--no-ensure-entity",
            help="Upsert entities found in metadata before ingesting",
        ),
    ) -> None:
        files = _discover(paths, pattern)
        if not files:
            typer.echo("No metadata files found", err=True)
            raise typer.Exit(code=1)

        with get_session() as session:
            try:
                count = ingest_processed_files(
                    session=session,
                    files=files,
                    registry=registry,
                    ensure_entity=ensure_entity,
                )
            except (ValidationError, json.JSONDecodeError) as exc:
                typer.echo(f"Validation error: {exc}", err=True)
                raise typer.Exit(code=1)
            session.commit()
        typer.echo(f"processed_ingested={count}")

    return app
