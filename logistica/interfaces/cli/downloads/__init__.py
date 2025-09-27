from __future__ import annotations

from pathlib import Path
import typing as t

import typer

from logistica.core.types import Entity, EntityRegistry
from logistica.infrastructure.downloads.client import DownloadClient, DownloadError
from logistica.infrastructure.db.sql.database import get_session
from logistica.infrastructure.db.sql.entity_sync import upsert_entity

from .curl_wrapper import create_curl_app


def _normalize_datapath(datapath: str) -> str:
    return datapath.rstrip("/")


def _parse_attrs(pairs: t.Sequence[str]) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for item in pairs:
        if "=" not in item:
            raise typer.BadParameter("Attributes must be in key=value form")
        key, value = item.split("=", 1)
        if not key:
            raise typer.BadParameter("Attribute key cannot be empty")
        attrs[key] = value
    return attrs


def _ensure_entity(entity: Entity, ensure: bool) -> int | None:
    if not ensure:
        return None
    with get_session() as session:
        row = upsert_entity(session, entity)
        session.flush()
        session.commit()
        return row.entity_id


def _prepare_entity_dirs(entity_path: Path, create_dirs: bool) -> tuple[Path, Path]:
    raw_dir = entity_path / "raw"
    processed_dir = entity_path / "processed"
    logs_dir = entity_path / "logs"
    if create_dirs:
        raw_dir.mkdir(parents=True, exist_ok=True)
        processed_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)
    return raw_dir, processed_dir


def create_app(registry: EntityRegistry) -> typer.Typer:
    """Create the downloads Typer application."""

    app = typer.Typer(help="Download helpers that write RawData metadata for entities.")
    app.add_typer(create_curl_app(), name="curl")

    @app.command("http")
    def download_http(
        entity_datapath: str = typer.Argument(
            ..., help="Entity datapath (e.g. data/<domain>/.../<entity_name>)"
        ),
        url: str = typer.Argument(..., help="HTTP URL to download"),
        filename: str | None = typer.Option(
            None, "--filename", "-f", help="Override filename inside the entity raw directory"
        ),
        source_url: str | None = typer.Option(
            None, "--source-url", help="Referring page, if known"
        ),
        user_agent: str | None = typer.Option(
            None, "--user-agent", help="Override the HTTP User-Agent"
        ),
        module: str = typer.Option(
            "cli.http", "--module", help="Module/client identifier stored in metadata"
        ),
        timeout: int = typer.Option(60, "--timeout", help="HTTP timeout in seconds"),
        force_ext: str | None = typer.Option(
            None,
            "--force-ext",
            help="Append this extension when the filename has no extension.",
        ),
        ensure_entity: bool = typer.Option(
            True,
            "--ensure-entity/--no-ensure-entity",
            help="Upsert the entity into the database before downloading",
        ),
        create_dirs: bool = typer.Option(
            True,
            "--create-dirs/--no-create-dirs",
            help="Ensure raw/processed/logs directories exist before download",
        ),
        attr: list[str] = typer.Option(
            [],
            "--attr",
            help="Additional metric attributes in key=value form (repeatable)",
        ),
    ) -> None:
        """Download a file via HTTP into the entity's raw directory."""

        registry.ensure_domains_loaded()
        normalized = _normalize_datapath(entity_datapath)
        entity = Entity.from_datapath(normalized, registry)
        entity_path = Path(normalized)
        raw_dir, _ = _prepare_entity_dirs(entity_path, create_dirs=create_dirs)

        attrs = {"domain": entity.domain, "entity_type": entity.entity_type}
        attrs.update(_parse_attrs(attr))
        _ensure_entity(entity, ensure_entity)

        client = DownloadClient(
            user_agent=user_agent,
            timeout=timeout,
            attrs=attrs,
            module=module,
        )

        try:
            path = client.http(
                url=url,
                save_dir=str(raw_dir),
                filename=filename,
                source_page=source_url,
                force_ext=force_ext,
            )
        except DownloadError as exc:
            typer.echo(f"Download failed: {exc}", err=True)
            raise typer.Exit(code=1)

        client.publish_filecount()
        typer.echo(path)

    @app.command("yt-audio")
    def download_yt_audio(
        entity_datapath: str = typer.Argument(
            ..., help="Entity datapath (e.g. data/<domain>/.../<entity_name>)"
        ),
        url: str = typer.Argument(..., help="YouTube URL to download"),
        filename: str | None = typer.Option(
            None,
            "--filename",
            help="Optional filename stem (extension decided by yt-dlp)",
        ),
        source_url: str | None = typer.Option(
            None, "--source-url", help="Reference page for metadata"
        ),
        module: str = typer.Option(
            "cli.yt_dlp", "--module", help="Module/client identifier stored in metadata"
        ),
        attrs: list[str] = typer.Option(
            [],
            "--attr",
            help="Additional metric attributes in key=value form (repeatable)",
        ),
        ensure_entity: bool = typer.Option(
            True,
            "--ensure-entity/--no-ensure-entity",
            help="Upsert the entity before downloading",
        ),
        create_dirs: bool = typer.Option(
            True,
            "--create-dirs/--no-create-dirs",
            help="Ensure raw/processed/logs directories exist",
        ),
    ) -> None:
        """Download audio via yt-dlp into the entity raw directory."""

        registry.ensure_domains_loaded()
        normalized = _normalize_datapath(entity_datapath)
        entity = Entity.from_datapath(normalized, registry)
        entity_path = Path(normalized)
        raw_dir, _ = _prepare_entity_dirs(entity_path, create_dirs=create_dirs)

        attr_dict = {"domain": entity.domain, "entity_type": entity.entity_type}
        attr_dict.update(_parse_attrs(attrs))
        _ensure_entity(entity, ensure_entity)

        client = DownloadClient(attrs=attr_dict, module=module)
        try:
            path = client.yt_dlp_audio(
                yt_url=url,
                save_dir=str(raw_dir),
                filename=filename,
                source_page=source_url,
            )
        except DownloadError as exc:
            typer.echo(f"yt-dlp failed: {exc}", err=True)
            raise typer.Exit(code=1)

        client.publish_filecount()
        typer.echo(path)

    return app
