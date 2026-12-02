from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.main import app

ROOT_DIR = Path(__file__).resolve().parents[3]
OPENAPI_PATH = ROOT_DIR / "contracts" / "openapi.json"


def rendered_openapi() -> str:
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Export the StoryGlow FastAPI OpenAPI contract.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail when contracts/openapi.json is not synchronized with the FastAPI application.",
    )
    args = parser.parse_args()
    rendered = rendered_openapi()

    if args.check:
        if not OPENAPI_PATH.exists() or OPENAPI_PATH.read_text(encoding="utf-8") != rendered:
            raise SystemExit(
                "contracts/openapi.json is stale; run python scripts/export_openapi.py"
            )
        print(f"OpenAPI contract is current: {OPENAPI_PATH}")
        return

    OPENAPI_PATH.write_text(rendered, encoding="utf-8")
    print(f"Exported OpenAPI contract: {OPENAPI_PATH}")


if __name__ == "__main__":
    main()
