#!/usr/bin/env python3
"""Serve a signed FluxOS update channel without directory browsing."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


class ChannelHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    channel_directory: Path

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        files = {
            "/manifest.fluxup": ("manifest.fluxup", "application/vnd.fluxos.update"),
            "/FLUXKERN.EFI": ("FLUXKERN.EFI", "application/octet-stream"),
        }
        selected = files.get(path)
        if selected is None:
            self._send(404, b"not found\n", "text/plain; charset=utf-8")
            return
        file_path = self.channel_directory / selected[0]
        if not file_path.is_file():
            self._send(503, b"channel incomplete\n", "text/plain; charset=utf-8")
            return
        self._send(200, file_path.read_bytes(), selected[1])

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.client_address[0]} - {format % args}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18080)
    args = parser.parse_args()
    required = (args.directory / "manifest.fluxup", args.directory / "FLUXKERN.EFI")
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        parser.error("channel is incomplete: " + ", ".join(missing))
    ChannelHandler.channel_directory = args.directory.resolve()
    server = ThreadingHTTPServer((args.host, args.port), ChannelHandler)
    print(f"FluxOS update channel: http://{args.host}:{server.server_port}/manifest.fluxup")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
