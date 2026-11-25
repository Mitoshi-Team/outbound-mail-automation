"""Экспорт OpenAPI-схемы для генерации TS-типов фронта.

Запуск (из services/backend): uv run python scripts/export_openapi.py
Результат: openapi.json рядом с pyproject.toml → npm run gen:api (фронт).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json  # noqa: E402

from app.main import app  # noqa: E402

out = Path(__file__).resolve().parents[1] / "openapi.json"
out.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2), encoding="utf-8")
print(f"OpenAPI schema exported: {out}")
