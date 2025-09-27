from __future__ import annotations

import json
from pathlib import Path
import typing as t

import typer

from importlib import metadata as importlib_metadata

from logistica.infrastructure.db.sql.base import Base
from logistica.infrastructure.db.sql.database import engine, URL
from logistica.infrastructure.db.sql import (
    SQARawData,
    SQAProcessedData,
    SQARawDataSync,
    SQAProcessedDataSync,
)
from logistica.infrastructure.db.sql.database import get_session
from logistica.core.types import EntityRegistry
from logistica.interfaces.cli import (
    create_downloads_app,
    create_entities_app,
    create_ingest_app,
)


def _list_entry_points() -> list[str]:
    try:
        eps = importlib_metadata.entry_points()
        return [f"{ep.name} -> {ep.value}" for ep in eps.select(group="logistica.plugins")]
    except Exception:
        return []


def _coerce_datapath_inputs(
    inputs: t.Iterable[str],
    metadata_description: str,
) -> list[tuple[str, str]]:
    """Resolve user-supplied datapaths or metadata files to datastore datapaths.

    Returns a list of (source_label, datapath) tuples so we can report errors
    referencing whichever form the caller provided.
    """

    resolved: list[tuple[str, str]] = []
    for value in inputs:
        path = Path(value)
        if path.is_file():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                raise ValueError(f"Metadata file not found: {path}")
            except json.JSONDecodeError as exc:
                raise ValueError(f"Failed to parse JSON from {path}: {exc}")

            datapath = payload.get("datapath")
            if not isinstance(datapath, str) or not datapath:
                raise ValueError(
                    f"{metadata_description} missing 'datapath': {path}"
                )
            resolved.append((str(path), datapath))
        else:
            resolved.append((value, value))
    return resolved


