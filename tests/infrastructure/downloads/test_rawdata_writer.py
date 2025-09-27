import json
import os
import tempfile
import unittest

from logistica.infrastructure.downloads.rawdata import RawDataWriter


class TestRawDataWriter(unittest.TestCase):
    def test_write_metadata_creates_download_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bin_path = os.path.join(tmpdir, "sample.bin")
            with open(bin_path, "wb") as fh:
                fh.write(b"hello logistica")

            writer = RawDataWriter(client_id="test-client", attrs={"env": "test"})
            meta = writer.write_metadata(
                bin_path,
                download_url="https://example.com/sample.bin",
                source_url="https://example.com/page",
                mime_type="application/octet-stream",
            )

            sidecar_path = bin_path + ".download"
            self.assertTrue(os.path.exists(sidecar_path))

            with open(sidecar_path, "r", encoding="utf-8") as fh:
                payload = json.load(fh)

            self.assertEqual(payload["filename"], "sample.bin")
            self.assertEqual(payload["datapath"], bin_path)
            self.assertEqual(payload["download_url"], "https://example.com/sample.bin")
            self.assertEqual(payload["mime_type"], "application/octet-stream")
            self.assertEqual(payload["client_id"], "test-client")
            self.assertEqual(meta.mime_type, "application/octet-stream")

            # publish_filecount increments a separate counter and returns the tally
            self.assertEqual(writer.publish_filecount(), 1)


if __name__ == "__main__":
    unittest.main()
