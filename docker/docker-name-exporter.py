#!/usr/bin/env python3
"""
docker-name-exporter.py
Exposes a single Prometheus metric:
  docker_container_info{id="<full_id>", name="<container_name>", service="<compose_service>"} 1

This lets Grafana join cAdvisor's id-only metrics with human-readable names.
"""
import time
import subprocess
import json
from http.server import HTTPServer, BaseHTTPRequestHandler

PORT = 9417


def get_containers():
    try:
        raw = subprocess.check_output(
            ["docker", "ps", "--no-trunc",
             "--format", '{"id":"{{.ID}}","name":"{{.Names}}","labels":"{{.Labels}}"}'],
            text=True
        )
        containers = []
        for line in raw.strip().splitlines():
            c = json.loads(line)
            service = ""
            for lbl in c.get("labels", "").split(","):
                if lbl.startswith("com.docker.compose.service="):
                    service = lbl.split("=", 1)[1]
            containers.append({
                "id":      c["id"],
                "name":    c["name"].lstrip("/"),
                "service": service,
            })
        return containers
    except Exception as e:
        print(f"[exporter] error: {e}")
        return []


def build_metrics():
    lines = [
        "# HELP docker_container_info Maps container ID to name and compose service.",
        "# TYPE docker_container_info gauge",
    ]
    for c in get_containers():
        full_id = f"/docker/{c['id']}"
        lines.append(
            f'docker_container_info{{id="{full_id}",name="{c["name"]}",service="{c["service"]}"}} 1'
        )
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/metrics", "/metrics/"):
            body = build_metrics().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass  # suppress per-request logs


if __name__ == "__main__":
    print(f"[docker-name-exporter] Listening on :{PORT}/metrics", flush=True)
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
