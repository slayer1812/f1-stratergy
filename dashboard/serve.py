"""Launch the f1strat interactive telemetry & strategy dashboard."""
from __future__ import annotations

import http.server
import socketserver
import webbrowser
from pathlib import Path

PORT = 8080
DIRECTORY = Path(__file__).parent.resolve()

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIRECTORY), **kwargs)

def main():
    socketserver.TCPServer.allow_reuse_address = True
    port = PORT
    for attempt in range(5):
        try:
            with socketserver.TCPServer(("", port), Handler) as httpd:
                url = f"http://localhost:{port}/index.html"
                print("=" * 65)
                print("  f1strat // HIGH-PERFORMANCE TELEMETRY & STRATEGY DASHBOARD")
                print("=" * 65)
                print(f"  [+] Server running at: {url}")
                print(f"  [+] Serving from:      {DIRECTORY}")
                print("  [+] Press Ctrl+C in this terminal to stop the server.")
                print("=" * 65)
                webbrowser.open(url)
                httpd.serve_forever()
                break
        except OSError:
            port += 1

if __name__ == "__main__":
    main()
