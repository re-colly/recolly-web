from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a running Recolly API.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    url = args.base_url.rstrip("/") + "/health"
    try:
        with urllib.request.urlopen(url, timeout=args.timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"smoke test failed for {url}: {exc}", file=sys.stderr)
        return 1
    if payload != {"status": "ok"}:
        print(f"smoke test failed for {url}: unexpected payload {payload!r}", file=sys.stderr)
        return 1
    print(f"smoke test passed for {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
