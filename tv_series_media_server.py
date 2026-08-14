#!/usr/bin/env python3
"""
HTTP Media Streaming Server

Lightweight media streaming server with HTTP Byte-Range (206 Partial Content)
support for responsive video seeking in mobile video players (VLC, Safari, Chrome).
Includes a clean, responsive web directory listing.
"""

import sys
import os
import re
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
import argparse

DEFAULT_SERVE_DIR = os.environ.get("MEDIA_DIR", os.path.expanduser("~/Videos"))
DEFAULT_PORT = int(os.environ.get("MEDIA_SERVER_PORT", 8090))
DEFAULT_HOST = os.environ.get("MEDIA_SERVER_HOST", "0.0.0.0")

SERVE_DIR = DEFAULT_SERVE_DIR


class MediaStreamHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Suppress verbose standard request logging
        pass

    def send_range_response(self, file_path, start, end, file_size, content_type):
        length = (end - start) + 1
        self.send_response(206)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Content-Length", str(length))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        with open(file_path, "rb") as f:
            f.seek(start)
            remaining = length
            chunk_size = 64 * 1024
            while remaining > 0:
                read_len = min(remaining, chunk_size)
                data = f.read(read_len)
                if not data:
                    break
                self.wfile.write(data)
                remaining -= len(data)

    def do_GET(self):
        os.makedirs(SERVE_DIR, exist_ok=True)
        url_path = urllib.parse.unquote(self.path.split('?')[0])

        if url_path == "/" or url_path == "":
            self.render_directory_listing()
            return

        rel_path = url_path.lstrip('/')
        file_path = os.path.join(SERVE_DIR, rel_path)

        if not os.path.exists(file_path) or not os.path.isfile(file_path):
            self.send_error(404, "File Not Found")
            return

        file_size = os.path.getsize(file_path)
        ext = os.path.splitext(file_path)[1].lower()

        mime_types = {
            ".mkv": "video/x-matroska",
            ".mp4": "video/mp4",
            ".avi": "video/x-msvideo",
            ".mov": "video/quicktime",
            ".webm": "video/webm",
            ".m4v": "video/mp4",
            ".mp3": "audio/mpeg",
            ".aac": "audio/aac",
            ".flac": "audio/flac"
        }
        content_type = mime_types.get(ext, "application/octet-stream")

        range_header = self.headers.get("Range")
        if range_header:
            match = re.search(r"bytes=(\d+)-(\d*)", range_header)
            if match:
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else file_size - 1
                if start >= file_size:
                    self.send_error(416, "Requested Range Not Satisfiable")
                    return
                end = min(end, file_size - 1)
                self.send_range_response(file_path, start, end, file_size, content_type)
                return

        # Full file fallback
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_size))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def render_directory_listing(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

        files = []
        for root, _, filenames in os.walk(SERVE_DIR):
            for fn in filenames:
                full_p = os.path.join(root, fn)
                rel_p = os.path.relpath(full_p, SERVE_DIR)
                files.append(rel_p)
        files.sort()

        html = [
            "<!DOCTYPE html><html><head>",
            "<meta name='viewport' content='width=device-width, initial-scale=1'>",
            "<title>Media Streaming Library</title>",
            "<style>",
            "body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 20px; background: #0f172a; color: #f8fafc; line-height: 1.5; }",
            "h2 { color: #38bdf8; font-size: 22px; margin-bottom: 16px; }",
            "ul { list-style: none; padding: 0; }",
            "li { margin: 8px 0; padding: 12px 16px; background: #1e293b; border-radius: 8px; transition: background 0.2s; }",
            "li:hover { background: #334155; }",
            "a { color: #38bdf8; text-decoration: none; font-size: 15px; font-weight: 600; word-break: break-all; }",
            ".size { color: #94a3b8; font-size: 13px; margin-top: 4px; }",
            "</style></head><body>",
            "<h2>🎬 Media Streaming Library</h2>",
            "<ul>"
        ]

        count = 0
        for f in files:
            full_p = os.path.join(SERVE_DIR, f)
            if os.path.isfile(full_p):
                sz_mb = os.path.getsize(full_p) / (1024 * 1024)
                enc_name = urllib.parse.quote(f.replace("\\", "/"))
                html.append(f"<li><a href='/{enc_name}'>{f}</a><div class='size'>{sz_mb:.1f} MB</div></li>")
                count += 1

        if count == 0:
            html.append("<li>No media files found in directory.</li>")

        html.append("</ul></body></html>")
        self.wfile.write("\n".join(html).encode("utf-8"))


def main():
    global SERVE_DIR
    parser = argparse.ArgumentParser(description="Lightweight HTTP Video Streaming Server with Byte-Range support")
    parser.add_argument("--dir", type=str, default=DEFAULT_SERVE_DIR, help="Directory containing media files")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port to listen on (default: 8090)")
    parser.add_argument("--host", type=str, default=DEFAULT_HOST, help="Host to bind to (default: 0.0.0.0)")
    args = parser.parse_args()

    SERVE_DIR = os.path.abspath(os.path.expanduser(args.dir))
    os.makedirs(SERVE_DIR, exist_ok=True)

    server = HTTPServer((args.host, args.port), MediaStreamHandler)
    print(f"[✓] Media streaming server active at http://{args.host}:{args.port}")
    print(f"[✓] Serving directory: {SERVE_DIR}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Server stopped.")


if __name__ == "__main__":
    main()
