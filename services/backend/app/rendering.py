"""HTML-шаблоны печатных форм: ярлык ёмкости и накладная ф.23а.

Печать — через headless-печать HTML (BR-011): бэкенд отдаёт готовый HTML,
фронт показывает его в iframe и печатает средствами браузера (PDF). Шаблоны —
простые f-строки без новых зависимостей (RS-003); все значения данных
экранируются — модель тары и направление вводит оператор (RSec: HTML-инъекция).
"""

import time

from html import escape
from typing import NamedTuple, Sequence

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
DIRECTION_ABSENT = "не указано"
# «Дата и место формирования» (бланк ярлыка, поле 6 макета ф.23а): реквизита
# ОПС формирования в модели прототипа нет — демо-значение согласовано с
# демо-направлениями (синтетика разрешена, BR-014; пометка «вымышленные» на форме)
FORMATION_PLACE = "101000 МОСКВА"


def format_label_weight_g(gross_weight_g: int) -> str:
    """Масса брутто ярлыка в формате «кг + г» официального образца: «4 кг 032 г» (BR-026)."""
    return f"{gross_weight_g // 1000} кг {gross_weight_g % 1000:03d} г"


def format_invoice_weight_g(weight_g: int) -> str:
    """Вес в накладной — кг с тремя знаками после запятой; нулевой — «пусто» (BR-026).

    Веса — целые граммы, поэтому формат точный без float. Подавательский вес
    в модели прототипа не хранится: 0 означает «вес не указан» → «пусто»
    (правило макета, reference/Накладные.txt, примечание о таблице почтовых вещей).
    """
    if weight_g <= 0:
        return "пусто"
    return f"{weight_g // 1000}.{weight_g % 1000:03d}"


class InvoiceColumn(NamedTuple):
    """Одна графа количеств ф.23а: заголовок, количество, суммарный вес (г)."""

    title: str
    count: int
    weight_g: int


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

# Официальный бланк ярлыка (reference/Ярлык_бланк.png): таблица 100×100 мм —
# категория | отметка, «Куда», Пломба № | Тара №, масса брутто, ШИ + дата и
# место формирования. @page без полей: лист = сам ярлык 100×100 мм (BR-011)
_LABEL_CSS = """
  @page { size: 100mm 100mm; margin: 0; }
  body { font-family: Arial, sans-serif; color: #000; margin: 0; }
  @media screen { body { padding: 16px; box-sizing: border-box; } }
  .label-grid { width: 100mm; height: 100mm; table-layout: fixed;
                border-collapse: collapse; margin: 0 auto; }
  .label-grid td { border: 2px solid #000; padding: 1.5mm 2mm;
                   vertical-align: top; font-size: 10pt; }
  .label-grid .hint { display: block; font-size: 7.5pt; font-style: italic; color: #333; }
  .label-grid .value { font-weight: bold; }
  .label-grid .cell-category { font-size: 12pt; font-weight: bold; letter-spacing: 1px; }
  .label-grid .cell-weight { font-size: 11pt; }
  .label-grid .cell-barcode { vertical-align: bottom; }
  /* ШИ — 16 цифр: моноширинный 10pt с интервалом 1px гарантированно входит в
     левую (55%) ячейку нижней строки и на экране, и в печать (issue #21:
     13pt/1.5px вылезали за границу ячейки) */
  .label-grid .barcode { font-family: "Courier New", monospace; font-size: 10pt;
                         letter-spacing: 1px; text-align: center; font-weight: bold;
                         border-top: 2px solid #000; border-bottom: 2px solid #000;
                         padding: 2mm 0; margin-bottom: 1mm; }
  .label-grid .cell-formed { text-align: center; font-size: 9pt; vertical-align: middle; }
  /* BR-016: повторная печать помечается водяным знаком (как на остальных формах) */
  .watermark { position: fixed; inset: 0; display: flex; align-items: center;
               justify-content: center; pointer-events: none; z-index: -1; }
  .watermark span { transform: rotate(-35deg); font-size: 14pt;
                    letter-spacing: 2px; text-transform: uppercase;
                    color: rgba(100, 116, 139, 0.16); border: 2px solid rgba(100, 116, 139, 0.16);
                    border-radius: 6px; padding: 2px 8px; white-space: nowrap; font-weight: bold; }
"""

_CSS = f"<style>{_PRINT_CSS}</style>"
_LABEL_CSS_TAG = f"<style>{_LABEL_CSS}</style>"


