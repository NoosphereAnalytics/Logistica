from __future__ import annotations

"""
Utilities focused on creating RawData sidecar files and lightweight helpers
to decorate arbitrary downloaders. The primary responsibility here is metadata
creation; actual downloading can be handled by whatever tool you prefer
(`requests`, `curl`, `yt-dlp`, etc.).
"""

import hashlib
import os
import typing as t

from opentelemetry import trace
from opentelemetry.metrics import get_meter_provider

from logistica.core.types.raw_data import RawData
from logistica.infrastructure.logging.universal_logger import setup_logger
from logistica.core import settings

tracer = trace.get_tracer(__name__)
meter = get_meter_provider().get_meter(__name__)

# Basic counters for observability. These are intentionally lightweight and
# do not assume any specific backend.
metric_ok = meter.create_counter(
    name="downloads_ok", unit="1", description="Count of successful downloads/metadata writes"
)
metric_error = meter.create_counter(
    name="downloads_error", unit="1", description="Count of failed downloads/metadata writes"
)
metric_bytes = meter.create_counter(
    name="downloads_bytes", unit="By", description="Total bytes written for downloads"
)
metric_filecount = meter.create_counter(
    name="downloads_filecount", unit="1", description="Files produced in current process"
)


log = setup_logger(settings.log_level)


class RawDataWriter:
    """Creates `.download` sidecar files for a given binary on disk.

    This class does not perform the download. It computes the MD5, constructs
    a `RawData` record, writes it to `<bin_path>.download`, and emits basic metrics.
    """

    def __init__(self, client_id: str | None = None, attrs: dict[str, t.Any] | None = None) -> None:
        self.client_id = client_id
        self.attrs = attrs or {}
        self._filecount = 0

    def write_metadata(
        self,
        bin_path: str,
        download_url: str | None = None,
        source_url: str | None = None,
        mime_type: str | None = None,
    ) -> RawData:
        """Compute MD5 and write `<bin_path>.download` JSON.

        Returns the `RawData` instance that was written.
        """
        with tracer.start_as_current_span(
            "rawdata.write_metadata", attributes={"path": bin_path, "download_url": download_url or ""}
        ):
            md5 = self._md5_of(bin_path)
            meta = RawData(
                download_url=download_url or "",
                source_url=source_url,
                mime_type=mime_type,
                filename=os.path.basename(bin_path),
                original_filename=os.path.basename(bin_path),
                datapath=bin_path,
                md5=md5,
                client_id=self.client_id,
            )
            with open(bin_path + ".download", "w", encoding="utf-8") as fh:
                fh.write(meta.model_dump_json(indent=2))

            try:
                size = os.path.getsize(bin_path)
            except OSError:
                size = 0

            # Emit metrics
            kind = (mime_type or "binary")
            metric_ok.add(1, {"kind": kind} | self.attrs)
            metric_bytes.add(size, {"kind": kind} | self.attrs)
            self._filecount += 1
            return meta

    def publish_filecount(self) -> int:
        metric_filecount.add(self._filecount, {"kind": "writer"} | self.attrs)
        return self._filecount

    def _md5_of(self, path: str) -> str:
        h = hashlib.md5()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()


F = t.TypeVar("F", bound=t.Callable[..., str])


def with_rawdata_metadata(
    writer: RawDataWriter,
    download_url: str | t.Callable[..., str] | None = None,
    source_url: str | t.Callable[..., str] | None = None,
    mime_type: str | t.Callable[..., str] | None = None,
) -> t.Callable[[F], F]:
    """Decorator factory for functions that perform downloads.

    The wrapped function must return the local path to the downloaded file (str).
    You may provide constants or callables for `download_url`, `source_url`, and
    `mime_type`. If a callable is provided, it will be invoked with the same
    `*args, **kwargs` passed to the wrapped function.
    """

    def _resolve(v: str | t.Callable[..., str] | None, *a: t.Any, **kw: t.Any) -> str | None:
        if v is None:
            return None
        return v(*a, **kw) if callable(v) else v

    def decorator(fn: F) -> F:
        def wrapper(*args: t.Any, **kwargs: t.Any) -> str:
            path = fn(*args, **kwargs)
            try:
                du = _resolve(download_url, *args, **kwargs) or ""
                su = _resolve(source_url, *args, **kwargs)
                ct = _resolve(mime_type, *args, **kwargs)
                writer.write_metadata(path, du, su, ct)
                return path
            except Exception as e:  # noqa: BLE001 - we convert to metrics + re-raise
                metric_error.add(1, {"kind": "decorator"} | writer.attrs)
                log.error(f"metadata write failed for {path}: {e}")
                raise

        return t.cast(F, wrapper)

    return decorator

