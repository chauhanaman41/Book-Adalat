from __future__ import annotations

import json
import sys
from pathlib import Path

from book_adalat.config import Settings
from book_adalat.main import create_app


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    settings = Settings(
        APP_ENV="test",
        PROVIDER_MODE="fake",
        DISABLE_WORKER=True,
        DATA_DIR=root / "artifacts" / "openapi_tmp",
    )
    app = create_app(settings=settings, auto_migrate=False)
    schema = app.openapi()
    out_path = root / "docs" / "openapi.json"
    out_path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    routes = sorted(
        (method.upper(), path)
        for path, ops in schema.get("paths", {}).items()
        for method in ops
        if method.lower() in {"get", "post", "patch", "delete"}
    )
    print(f"Wrote {out_path} with {len(routes)} operations:")
    for method, path in routes:
        print(f"  {method:6s} {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