def _page(title: str, body: str, watermark: bool, css: str = _CSS) -> str:
    """Каркас печатной страницы; при повторной печати — водяной знак (BR-016)."""
    mark = (
        f'<div class="watermark"><span>{escape(WATERMARK_TEXT)}</span></div>'
        if watermark
        else ""
    )
    return f"<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>{escape(title)}</title>{css}</head><body>{mark}<div class='doc'>{body}</div></body></html>"


def render_label_html(
    *,
    container_barcode: str | None,
    direction: str | None,
    category: str | None,
    gross_weight_g: int,
    marks: list[str],
    seal_number: str | None,
    tara_number: str | None,
    reprint: bool,
) -> str:
    """Ярлык ёмкости по официальному бланку 100×100 мм (BR-015, BR-026, спека documents).

    Состав полей — бланк (`reference/Ярлык_бланк.png`): категория ёмкости,
    отметка, «Куда», масса брутто «кг + г», пломба/тара (опционально — BR-015),
    ШИ ёмкости, дата и место формирования. Вид вложения отдельным полем не
    выводится: категория ёмкости определена по составу (BR-024) и выражает его.
    """
    marks_html = ", ".join(escape(m) for m in marks)
    formed_at = time.strftime("%d.%m.%Yг. %H:%M:%S")
    body = f"""
    <table class="label-grid">
      <colgroup><col style="width: 55%"><col style="width: 45%"></colgroup>
      <tr>
        <td class="cell-category">{escape((category or "—").upper())}</td>
        <td>{marks_html}</td>
      </tr>
      <tr><td colspan="2"><span class="hint">Куда:</span><span class="value">{escape(direction or DIRECTION_ABSENT)}</span></td></tr>
      <tr>
        <td><span class="hint">Пломба №</span><span class="value">{escape(seal_number or "—")}</span></td>
        <td><span class="hint">Тара №</span><span class="value">{escape(tara_number or "—")}</span></td>
      </tr>
      <tr><td colspan="2" class="cell-weight"><span class="hint">Масса (брутто)</span><span class="value">{format_label_weight_g(gross_weight_g)}</span></td></tr>
      <tr>
        <td class="cell-barcode">
          <div class="barcode">{escape(container_barcode or "—")}</div>
          <span class="hint">ёмкость № (ШИ ёмкости)</span>
        </td>
        <td class="cell-formed">
          {escape(formed_at)}<br>{escape(FORMATION_PLACE)}
          <span class="hint">дата и место формирования</span>
          <span class="hint">{escape(SYNTHETIC_NOTICE)}</span>
        </td>
      </tr>
    </table>
"""
    title = f"{LABEL_TITLE} {container_barcode}" if container_barcode else LABEL_TITLE
    return _page(title, body, watermark=reprint, css=_LABEL_CSS_TAG)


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
    columns: Sequence[InvoiceColumn],
    reprint: bool = False,
) -> str:
    """Накладная ф.23а по официальному макету (reference/Накладные.txt, поля 9–20).

    Ровно 12 граф: 10 граф количеств по BR-022 + итоговые «Всего ёмкостей» и
    «Всего РПО, пересылаемых открыто». Каждая графа — количество и вес (кг с
    тремя знаками, нулевой — «пусто», BR-026). Штриховые идентификаторы и
    перечень РПО в накладную не включаются: водитель принимает почту по счёту
    (BR-010).
    """
    generated = time.strftime("%d.%m.%Y %H:%M")
    *grid, total_containers, total_open = columns
    header_cells = "".join(f"<th>{escape(c.title)}</th>" for c in grid)
    count_cells = "".join(
        f"<td>{c.count}</td>" for c in (*grid, total_containers, total_open)
    )
    weight_cells = "".join(
        f"<td>{format_invoice_weight_g(c.weight_g)}</td>"
        for c in (*grid, total_containers, total_open)
    )
    # Дата и место формирования в <title> — имя файла при «Сохранить как PDF» (issue #12)
    title = f"{INVOICE_TITLE} {time.strftime('%d.%m.%Y')}"
    body = f"""
    <h1>{escape(INVOICE_TITLE)}</h1>
    <p class="subtitle">{escape(generated)} · {escape(FORMATION_PLACE)} · {escape(SYNTHETIC_NOTICE)}</p>
    <table class="invoice-grid">
      <tr>
        <th colspan="{len(grid)}">Количество ёмкостей, всего (кг)</th>
        <th rowspan="2">{escape(total_containers.title)}</th>
        <th rowspan="2">{escape(total_open.title)}</th>
      </tr>
      <tr>{header_cells}</tr>
      <tr>{count_cells}</tr>
      <tr>{weight_cells}</tr>
    </table>
"""
    return _page(title, body, watermark=reprint)
