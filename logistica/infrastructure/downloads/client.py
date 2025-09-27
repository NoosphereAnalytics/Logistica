"""Helpers for fetching binaries and emitting consistent metadata sidecars."""

from __future__ import annotations

import hashlib
import mimetypes
import os
import subprocess
import typing as t

import requests
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from logistica.core import settings
from logistica.infrastructure.logging.universal_logger import setup_logger

from .rawdata import RawDataWriter, metric_error

tracer = trace.get_tracer(__name__)

log = setup_logger(settings.log_level)


class DownloadError(Exception):
    ...


class DownloadClient:
    """Single authority for **all** binary fetches."""

    def __init__(
        self,
        user_agent: str | None = None,
        timeout: int = 60,
        attrs: dict[str, t.Any] | None = None,
        module: str | None = None,
    ) -> None:
        """
        Set a global:
          - user agent for HTTP requests
          - timeout for HTTP requests
          - attrs for metrics
          - if the name of the module is added, it will show up in download metadata (useful for debugging).
        """
        effective_user_agent = user_agent or settings.user_agent
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": effective_user_agent})
        self.attrs = attrs or {}
        self.timeout = timeout
        self.module = module or "downloads"
        self._filecount = 0
        self._writer = RawDataWriter(client_id=self.module, attrs=self.attrs)

    def http(
        self,
        url: str,
        save_dir: str,
        filename: str | None = None,
        source_page: str | None = None,
        force_ext: str | None = None,
    ) -> str:
        """Download a resource via HTTP and write RawData sidecar metadata."""

        return self._download_http(url, save_dir, filename, source_page, force_ext)

    def pdf(
        self,
        url: str,
        save_dir: str,
        filename: str | None = None,
        source_page: str | None = None,
    ) -> str:
        return self.http(url, save_dir, filename, source_page, force_ext=".pdf")

    def binary(
        self,
        url: str,
        save_dir: str,
        filename: str | None = None,
        source_page: str | None = None,
    ) -> str:
        return self.http(url, save_dir, filename, source_page)

    def yt_dlp_audio(
        self, yt_url: str, save_dir: str, filename: str | None = None, source_page=None
    ) -> str:
        """Use yt-dlp → mp3. Returns final path."""
        with tracer.start_as_current_span(
            "download.yt_dlp_audio", attributes={"url": yt_url}
        ):
            os.makedirs(save_dir, exist_ok=True)
            if not filename:
                filename = f"{save_dir}/%(title)s_%(id)s.%(ext)s"
            else:
                filename = f"{save_dir}/{filename}.%(ext)s"
            try:
                res = subprocess.run(
                    [
                        "yt-dlp",
                        "-x",
                        "--audio-format",
                        "mp3",
                        "-o",
                        filename,
                        "--print",
                        "after_move:filepath",
                        yt_url,
                    ],
                    text=True,
                    capture_output=True,
                    check=True,
                )
                mp3_path = res.stdout.strip()
            except subprocess.CalledProcessError as e:
                metric_error.add(1, {"kind": "yt-dlp"} | self.attrs)
                raise DownloadError(f"yt-dlp failed on url {yt_url}: {e}")

            # Write RawData sidecar
            self._writer.write_metadata(mp3_path, yt_url, source_page, "audio/mpeg")
            log.info(f"successfully downloaded: {mp3_path}")
            self._filecount += 1
            return mp3_path

    def meta_for_existing(
        self,
        bin_path: str,
        download_url: str | None = None,
        source_page: str | None = None,
        content_type: str | None = None,
    ) -> None:
        """
        Compute MD5, write <bin_path>.download and emit metrics.
        'download_url' can be None if unknown; we still log size/hash.
        """
        self._writer.write_metadata(
            bin_path, download_url=download_url, source_url=source_page, mime_type=content_type
        )
        log.info(f"added metadata for existing file: {bin_path}")
        self._filecount += 1

    def publish_filecount(self) -> int:
        """Publish a metric showing the total files produced by the client so far."""

        self._writer.publish_filecount()
        return self._filecount

    # -------- internal ------------------------------------------------------
    def _download_http(
        self,
        url: str,
        save_dir: str,
        filename: str | None,
        source_page: str | None,
        force_ext: str | None = None,
    ) -> str:
        kind = mimetypes.guess_extension(
            mimetypes.guess_type(url)[0] or "application/octet-stream"
        )
        with tracer.start_as_current_span(
            "download.http", attributes={"url": url, "kind": kind}
        ) as span:
            r = self.session.get(url, stream=True, timeout=self.timeout)
            if r.status_code != 200:
                span.set_status(Status(StatusCode.ERROR, str(r.status_code)))
                metric_error.add(1, {"kind": kind} | self.attrs)
                log.error(f"download failed url: {url} status: {r.status_code}")
                raise DownloadError(f"{url} → {r.status_code}")

            fname = (
                filename or url.split("/")[-1] or hashlib.md5(url.encode()).hexdigest()
            )
            if "." not in fname:
                if force_ext:
                    fname += force_ext
                elif kind:
                    fname += kind
            os.makedirs(save_dir, exist_ok=True)
            path = os.path.join(save_dir, fname)

            with open(path, "wb") as fh:
                for chunk in r.iter_content(1024 * 1024):
                    fh.write(chunk)

            # Write RawData sidecar
            self._writer.write_metadata(path, url, source_page, r.headers.get("content-type"))
            log.info(f"downloaded: {path}")
            self._filecount += 1
            return path

    # -------- metadata helpers ---------------------------------------------

    def _write_meta(self, bin_path, url, source_page, mime):
        # Backwards compat shim; delegate to RawDataWriter
        self._writer.write_metadata(bin_path, url, source_page, mime)
