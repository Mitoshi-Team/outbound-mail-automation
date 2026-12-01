"""Собрать маленький демо-датасет для `docker compose up` (issue #12, DoD).

Полный тестовый датасет (11 422 строки) остаётся для тестов; демо-стенду
достаточно нескольких строк. В демо-набор входят:
- ШИ демо-этикеток регистратора (DemoLabel: возврат, досылка, приём);
- синтетический негабарит (BR-004/SC-010 — сценарий «В группу РПО»);
- остальные строки — разнообразие видов/категорий для карточки отправления.

Полный CSV служит только источником реквизитов: старые ШИ заменяются
синтетическими значениями 14 цифр / S10 по BR-007 только в демо-CSV.
"""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "reference" / "test-db-outgoing-shipments.csv"
DST = ROOT / "reference" / "demo-db-outgoing-shipments.csv"

# Ключ — ШИ исходной строки, значение — ШИ демо-стенда. Три значения используются
# на этикетках в DemoLabel.tsx; строка 999 остаётся негабаритом (BR-004).
DEMO_BARCODES = {
    "IN261116000001": "99000011000017",
    "IN261116000002": "99000011000024",
    "IN261116000003": "99000011000031",
    "IN261116000004": "RR123456785RU",
    "IN261116000005": "99000011000055",
    "IN261116000006": "99000011000062",
    "IN261116000007": "99000011000079",
    "IN261116000008": "99000011000086",
    "IN261116000219": "99000011002196",
    "IN26111600999": "99000011009997",
}

with open(SRC, encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f, delimiter=";")
    header = reader.fieldnames
    key = header[0]
    rows = [dict(r) for r in reader if r[key].strip() in DEMO_BARCODES]

missing = set(DEMO_BARCODES) - {r[key].strip() for r in rows}
if missing:
    raise SystemExit(f"не найдены в исходном CSV: {sorted(missing)}")

for row in rows:
    row[key] = DEMO_BARCODES[row[key].strip()]

with open(DST, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=header, delimiter=";")
    writer.writeheader()
    writer.writerows(rows)

print(f"demo CSV: {DST.name}, строк: {len(rows)}")