def create_app(registry: EntityRegistry) -> typer.Typer:
    app = typer.Typer(help="Logistica CLI")

    db_app = typer.Typer(help="Database management commands")
    plugins_app = typer.Typer(help="Plugin and registry commands")
    sync_app = typer.Typer(help="Manage external sync handles for data artifacts")
    raw_sync_app = typer.Typer(help="Sync handles for RawData by datapath")
    processed_sync_app = typer.Typer(help="Sync handles for ProcessedData by datapath")

    @db_app.command("init")
    def db_init() -> None:
        """Create tables if they do not exist."""
        Base.metadata.create_all(bind=engine)
        typer.echo(f"Initialized database at: {URL}")

    @db_app.command("drop")
    def db_drop(confirm: bool = typer.Option(False, "--yes", help="Confirm destructive drop")) -> None:
        """Drop all tables (destructive)."""
        if not confirm:
            typer.echo("Refusing to drop without --yes")
            raise typer.Abort()
        Base.metadata.drop_all(bind=engine)
        typer.echo(f"Dropped all tables for: {URL}")

    @db_app.command("reset")
    def db_reset() -> None:
        """Drop and recreate all tables."""
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        typer.echo(f"Reset database at: {URL}")

    @db_app.command("info")
    def db_info() -> None:
        """Show database connection info."""
        typer.echo(f"DB URL: {URL}")

    @plugins_app.command("list-entrypoints")
    def list_entrypoints() -> None:
        """List installed plugin entry points without loading them."""
        for line in _list_entry_points():
            typer.echo(line)
        if not _list_entry_points():
            typer.echo("No plugin entry points found under 'logistica.plugins'.")

    @plugins_app.command("list-types")
    def list_types(domain: t.Optional[str] = typer.Option(None, "--domain", help="Filter by domain")) -> None:
        """List registered entity types (after loading)."""
        if domain:
            types = sorted(registry.list_types(domain))
            for t in types:
                typer.echo(f"{domain}:{t}")
            if not types:
                typer.echo(f"No types registered for domain '{domain}'.")
            return
        all_ = registry.list_all()
        if not all_:
            typer.echo("No domains/types registered.")
            return
        for d in sorted(all_.keys()):
            for t in sorted(all_[d]):
                typer.echo(f"{d}:{t}")

    app.add_typer(db_app, name="db")
    app.add_typer(plugins_app, name="plugins")
    # ---- sync subcommands --------------------------------------------------
    @raw_sync_app.command("get")
    def raw_get(
        sources: t.Annotated[
            list[str],
            typer.Argument(
                ...,
                metavar="PATH_OR_DATAPATH...",
                help="Raw datapaths or .download metadata files (supports shell globs)",
            ),
        ],
        target: t.Optional[str] = typer.Option(
            None,
            "--target",
            "-t",
            help="Sync target identifier (required when passing multiple inputs)",
        ),
    ) -> None:
        """Get the handle for raw files by datapath or .download metadata."""

        # Legacy positional usage: `raw get DATAPATH TARGET`
        legacy_mode = target is None and len(sources) == 2
        if legacy_mode:
            target = sources[1]
            candidate_inputs = [sources[0]]
        else:
            if target is None:
                typer.echo(
                    "Provide TARGET either positionally (raw get DATAPATH TARGET) or via --target.",
                    err=True,
                )
                raise typer.Exit(code=2)
            candidate_inputs = sources

        try:
            resolved = _coerce_datapath_inputs(
                candidate_inputs, "RawData metadata (.download)"
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2)

        multi = len(resolved) > 1
        missing_handle = False
        with get_session() as s:
            for source_label, datapath in resolved:
                row = s.query(SQARawData).filter_by(datapath=datapath).one_or_none()
                if not row:
                    typer.echo(
                        f"RawData not found for datapath: {datapath} (from {source_label})",
                        err=True,
                    )
                    raise typer.Exit(code=1)
                handle_value = SQARawDataSync.get_handle(s, row.raw_data_id, target)
                output_label = source_label if multi else None
                if output_label:
                    typer.echo(f"{output_label}\t{handle_value or ''}")
                else:
                    typer.echo(handle_value or "")
                if handle_value is None:
                    missing_handle = True

        if missing_handle:
            raise typer.Exit(code=2)

    @raw_sync_app.command("set")
    def raw_set(
        sources: t.Annotated[
            list[str],
            typer.Argument(
                ...,
                metavar="PATH_OR_DATAPATH...",
                help="Raw datapaths or .download metadata files (supports shell globs)",
            ),
        ],
        target: t.Optional[str] = typer.Option(
            None,
            "--target",
            "-t",
            help="Sync target identifier (required when passing multiple inputs)",
        ),
        handle: t.Optional[str] = typer.Option(
            None,
            "--handle",
            "-h",
            help="Handle/address to store for the sync target",
        ),
    ) -> None:
        """Set or update handles for raw files via datapaths or metadata."""

        legacy_mode = target is None and handle is None and len(sources) == 3
        if legacy_mode:
            target = sources[1]
            handle = sources[2]
            candidate_inputs = [sources[0]]
        else:
            if target is None or handle is None:
                typer.echo(
                    "Provide TARGET and HANDLE either positionally (raw set DATAPATH TARGET HANDLE)"
                    " or via --target/--handle.",
                    err=True,
                )
                raise typer.Exit(code=2)
            candidate_inputs = sources

        try:
            resolved = _coerce_datapath_inputs(
                candidate_inputs, "RawData metadata (.download)"
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2)

        with get_session() as s:
            for source_label, datapath in resolved:
                row = s.query(SQARawData).filter_by(datapath=datapath).one_or_none()
                if not row:
                    typer.echo(
                        f"RawData not found for datapath: {datapath} (from {source_label})",
                        err=True,
                    )
                    raise typer.Exit(code=1)
                SQARawDataSync.upsert(s, row.raw_data_id, target, handle)
            s.commit()

        typer.echo("ok" if len(resolved) == 1 else f"ok ({len(resolved)})")

    @raw_sync_app.command("delete")
    def raw_delete(
        sources: t.Annotated[
            list[str],
            typer.Argument(
                ...,
                metavar="PATH_OR_DATAPATH...",
                help="Raw datapaths or .download metadata files (supports shell globs)",
            ),
        ],
        target: t.Optional[str] = typer.Option(
            None,
            "--target",
            "-t",
            help="Sync target identifier (required when passing multiple inputs)",
        ),
    ) -> None:
        """Delete handles for raw files via datapaths or metadata."""

        legacy_mode = target is None and len(sources) == 2
        if legacy_mode:
            target = sources[1]
            candidate_inputs = [sources[0]]
        else:
            if target is None:
                typer.echo(
                    "Provide TARGET either positionally (raw delete DATAPATH TARGET) or via --target.",
                    err=True,
                )
                raise typer.Exit(code=2)
            candidate_inputs = sources

        try:
            resolved = _coerce_datapath_inputs(
                candidate_inputs, "RawData metadata (.download)"
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2)

        total_deleted = 0
        with get_session() as s:
            for source_label, datapath in resolved:
                row = s.query(SQARawData).filter_by(datapath=datapath).one_or_none()
                if not row:
                    typer.echo(
                        f"RawData not found for datapath: {datapath} (from {source_label})",
                        err=True,
                    )
                    raise typer.Exit(code=1)
                total_deleted += SQARawDataSync.delete(s, row.raw_data_id, target)
            s.commit()

        typer.echo(str(total_deleted))

    @processed_sync_app.command("get")
    def processed_get(
        sources: t.Annotated[
            list[str],
            typer.Argument(
                ...,
                metavar="PATH_OR_DATAPATH...",
                help="Processed datapaths or metadata files (*.processed.json)",
            ),
        ],
        target: t.Optional[str] = typer.Option(
            None,
            "--target",
            "-t",
            help="Sync target identifier (required when passing multiple inputs)",
        ),
    ) -> None:
        """Get handles for processed files via datapaths or metadata."""

        legacy_mode = target is None and len(sources) == 2
        if legacy_mode:
            target = sources[1]
            candidate_inputs = [sources[0]]
        else:
            if target is None:
                typer.echo(
                    "Provide TARGET either positionally (processed get DATAPATH TARGET) or via --target.",
                    err=True,
                )
                raise typer.Exit(code=2)
            candidate_inputs = sources

        try:
            resolved = _coerce_datapath_inputs(
                candidate_inputs, "ProcessedData metadata (*.processed.json)"
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2)

        multi = len(resolved) > 1
        missing_handle = False
        with get_session() as s:
            for source_label, datapath in resolved:
                row = (
                    s.query(SQAProcessedData)
                    .filter_by(datapath=datapath)
                    .one_or_none()
                )
                if not row:
                    typer.echo(
                        f"ProcessedData not found for datapath: {datapath} (from {source_label})",
                        err=True,
                    )
                    raise typer.Exit(code=1)
                handle_value = SQAProcessedDataSync.get_handle(
                    s, row.processed_data_id, target
                )
                output_label = source_label if multi else None
                if output_label:
                    typer.echo(f"{output_label}\t{handle_value or ''}")
                else:
                    typer.echo(handle_value or "")
                if handle_value is None:
                    missing_handle = True

        if missing_handle:
            raise typer.Exit(code=2)

    @processed_sync_app.command("set")
    def processed_set(
        sources: t.Annotated[
            list[str],
            typer.Argument(
                ...,
                metavar="PATH_OR_DATAPATH...",
                help="Processed datapaths or metadata files (*.processed.json)",
            ),
        ],
        target: t.Optional[str] = typer.Option(
            None,
            "--target",
            "-t",
            help="Sync target identifier (required when passing multiple inputs)",
        ),
        handle: t.Optional[str] = typer.Option(
            None,
            "--handle",
            "-h",
            help="Handle/address to store for the sync target",
        ),
    ) -> None:
        """Set handles for processed files via datapaths or metadata."""

        legacy_mode = target is None and handle is None and len(sources) == 3
        if legacy_mode:
            target = sources[1]
            handle = sources[2]
            candidate_inputs = [sources[0]]
        else:
            if target is None or handle is None:
                typer.echo(
                    "Provide TARGET and HANDLE either positionally (processed set DATAPATH TARGET HANDLE)"
                    " or via --target/--handle.",
                    err=True,
                )
                raise typer.Exit(code=2)
            candidate_inputs = sources

        try:
            resolved = _coerce_datapath_inputs(
                candidate_inputs, "ProcessedData metadata (*.processed.json)"
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2)

        with get_session() as s:
            for source_label, datapath in resolved:
                row = (
                    s.query(SQAProcessedData)
                    .filter_by(datapath=datapath)
                    .one_or_none()
                )
                if not row:
                    typer.echo(
                        f"ProcessedData not found for datapath: {datapath} (from {source_label})",
                        err=True,
                    )
                    raise typer.Exit(code=1)
                SQAProcessedDataSync.upsert(s, row.processed_data_id, target, handle)
            s.commit()

        typer.echo("ok" if len(resolved) == 1 else f"ok ({len(resolved)})")

    @processed_sync_app.command("delete")
    def processed_delete(
        sources: t.Annotated[
            list[str],
            typer.Argument(
                ...,
                metavar="PATH_OR_DATAPATH...",
                help="Processed datapaths or metadata files (*.processed.json)",
            ),
        ],
        target: t.Optional[str] = typer.Option(
            None,
            "--target",
            "-t",
            help="Sync target identifier (required when passing multiple inputs)",
        ),
    ) -> None:
        """Delete handles for processed files via datapaths or metadata."""

        legacy_mode = target is None and len(sources) == 2
        if legacy_mode:
            target = sources[1]
            candidate_inputs = [sources[0]]
        else:
            if target is None:
                typer.echo(
                    "Provide TARGET either positionally (processed delete DATAPATH TARGET) or via --target.",
                    err=True,
                )
                raise typer.Exit(code=2)
            candidate_inputs = sources

        try:
            resolved = _coerce_datapath_inputs(
                candidate_inputs, "ProcessedData metadata (*.processed.json)"
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2)

        total_deleted = 0
        with get_session() as s:
            for source_label, datapath in resolved:
                row = (
                    s.query(SQAProcessedData)
                    .filter_by(datapath=datapath)
                    .one_or_none()
                )
                if not row:
                    typer.echo(
                        f"ProcessedData not found for datapath: {datapath} (from {source_label})",
                        err=True,
                    )
                    raise typer.Exit(code=1)
                total_deleted += SQAProcessedDataSync.delete(
                    s, row.processed_data_id, target
                )
            s.commit()

        typer.echo(str(total_deleted))

    sync_app.add_typer(raw_sync_app, name="raw")
    sync_app.add_typer(processed_sync_app, name="processed")
    app.add_typer(sync_app, name="sync")

    app.add_typer(create_entities_app(registry), name="entity")
    app.add_typer(create_downloads_app(registry), name="download")
    app.add_typer(create_ingest_app(registry), name="ingest")
    return app

if __name__ == "__main__":
    er = EntityRegistry()
    er.ensure_domains_loaded()
    app = create_app(er)
    app()
