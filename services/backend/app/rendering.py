"""HTML-шаблоны печатных форм: ярлык ёмкости и накладная ф.23а.

Печать — через headless-печать HTML (BR-011): бэкенд отдаёт готовый HTML,
фронт показывает его в iframe и печатает средствами браузера (PDF). Шаблоны —
простые f-строки без новых зависимостей (RS-003); все значения данных
экранируются — модель тары и направление вводит оператор (RSec: HTML-инъекция).
"""

import io
import time

from datetime import datetime
from html import escape
from typing import NamedTuple, Sequence

import barcode
from barcode.writer import SVGWriter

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


def linear_barcode_svg(value: str) -> str:
    """Линейный штрихкод Code 128 в SVG — считывается сканером, а не только цифрами.

    Зависимость python-barcode (RSec-006): MIT, pure Python, SVG-райтер без
    тяжёлых зависимостей (RS-003). Модуль 0.32 мм — Code 128 от 16-значного ШИ
    (~121 модулей) даёт ~40 мм и входит в ячейку бланка с тихой зоной.
    """
    buffer = io.BytesIO()
    barcode.get("code128", value, writer=SVGWriter()).write(
        buffer,
        options={
            "module_width": 0.32,
            "module_height": 12,
            "write_text": False,  # цифры рисуем своим стилем под штрихкодом
            "quiet_zone": 2,
        },
    )
    return buffer.getvalue().decode()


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
  /* Печатная область A4/Letter при полях @page 12мм узкая: 12 граф ф.23а
     помещаются только фиксированной раскладкой с переносом заголовков.
     Ревью PR #29 P1: автоширина таблицы выталкивала итоговые графы за лист */
  .doc .invoice-grid { table-layout: fixed; width: 100%; }
  .doc .invoice-grid th, .doc .invoice-grid td { padding: 2px 3px; font-size: 9px;
                                                   overflow-wrap: anywhere; text-align: center; }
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
  /* Линейный штрихкод Code 128 (SVG) + цифры ШИ под ним — как на образце
     (reference/Ярлык_образец.png); размеры штрихкода даёт сам SVG */
  .label-grid .barcode-svg svg { display: block; margin: 0 auto; }
  .label-grid .barcode-text { font-family: "Courier New", monospace; font-size: 9pt;
                              text-align: center; font-weight: bold; margin-top: 1mm; }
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
    formed_at: datetime | None,
    reprint: bool,
) -> str:
    """Ярлык ёмкости по официальному бланку 100×100 мм (BR-015, BR-026, спека documents).

    Состав полей — бланк (`reference/Ярлык_бланк.png`): категория ёмкости,
    отметка, «Куда», масса брутто «кг + г», пломба/тара (опционально — BR-015),
    линейный штрихкод + ШИ ёмкости, дата и место формирования. Дата фиксируется
    первой печатью в БД — перепечатка её не меняет (ревью PR #29, P2). Вид
    вложения отдельным полем не выводится: категория ёмкости определена по
    составу (BR-024) и выражает его.
    """
    marks_html = ", ".join(escape(m) for m in marks)
    # Дата формирования — из БД; fallback на текущее время для ёмкостей до миграции
    formed_text = (
        formed_at.strftime("%d.%m.%Yг. %H:%M:%S")
        if formed_at is not None
        else time.strftime("%d.%m.%Yг. %H:%M:%S")
    )
    barcode_html = (
        f'<div class="barcode-svg">{linear_barcode_svg(container_barcode)}</div>'
        if container_barcode
        else ""
    )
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
          {barcode_html}
          <div class="barcode-text">{escape(container_barcode or "—")}</div>
          <span class="hint">ёмкость № (ШИ ёмкости)</span>
        </td>
        <td class="cell-formed">
          {escape(formed_text)}<br>{escape(FORMATION_PLACE)}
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
    formed_at: datetime | None = None,
    reprint: bool = False,
) -> str:
    """Накладная ф.16 на группу РПО (BR-004): перечень открытых РПО группы.

    В отличие от ф.23а содержит конкретные отправления: водитель принимает
    открытые РПО по списку с ШИ (ф.23а — только количества, BR-010). Дата берётся
    из первичной печати; fallback нужен только для записей до миграции (RS-021).
    """
    generated = (
        formed_at.strftime("%d.%m.%Y %H:%M")
        if formed_at is not None
        else time.strftime("%d.%m.%Y %H:%M")
    )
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
    trip_destination: str,
    formed_at: datetime | None = None,
    invoice_number: str | None = None,
    reprint: bool = False,
) -> str:
    """Накладная ф.23а по официальному макету (reference/Накладные.txt, поля 7–20).

    Ровно 12 граф: 10 граф количеств по BR-022 + итоговые «Всего ёмкостей» и
    «Всего РПО, пересылаемых открыто». Каждая графа — количество и вес (кг с
    тремя знаками, нулевой — «пусто», BR-026). Штриховые идентификаторы и
    перечень РПО в накладную не включаются: водитель принимает почту по счёту
    (BR-010). Для сохранённой версии дата и номер берутся из БД (RS-018).
    """
    formed_at = formed_at or datetime.now()
    generated = formed_at.strftime("%d.%m.%Y %H:%M")
    *grid, total_containers, total_open = columns
    header_cells = "".join(f"<th>{escape(c.title)}</th>" for c in grid)
    # data-col — стабильный якорь для регрессий распределения: проверяем значение
    # конкретной графы, а не число вхождений подстроки (ревью PR #29)
    count_cells = "".join(
        f'<td data-col="{escape(c.title)}">{c.count}</td>'
        for c in (*grid, total_containers, total_open)
    )
    weight_cells = "".join(
        f'<td data-col="{escape(c.title)}">{format_invoice_weight_g(c.weight_g)}</td>'
        for c in (*grid, total_containers, total_open)
    )
    # Номер сохранённой накладной попадает в титул — имя файла при «Сохранить как PDF».
    title_suffix = invoice_number or formed_at.strftime("%d.%m.%Y")
    title = f"{INVOICE_TITLE} {title_suffix}"
    number_row = (
        f"<p><strong>Номер накладной</strong> {escape(invoice_number)}</p>"
        if invoice_number
        else ""
    )
    body = f"""
    <h1>{escape(INVOICE_TITLE)}</h1>
    {number_row}
    <p><strong>В адрес</strong> {escape(trip_destination)}</p>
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
