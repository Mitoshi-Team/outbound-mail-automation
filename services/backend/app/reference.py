"""Справочники тары, матрица вложений и категории ёмкостей.

Источник значений — ``reference/Дополнительные_справочники.txt`` и
``llm-wiki/business-rules.md`` (BR-003…BR-006, BR-024). Правила собраны здесь,
чтобы роутеры и тесты использовали один справочник (RS-002, RS-010).
"""

from collections.abc import Iterable
from typing import Protocol

# BR-003: максимальная масса ёмкости по виду тары (г).
# Мешок: 10 кг консервативно (10/32 кг по видам мешка — вопрос к носителю домена,
# см. llm-wiki/decisions.md, 2026-11-26).
KIND_MAX_WEIGHT_G: dict[str, int] = {
    "мешок": 10_000,
    "мешок М": 14_500,
    "ящик": 10_000,
    "коробка": 10_000,
    "газетная пачка": 10_000,
    "контейнер": 500_000,
    "паллета": 500_000,
}

# BR-004: виртуальная ёмкость для негабарита — без лимита массы.
RPO_GROUP_KIND = "группа РПО"
RPO_GROUP_TARA_MODEL = "Без тары"
# Пустая группа ещё не имеет категории: BR-024 вычислит её по первому составу.
RPO_GROUP_CATEGORY: str | None = None

# Виды вложения ёмкости (руководство СИП п. 3.1.2) — обязательный реквизит:
# оператор выбирает значение, ручной ввод исключён (RSec-003).
CONTENT_KIND_OPTIONS: tuple[str, ...] = (
    "С рег. отправлениями",
    "Простая ёмкость",
    "С ТМЦ",
    "С порожней тарой",
    "С печатью",
    "Со счетами и ДМ",
)
REGISTERED_CONTENT_KIND = "С рег. отправлениями"
MESHOK_M_KIND = "мешок М"
MESHOK_M_MAIL_KIND = "Мешок М"

# BR-005: эти виды ёмкости не принимают вложения в текущей модели отправлений.
FORBIDDEN_CONTENT_KINDS = frozenset({"С ТМЦ", "С печатью", "С порожней тарой"})

# BR-024: категории, совместимые с формой ёмкости. Формы приводятся к
# нормализованному виду функцией _normalize_name перед сравнением.
CATEGORY_FORMS: dict[str, frozenset[str]] = {
    "заказная": frozenset(
        {"группа РПО", "контейнер", "мешок", "паллета", "ящик", "мешок М", "коробка"}
    ),
    "страховая": frozenset(
        {"группа РПО", "контейнер", "мешок", "паллета", "ящик", "коробка"}
    ),
    "EMS": frozenset(
        {"группа РПО", "контейнер", "мешок", "паллета", "ящик", "коробка"}
    ),
    "сборная": frozenset({"контейнер", "мешок", "ящик", "коробка"}),
    "простая": frozenset({"контейнер", "мешок", "паллета", "ящик", "мешок М", "коробка"}),
    "с ТМЦ": frozenset({"контейнер", "мешок", "ящик", "коробка"}),
    "с порожней тарой": frozenset({"контейнер", "мешок", "паллета", "группа ПТ"}),
    "с печатью": frozenset({"контейнер", "мешок", "паллета", "газетная пачка"}),
    "со счетами и ДМ": frozenset({"контейнер", "мешок", "паллета", "ящик", "коробка"}),
}
CATEGORY_OPTIONS = tuple(CATEGORY_FORMS)

# BR-024: для простых видов вложения категория соответствует виду на UI.
CATEGORY_BY_CONTENT_KIND = {
    "Простая ёмкость": "простая",
    "С ТМЦ": "с ТМЦ",
    "С порожней тарой": "с порожней тарой",
    "С печатью": "с печатью",
    "Со счетами и ДМ": "со счетами и ДМ",
}

EMS_MAIL_KINDS = (
    "Отправление EMS",
    "Посылка курьер EMS",
    "EMS оптимальное",
    "Бизнес курьер",
    "Бизнес курьер экспресс",
    "EMS РТ",
    "EMS Тендер",
)
FIRST_CLASS_MAIL_KINDS = (
    "Мелкий пакет",
    "Письмо 1 класса",
    "Бандероль 1 класса",
    "Бланк уведомления 1-го класса",
    "Курьер онлайн",
    "Бандероль-комплект",
    "Посылка 1 класса",
    "ВГПО 1 кл.",
    # Варианты написания, фактически присутствующие в тестовой БД заказчика.
    "Посылка 1-го класса",
    "ВГПО 1 кл",
)
INSURED_SHIPMENT_CATEGORIES = (
    "С объявленной ценностью",
    "Обыкновенное",
    "С объявленной ценностью и наложенным платежом",
    "С объявленной ценностью и обязательный платежом",
    "Комбинированное обыкновенное",
    "Комбинированное с объявленной ценностью",
    "Комбинированное с объявленной стоимостью и обязательным платежом",
)
REGISTERED_OR_SIMPLE_CATEGORIES = ("Заказное", "Простое")

# BR-004: негабарит — тяжелее лимита любой физической тары, физический максимум.
PHYSICAL_MAX_WEIGHT_G = max(KIND_MAX_WEIGHT_G.values())


def _normalize_name(value: str | None) -> str:
    """Сравнение справочных названий без различий кавычек, регистра и пробелов."""
    if value is None:
        return ""
    normalized = value.casefold().replace("«", "").replace("»", "").replace('"', "")
    return " ".join(normalized.split())


