"""Run from the repository root with python -m scripts.check_postgres."""

import sys

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import load_settings
from backend.app.database import build_engine


def main() -> int:
    try:
        settings = load_settings()
    except RuntimeError:
        print("Invalid settings. Compare .env with .env.example.", file=sys.stderr)
        return 1

    engine = build_engine(settings)
    try:
        with Session(engine) as session:
            if session.scalar(text("SELECT 1")) != 1:
                print("Unexpected PostgreSQL response.", file=sys.stderr)
                return 1
    except SQLAlchemyError:
        print(
            "PostgreSQL check failed. Check Docker Compose, host, port and database credentials.",
            file=sys.stderr,
        )
        return 1
    finally:
        engine.dispose()
    print("PASS: PostgreSQL SELECT 1 returned 1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
