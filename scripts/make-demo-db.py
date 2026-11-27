"""Собрать маленький демо-датасет для `docker compose up` (issue #12, DoD).

Полный тестовый датасет (11 422 строки) остаётся для тестов; демо-стенду
достаточно нескольких строк. В демо-набор входят:
- ШИ демо-этикеток регистратора (DemoLabel: 001 «Возврат», 004 «Досылка», 219 «Приём»);
- синтетический негабарит IN26111600999 (BR-004/SC-010 — сценарий «В группу РПО»);
- остальные строки — разнообразие видов/категорий для карточки отправления.

Строки копируются из полного CSV дословно (заголовок и кодировка — один в один).
"""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "reference" / "test-db-outgoing-shipments.csv"
DST = ROOT / "reference" / "demo-db-outgoing-shipments.csv"

# RS-010: фиксированный набор демо-ШИ; 999 — негабарит (BR-004)
DEMO_BARCODES = [
    "IN261116000001",
    "IN261116000002",
    "IN261116000003",
    "IN261116000004",
    "IN261116000005",
    "IN261116000006",
    "IN261116000007",
    "IN261116000008",
    "IN261116000219",
    "IN26111600999",
]

with open(SRC, encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f, delimiter=";")
    header = reader.fieldnames
    key = header[0]
    rows = [dict(r) for r in reader if r[key].strip() in DEMO_BARCODES]

missing = set(DEMO_BARCODES) - {r[key].strip() for r in rows}
if missing:
    raise SystemExit(f"не найдены в исходном CSV: {sorted(missing)}")

with open(DST, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=header, delimiter=";")
    writer.writeheader()
    writer.writerows(rows)

print(f"demo CSV: {DST.name}, строк: {len(rows)}")