_EMS_MAIL_KINDS = frozenset(_normalize_name(kind) for kind in EMS_MAIL_KINDS)
_FIRST_CLASS_MAIL_KINDS = frozenset(
    _normalize_name(kind) for kind in FIRST_CLASS_MAIL_KINDS
)
_INSURED_CATEGORIES = frozenset(
    _normalize_name(category) for category in INSURED_SHIPMENT_CATEGORIES
)
_REGISTERED_OR_SIMPLE = frozenset(
    _normalize_name(category) for category in REGISTERED_OR_SIMPLE_CATEGORIES
)
_CATEGORY_BY_NORMALIZED = {
    _normalize_name(category): category for category in CATEGORY_OPTIONS
}
_CATEGORY_FORMS_NORMALIZED = {
    category: frozenset(_normalize_name(kind) for kind in kinds)
    for category, kinds in CATEGORY_FORMS.items()
}


class ShipmentCategoryData(Protocol):
    """Минимальный контракт отправления для чистых функций BR-005/BR-024."""

    mail_kind: str
    category: str | None


def canonical_category(value: str | None) -> str | None:
    """Каноническое написание категории либо None для неизвестного значения."""
    return _CATEGORY_BY_NORMALIZED.get(_normalize_name(value))


def is_ems_mail_kind(mail_kind: str | None) -> bool:
    return _normalize_name(mail_kind) in _EMS_MAIL_KINDS


def is_meshok_m_mail_kind(mail_kind: str | None) -> bool:
    return _normalize_name(mail_kind) == _normalize_name(MESHOK_M_MAIL_KIND)


def category_form_allowed(category: str | None, container_kind: str) -> bool:
    """Совместимость категории и формы по таблице справочника (BR-024)."""
    canonical = canonical_category(category)
    if canonical is None:
        return False
    return _normalize_name(container_kind) in _CATEGORY_FORMS_NORMALIZED[canonical]


def derive_container_category(
    content_kind: str | None,
    container_kind: str,
    shipments: Iterable[ShipmentCategoryData],
) -> str | None:
    """Первая подходящая категория BR-024: EMS → Страховая → Заказная → Сборная.

    Пустой регистрируемый состав не даёт оснований для категории (None). None в
    content_kind обрабатывается как регистрируемый состав для старых записей;
    обязательность вида вложения по-прежнему проверяется при закрытии ёмкости.
    Разряды Правительственное/Президентское в текущей модели Shipment отсутствуют,
    поэтому соответствующая ветка справочника здесь не выдумывается.
    """
    simple_category = CATEGORY_BY_CONTENT_KIND.get(content_kind or "")
    if simple_category is not None:
        return simple_category if category_form_allowed(simple_category, container_kind) else None
    if content_kind not in (None, REGISTERED_CONTENT_KIND):
        return None

    rows = list(shipments)
    if not rows:
        return None
    kinds = [_normalize_name(shipment.mail_kind) for shipment in rows]
    categories = [_normalize_name(shipment.category) for shipment in rows]

    if all(kind in _EMS_MAIL_KINDS for kind in kinds) and category_form_allowed(
        "EMS", container_kind
    ):
        return "EMS"
    if (
        any(kind in _FIRST_CLASS_MAIL_KINDS for kind in kinds)
        or all(category in _INSURED_CATEGORIES for category in categories)
    ) and category_form_allowed("страховая", container_kind):
        return "страховая"
    if all(
        category in _REGISTERED_OR_SIMPLE for category in categories
    ) and category_form_allowed("заказная", container_kind):
        return "заказная"
    if category_form_allowed("сборная", container_kind):
        return "сборная"
    return None


def composition_rejection(
    *,
    content_kind: str | None,
    container_kind: str,
    shipments: Iterable[ShipmentCategoryData],
) -> str | None:
    """Проверить весь фактический состав по BR-005/BR-006; None — запрета нет.

    Используется не только перед вложением, но и при смене реквизитов, возврате
    и закрытии: ни один путь не должен сохранять ранее допустимый, а теперь
    несовместимый состав. Ручная категория на этот результат не влияет.
    """
    rows = list(shipments)
    if not rows:
        return None
    if content_kind in FORBIDDEN_CONTENT_KINDS:
        return f"В ёмкость «{content_kind}» вложения запрещены матрицей (BR-005)"
    if _normalize_name(container_kind) == _normalize_name(MESHOK_M_KIND):
        if len(rows) != 1:
            return "Мешок М принимает ровно одно отправление вида «Мешок М» (BR-006)"
        if not is_meshok_m_mail_kind(rows[0].mail_kind):
            return "В мешок М можно вложить только отправление вида «Мешок М» (BR-006)"

    # EMS совместим только с EMS независимо от порядка и ручной категории.
    has_ems = any(is_ems_mail_kind(item.mail_kind) for item in rows)
    has_non_ems = any(not is_ems_mail_kind(item.mail_kind) for item in rows)
    if has_ems and has_non_ems:
        return "В ёмкость EMS вкладываются только отправления EMS (BR-005)"
    return None


def attachment_rejection(
    *,
    content_kind: str | None,
    container_kind: str,
    current_shipments: Iterable[ShipmentCategoryData],
    shipment: ShipmentCategoryData,
) -> str | None:
    """Явные запреты BR-005/BR-006 до изменения состава; None — запрета нет."""
    return composition_rejection(
        content_kind=content_kind,
        container_kind=container_kind,
        shipments=[*current_shipments, shipment],
    )


def is_oversize_weight_g(weight_g: int) -> bool:
    """Негабарит ли отправление: не помещается ни в одну физическую ёмкость (BR-004)."""
    return weight_g > PHYSICAL_MAX_WEIGHT_G
