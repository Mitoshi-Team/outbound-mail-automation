"""Отметки ёмкости — BR-009 (порядок справочника, источники в данных прототипа).

Регрессия (RT-004, найдено при проверке на стенде): вид ёмкости «мешок»
матчился подстрокой и получал отметку «Мешок М» — вид ёмкости сравнивается
точно, вид отправления — по вхождению.
"""

from app.marks import MARK_NO_MARKS, container_marks


def test_plain_bag_container_has_no_bag_m_mark() -> None:
    """Регрессия: «мешок» — не «мешок М»; отметка «Мешок М» не подставляется."""
    assert container_marks("мешок", ["Письмо"]) == [MARK_NO_MARKS]


def test_bag_m_container_gets_bag_m_mark() -> None:
    assert "Мешок М" in container_marks("мешок М", [])


def test_bag_m_shipment_gives_mark_to_any_container() -> None:
    """Отправление вида «Мешок «М»» (как в тестовой БД) даёт отметку «Мешок М»."""
    assert "Мешок М" in container_marks("ящик", ["Мешок «М»"])


def test_marks_in_reference_order() -> None:
    """BR-009: порядок отметок — из справочника, независимо от порядка вложений."""
    marks = container_marks("ящик", ["EMS РТ", "Письмо 1 класса", "Бизнес курьер"])
    assert marks == ["1-й класс", "EMS оптимальное", "РТ", "БК"]


def test_first_class_kind_variants() -> None:
    """Виды 1-го класса из тестовой БД: «1 класса», «1-го класса», «1 кл»."""
    for kind in ("Письмо 1 класса", "Посылка 1-го класса", "ВГПО 1 кл"):
        assert "1-й класс" in container_marks("ящик", [kind]), kind


def test_no_sources_means_no_marks() -> None:
    """Ни один источник не сработал — «Без отметки» (BR-009)."""
    assert container_marks("контейнер", ["Письмо", "Посылка"]) == [MARK_NO_MARKS]


def test_marks_without_sources_are_never_added() -> None:
    """Отметки без источника данных в прототипе не подставляются (см. докстринг marks.py)."""
    marks = container_marks("ящик", ["Письмо"])
    for absent in ("Правительственная", "Международная", "SRM", "Крупногабаритный", "Осторожно", "Терморежим"):
        assert absent not in marks
