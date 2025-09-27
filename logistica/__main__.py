from __future__ import annotations

import typer

from logistica.cli.app import create_app
from logistica.infrastructure.logging.universal_logger import setup_logger
from logistica.core import settings
from logistica.core.types import EntityRegistry


def main() -> None:
    setup_logger(settings.log_level)
    # Initialize OpenTelemetry if available in this installation
    try:
        from logistica.observability.otel import init_otel  # type: ignore

        init_otel()
    except Exception:
        pass
    # Build a local registry for this process and load domains
    er = EntityRegistry()
    er.ensure_domains_loaded()
    app = create_app(er)
    app()


if __name__ == "__main__":
    main()
