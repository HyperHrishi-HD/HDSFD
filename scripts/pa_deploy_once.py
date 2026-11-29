#!/usr/bin/env python3
"""One-shot PythonAnywhere upload for files missed by an interrupted deploy.

The normal deploy script uploads every runtime file. A network drop stopped it
after app.py/index.html/app.js, before liquid-glass.js and the PDF import
module. This script uploads only those missing files and reloads the webapp.
"""

import os
import sys
import time

import requests

USER = os.environ.get("PA_USERNAME", "HDSFD")
DOMAIN = os.environ.get("PA_DOMAIN", "HDSFD.pythonanywhere.com")
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REMOTE_DIR = f"/home/{USER}/HDSFD"
API = f"https://www.pythonanywhere.com/api/v0/user/{USER}"

MISSING_FILES = (
    "app.js",
    "index.html",
    "liquid-glass.js",
    "backend/school_import_framework.py",
    "vendor/pypdf.zip",
)


def main():
    token = (os.environ.get("PA_API_TOKEN") or "").strip()
    if not token:
        sys.exit("PA_API_TOKEN is required")
    headers = {"Authorization": f"Token {token}"}

    for rel_path in MISSING_FILES:
        local_path = os.path.join(ROOT_DIR, rel_path)
        with open(local_path, "rb") as handle:
            payload = handle.read()
        response = None
        for _attempt in range(6):
            response = requests.post(
                f"{API}/files/path{REMOTE_DIR}/{rel_path}",
                headers=headers,
                files={"content": (os.path.basename(rel_path), payload, "application/octet-stream")},
                timeout=120,
            )
            if response.status_code != 429:
                break
            wait = 25
            marker = "available in "
            if marker in response.text:
                try:
                    wait = int(response.text.split(marker, 1)[1].split(" ", 1)[0]) + 2
                except ValueError:
                    pass
            print(f"rate limited on {rel_path}; waiting {wait}s")
            time.sleep(wait)
        if response.status_code not in (200, 201):
            sys.exit(f"Upload failed for {rel_path}: HTTP {response.status_code} {response.text[:200]}")
        print(f"uploaded {rel_path}")
        time.sleep(2)

    response = requests.post(f"{API}/webapps/{DOMAIN}/reload/", headers=headers, timeout=120)
    if response.status_code != 200:
        sys.exit(f"Reload failed: HTTP {response.status_code} {response.text[:200]}")
    print("reloaded webapp")

    health = requests.get(f"https://{DOMAIN}/api/health", timeout=30)
    print(f"health: HTTP {health.status_code} {health.text[:120]}")
    if health.status_code != 200:
        sys.exit("Health check failed after reload")


if __name__ == "__main__":
    main()
