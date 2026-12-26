"""Check Qdrant REST access without changing any collections."""

import sys
from contextlib import closing

from qdrant_client.http.exceptions import ApiException

from backend.app.config import load_settings
from backend.app.qdrant import build_qdrant_client


def main() -> int:
    try:
        settings = load_settings()
    except RuntimeError:
        print("Invalid settings. Compare .env with .env.example.", file=sys.stderr)
        return 1

    try:
        with closing(build_qdrant_client(settings)) as client:
            count = len(client.get_collections().collections)
    except (ApiException, ValueError, OSError):
        print("Qdrant check failed. Check Docker Compose and QDRANT_URL.", file=sys.stderr)
        return 1
    print(f"PASS: Qdrant REST reachable, collections={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
