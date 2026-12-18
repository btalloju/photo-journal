"""Dump the FastAPI app's OpenAPI schema to JSON without a live DB connection.

Relies on `core.db`'s engine being lazily constructed (see core/db.py) — this
script never triggers a DB connection, only imports the app to read its route
table. Run from backend/: `uv run python scripts/dump_openapi.py`.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.main import app  # noqa: E402

OUTPUT_PATH = Path(__file__).resolve().parents[2] / "frontend" / "openapi.json"


def main() -> None:
    schema = app.openapi()
    OUTPUT_PATH.write_text(json.dumps(schema, indent=2))
    print(f"Wrote OpenAPI schema to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
