from __future__ import annotations

import json
from pathlib import Path
import typing as t

import typer

from logistica.core.types import Entity, EntityRegistry
from logistica.infrastructure.db.sql.database import get_session
from logistica.infrastructure.db.sql.entity_sync import upsert_entity
from logistica.infrastructure.db.sql.models import SQAEntity


def _normalize_datapath(datapath: str) -> str:
    return datapath.rstrip("/")


def _ensure_directories(base: Path, create_dirs: bool) -> None:
    if not create_dirs:
        return
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw").mkdir(exist_ok=True)
    (base / "processed").mkdir(exist_ok=True)
    (base / "logs").mkdir(exist_ok=True)


def _lookup_entity_row(
    session, registry: EntityRegistry, datapath: str
) -> tuple[str, Entity, SQAEntity]:
    """Return the normalized datapath, entity model, and persisted row."""

    normalized = _normalize_datapath(datapath)
    entity = Entity.from_datapath(normalized, registry)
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
        raise LookupError(f"Entity not found for datapath: {normalized}")

    return normalized, entity, row


def create_app(registry: EntityRegistry) -> typer.Typer:
    """Create the CLI app for entity management."""

    app = typer.Typer(help="Manage entities and their filesystem layout")

    @app.command("ensure")
    def ensure_entity(
        datapath: str = typer.Argument(
            ..., help="Entity datapath under data/ (e.g. data/foo/.../entity_name)"
        ),
        url: str | None = typer.Option(None, "--url", help="Optional canonical URL"),
        create_dirs: bool = typer.Option(
            True,
            "--create-dirs/--no-create-dirs",
            help="Ensure entity/raw/processed/logs directories exist",
        ),
    ) -> None:
        """Ensure the entity exists in the database (and directories on disk)."""

        registry.ensure_domains_loaded()
        normalized = _normalize_datapath(datapath)
        entity = Entity.from_datapath(normalized, registry)
        if url is not None:
            entity = entity.model_copy(update={"url": url})

        base_path = Path(normalized)
        _ensure_directories(base_path, create_dirs=create_dirs)

        with get_session() as session:
            row = upsert_entity(session, entity)
            session.flush()
            typer.echo(str(row.entity_id))

    @app.command("show")
    def show_entity(
        datapath: str = typer.Argument(
            ..., help="Entity datapath under data/ (e.g. data/foo/.../entity_name)"
        ),
    ) -> None:
        """Show the stored database record for an entity datapath."""

        registry.ensure_domains_loaded()

        with get_session() as session:
            try:
                normalized, entity, row = _lookup_entity_row(
                    session, registry, datapath
                )
            except LookupError as exc:
                typer.echo(str(exc), err=True)
                raise typer.Exit(code=1)

            payload = {
                "entity_id": row.entity_id,
                "domain": row.domain,
                "entity_type": row.entity_type,
                "name": row.name,
                "datapath": normalized,
                "location": json.loads(row.location_json),
                "url": row.url,
            }
            typer.echo(json.dumps(payload, indent=2))

    @app.command("list")
    def list_entities(
        domain: str | None = typer.Option(
            None, "--domain", help="Filter results by domain"
        ),
        entity_type: str | None = typer.Option(
            None, "--type", "-t", help="Filter results by entity type"
        ),
        name: str | None = typer.Option(
            None, "--name", help="Filter by entity name"
        ),
        limit: int = typer.Option(50, "--limit", help="Maximum rows to display"),
    ) -> None:
        """List entities currently stored in the database."""

        registry.ensure_domains_loaded()
        with get_session() as session:
            query = session.query(SQAEntity)
            if domain:
                query = query.filter(SQAEntity.domain == domain)
            if entity_type:
                query = query.filter(SQAEntity.entity_type == entity_type)
            if name:
                query = query.filter(SQAEntity.name == name)

            rows = query.order_by(SQAEntity.domain, SQAEntity.entity_type, SQAEntity.name)
            if limit:
                rows = rows.limit(limit)

            output_count = 0
            for row in rows:
                spec = registry.get(row.domain, row.entity_type)
                location_pairs = json.loads(row.location_json)
                location = spec.location_cls.from_components(location_pairs)
                entity = Entity(
                    domain=row.domain,
                    entity_type=row.entity_type,
                    name=row.name,
                    location=location,
                    url=row.url,
                )
                typer.echo(f"{row.entity_id}\t{entity.datapath(registry)}")
                output_count += 1

            if output_count == 0:
                typer.echo("No entities matched filters", err=True)

    @app.command("set-url")
    def set_url(
        datapath: str = typer.Argument(
            ..., help="Entity datapath under data/ (e.g. data/foo/.../entity_name)"
        ),
        url: str | None = typer.Option(
            None,
            "--url",
            help="New canonical URL for the entity (mutually exclusive with --clear)",
        ),
        clear: bool = typer.Option(
            False,
            "--clear",
            help="Remove the stored canonical URL for this entity",
        ),
    ) -> None:
        """Update or clear the canonical URL for an entity."""

        registry.ensure_domains_loaded()

        if (url is None and not clear) or (url is not None and clear):
            typer.echo(
                "Specify exactly one of --url or --clear to modify the entity URL.",
                err=True,
            )
            raise typer.Exit(code=2)

        with get_session() as session:
            try:
                _, _, row = _lookup_entity_row(session, registry, datapath)
            except LookupError as exc:
                typer.echo(str(exc), err=True)
                raise typer.Exit(code=1)

            row.url = None if clear else url
            session.commit()
            typer.echo(row.url or "")

    return app
