"""HTML-шаблоны печатных форм: ярлык ёмкости и накладная ф.23а.

Печать — через headless-печать HTML (BR-011): бэкенд отдаёт готовый HTML,
фронт показывает его в iframe и печатает средствами браузера (PDF). Шаблоны —
простые f-строки без новых зависимостей (RS-003); все значения данных
экранируются — модель тары и направление вводит оператор (RSec: HTML-инъекция).
"""

import time

from html import escape

# RS-010: конфигурационные константы печатных форм
# BR-016: повторная печать помечается водяным знаком. Формулировка «копия ·
# повторная печать» (правка инженера): повторная печать правилом разрешена,
# знак лишь помечает документ как дубликат, а не запрещает печать
WATERMARK_TEXT = "копия · повторная печать"
SYNTHETIC_NOTICE = "Данные вымышленные"  # BR-014
LABEL_TITLE = "Ярлык ёмкости"
# Титул — как в руководстве СИП («накладная ф.23-а», reference/): коды форм не
# выдумываем — форма видна заказчику (замечание ревью PR #15: «0-3а-п» нет в материалах кейса)
INVOICE_TITLE = "Накладная ф.23а"
F16_TITLE = "Накладная ф.16"
INVOICE_NO_DIRECTIONS_TITLE = "Ведомость количеств"
DIRECTION_ABSENT = "не указано"

_PRINT_CSS = """
  @page { margin: 12mm; }
  body { font-family: Arial, sans-serif; color: #000; margin: 0; }
  /* На экране (PDF-превью в iframe) @page не действует — контент упирался в края;
     в печать отступы не идут, там поля задаёт @page */
  @media screen { body { padding: 16px 16px 24px; box-sizing: border-box; } }
  .doc { max-width: 700px; margin: 0 auto; }
  .doc h1 { font-size: 18px; text-align: center; margin: 0 0 4px; }
  .doc .subtitle { text-align: center; color: #444; font-size: 12px; margin: 0 0 12px; }
  .doc table { width: 100%; border-collapse: collapse; margin-top: 8px; }
  .doc td, .doc th { border: 1px solid #000; padding: 4px 8px; font-size: 13px; text-align: left; }
  .doc th { background: #eee; }
  .doc .barcode { font-family: "Courier New", monospace; font-size: 22px;
                  letter-spacing: 3px; text-align: center; padding: 8px;
                  border: 2px solid #000; margin: 12px 0; font-weight: bold; }
  .doc .marks { margin-top: 8px; font-size: 14px; font-weight: bold; }
  .doc .notice { color: #666; font-size: 10px; margin-top: 16px; }
  .doc .watermark { position: fixed; inset: 0; display: flex; align-items: center;
                    justify-content: center; pointer-events: none; z-index: -1; }
  .doc .watermark span { transform: rotate(-35deg); font-size: 48px;
                    letter-spacing: 8px; text-transform: uppercase;
                    color: rgba(100, 116, 139, 0.16); border: 5px solid rgba(100, 116, 139, 0.16);
                    border-radius: 12px; padding: 6px 20px; white-space: nowrap; font-weight: bold; }
"""

_CSS = f"<style>{_PRINT_CSS}</style>"


def _page(title: str, body: str, watermark: bool) -> str:
    """Каркас печатной страницы; при повторной печати — водяной знак (BR-016)."""
    mark = (
        f'<div class="watermark"><span>{escape(WATERMARK_TEXT)}</span></div>'
        if watermark
        else ""
    )
    return f"<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>{escape(title)}</title>{_CSS}</head><body>{mark}<div class='doc'>{body}</div></body></html>"


