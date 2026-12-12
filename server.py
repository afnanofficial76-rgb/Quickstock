"""
Production-quality Standalone HTTP & REST API Server for
AI-Based Inventory Management System.
Uses Python standard library (http.server, socketserver).
Zero external dependencies required.
Serves:
1. Static Single-Page Application (React, Tailwind CSS, Lucide icons, Recharts)
2. Comprehensive REST API (/api/*)
"""

import http.server
import socketserver
import os
import sys
import mimetypes
import urllib.parse
from backend.app import APIRouter
from backend.database import init_db
from backend.seed_data import seed_database

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

class InventoryRequestHandler(http.server.BaseHTTPRequestHandler):
    router = APIRouter()

    def do_OPTIONS(self):
        status, headers, body = self.router.handle("OPTIONS", self.path, {}, dict(self.headers), b"")
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = parsed.query
        params = urllib.parse.parse_qs(query)
        flat_params = {k: v[0] if len(v) == 1 else v for k, v in params.items()}

        # 1. API Routes
        if path.startswith("/api/"):
            status, headers, body = self.router.handle("GET", path, flat_params, dict(self.headers), b"")
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
            return

        # 2. Static Frontend Files
        if path == "/" or path == "":
            file_path = os.path.join(FRONTEND_DIR, "index.html")
        else:
            # Prevent directory traversal
            clean_path = os.path.normpath(path.lstrip("/"))
            file_path = os.path.join(FRONTEND_DIR, clean_path)

        if os.path.isfile(file_path):
            mime_type, _ = mimetypes.guess_type(file_path)
            mime_type = mime_type or "text/plain"
            with open(file_path, "rb") as f:
                content = f.read()
            self.send_response(200)
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(content)
        else:
            # Fallback to index.html for Single Page Application client-side routing
            index_path = os.path.join(FRONTEND_DIR, "index.html")
            if os.path.isfile(index_path):
                with open(index_path, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            else:
                self.send_error(404, "File Not Found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = parsed.query
        params = urllib.parse.parse_qs(query)
        flat_params = {k: v[0] if len(v) == 1 else v for k, v in params.items()}

        content_length = int(self.headers.get("Content-Length", 0))
        body_bytes = self.rfile.read(content_length) if content_length > 0 else b""

        status, headers, body = self.router.handle("POST", path, flat_params, dict(self.headers), body_bytes)
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = parsed.query
        params = urllib.parse.parse_qs(query)
        flat_params = {k: v[0] if len(v) == 1 else v for k, v in params.items()}

        content_length = int(self.headers.get("Content-Length", 0))
        body_bytes = self.rfile.read(content_length) if content_length > 0 else b""

        status, headers, body = self.router.handle("PUT", path, flat_params, dict(self.headers), body_bytes)
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = parsed.query
        params = urllib.parse.parse_qs(query)
        flat_params = {k: v[0] if len(v) == 1 else v for k, v in params.items()}

        status, headers, body = self.router.handle("DELETE", path, flat_params, dict(self.headers), b"")
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        # Keep server log output clean and readable
        sys.stderr.write(f"[{self.log_date_time_string()}] {format % args}\n")

def run_server(host="0.0.0.0", port=8000, allow_port_fallback=True):
    init_db()
    seed_database()

    class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True
        daemon_threads = True

    try:
        server = ThreadedTCPServer((host, port), InventoryRequestHandler)
        print(f"============================================================")
        print(f"  Quickstock — Inventory Management & Forecasting System")
        print(f"  Server running live at: http://{host}:{port}/")
        if host == "0.0.0.0":
            print(f"  Local browser link: http://localhost:{port}/")
        print(f"  Default Login Credentials:")
        print(f"    - Administrator: admin / admin123 (Full Management & ML)")
        print(f"    - Operations Staff: staff / staff123 (POS & Inventory)")
        print(f"============================================================")
        server.serve_forever()
    except OSError as e:
        if allow_port_fallback and "Address already in use" in str(e):
            print(f"Port {port} in use, trying port {port + 1}...")
            run_server(host, port + 1, allow_port_fallback=True)
        else:
            raise e

if __name__ == "__main__":
    env_port = os.environ.get("PORT")
    port = int(env_port) if env_port else (int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
    host = os.environ.get("HOST", "0.0.0.0")
    run_server(host=host, port=port, allow_port_fallback=not bool(env_port))
