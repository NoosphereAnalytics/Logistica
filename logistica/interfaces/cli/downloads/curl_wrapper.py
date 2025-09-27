from __future__ import annotations

import os
import subprocess
import typing as t

import typer

from logistica.infrastructure.downloads.rawdata import RawDataWriter, metric_error


def create_curl_app() -> typer.Typer:
    app = typer.Typer(
        help="Thin wrapper around curl that emits RawData metadata sidecars."
    )

    @app.command("curl")
    def curl_cmd(
        url: str = typer.Argument(..., help="URL to download"),
        out: str = typer.Option(..., "--out", "-o", help="Output file path"),
        source_url: t.Optional[str] = typer.Option(None, "--source-url", help="Referring page, if known"),
        client_id: t.Optional[str] = typer.Option(None, "--client-id", help="Client identifier stored in metadata"),
        header: t.List[str] = typer.Option([], "--header", "-H", help="Headers for curl (repeatable)"),
        user_agent: t.Optional[str] = typer.Option(None, "--user-agent", "-A", help="User-Agent for curl"),
        timeout: int = typer.Option(60, "--timeout", help="Max time in seconds for curl"),
        silent: bool = typer.Option(False, "--silent", "-s", help="Silence curl output"),
        mime_type: t.Optional[str] = typer.Option(
            None,
            "--mime-type",
            help="Override MIME type to store in metadata (defaults to None)",
        ),
    ) -> None:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

        cmd: list[str] = ["curl", "-L", url, "-o", out]
        if silent:
            cmd.append("-s")
        if user_agent:
            cmd += ["-A", user_agent]
        if timeout:
            cmd += ["--max-time", str(timeout)]
        for h in header:
            cmd += ["-H", h]

        try:
            subprocess.run(cmd, check=True)
        except subprocess.CalledProcessError as e:
            metric_error.add(1, {"kind": "curl"})
            typer.echo(f"curl failed with exit code {e.returncode}")
            raise typer.Exit(code=e.returncode)

        writer = RawDataWriter(client_id=client_id)
        writer.write_metadata(
            out,
            download_url=url,
            source_url=source_url,
            mime_type=mime_type,
        )
        typer.echo(out)

    return app