def render_label_html(
    *,
    container_barcode: str | None,
    direction: str | None,
    kind: str,
    category: str | None,
    content_kind: str | None,
    gross_weight_g: int,
    marks: list[str],
    reprint: bool,
) -> str:
    """Ярлык ёмкости: направление, вес брутто, вид вложения, отметки, ШИ (BR-015).

    ШИ в <title>: браузер предлагает его как имя файла при «Сохранить как PDF»
    (issue #12 — печать с автоподстановкой имени файла).
    """
    marks_html = ", ".join(escape(m) for m in marks)
    body = f"""
    <h1>{escape(LABEL_TITLE)}</h1>
    <p class="subtitle">{escape(SYNTHETIC_NOTICE)}</p>
    <div class="barcode">{escape(container_barcode or "—")}</div>
    <table>
      <tr><th>Направление</th><td>{escape(direction or DIRECTION_ABSENT)}</td></tr>
      <tr><th>Вид вложения</th><td>{escape(content_kind or category or "—")}</td></tr>
      <tr><th>Вид ёмкости</th><td>{escape(kind)}</td></tr>
      <tr><th>Вес брутто, г</th><td>{gross_weight_g}</td></tr>
      <tr><th>Отметки</th><td>{marks_html}</td></tr>
    </table>
"""
    title = f"{LABEL_TITLE} {container_barcode}" if container_barcode else LABEL_TITLE
    return _page(title, body, watermark=reprint)


def render_f16_html(
    *,
    group_barcode: str | None,
    direction: str | None,
    items: list[tuple[str, str, int]],
    reprint: bool = False,
) -> str:
    """Накладная ф.16 на группу РПО (BR-004): перечень открытых РПО группы.

    В отличие от ф.23а содержит конкретные отправления: водитель принимает
    открытые РПО по списку с ШИ (ф.23а — только количества, BR-010).
    """
    generated = time.strftime("%d.%m.%Y %H:%M")
    rows = "".join(
        f"<tr><td>{escape(barcode)}</td><td>{escape(kind)}</td><td>{weight}</td></tr>"
        for barcode, kind, weight in items
    ) or "<tr><td colspan='3'>нет</td></tr>"
    total_weight = sum(w for _, _, w in items)
    body = f"""
    <h1>{escape(F16_TITLE)}</h1>
    <p class="subtitle">Направление: {escape(direction or DIRECTION_ABSENT)} · {escape(generated)} · {escape(SYNTHETIC_NOTICE)}</p>
    <div class="barcode">{escape(group_barcode or "—")}</div>
    <table>
      <tr><th>ШИ отправления</th><th>Вид</th><th>Масса, г</th></tr>
      {rows}
      <tr><th colspan='2'><b>Всего отправлений: {len(items)}</b></th><th>{total_weight}</th></tr>
    </table>
"""
    # ШИ группы в <title> — имя файла при «Сохранить как PDF» (issue #12)
    title = f"{F16_TITLE} {group_barcode}" if group_barcode else F16_TITLE
    return _page(title, body, watermark=reprint)


def render_invoice_html(
    *,
    container_rows: list[tuple[str, int]],
    shipment_rows: list[tuple[str, int]],
    directions: tuple[str, ...] = (),
    reprint: bool = False,
) -> str:
    """Накладная ф.23а — только количества по видам ёмкостей и отправлений (BR-010).

    Штриховые идентификаторы в накладную не включаются: водитель принимает
    почту по счёту (BR-010).
    """
    generated = time.strftime("%d.%m.%Y %H:%M")

    def _rows(rows: list[tuple[str, int]]) -> str:
        if not rows:
            return "<tr><td colspan='2'>нет</td></tr>"
        return "".join(f"<tr><td>{escape(kind)}</td><td>{qty}</td></tr>" for kind, qty in rows)

    total_containers = sum(q for _, q in container_rows)
    total_shipments = sum(q for _, q in shipment_rows)
    # Дата в <title> — имя файла при «Сохранить как PDF» (issue #12)
    title = f"{INVOICE_TITLE} {time.strftime('%d.%m.%Y')}"
    body = f"""
    <h1>{escape(INVOICE_TITLE)}</h1>
    <p>Направления: {escape(", ".join(directions) or DIRECTION_ABSENT)}</p>
    <p class="subtitle">{escape(INVOICE_NO_DIRECTIONS_TITLE)} · сформирована {escape(generated)} · {escape(SYNTHETIC_NOTICE)}</p>
    <table>
      <tr><th>Ёмкости по видам</th><th>Количество</th></tr>
      {_rows(container_rows)}
      <tr><th><b>Всего ёмкостей</b></th><th>{total_containers}</th></tr>
    </table>
    <table>
      <tr><th>Отправления по видам</th><th>Количество</th></tr>
      {_rows(shipment_rows)}
      <tr><th><b>Всего отправлений</b></th><th>{total_shipments}</th></tr>
    </table>
"""
    return _page(title, body, watermark=reprint)
