// RS-009: весь пользовательский текст новых компонентов — через ключи переводов.
// Минимальный словарь без внешних зависимостей (RS-003); при появлении второго
// языка словарь выносится в ru.ts/en.ts, вызовы t(key) не меняются.

const ru = {
  // UI-kit
  "ui.modal.close": "Закрыть",

  // Маршрут оператора и стык фронт↔бэк (issue #12)
  "shell.stepsNav": "Маршрут оператора",
  "shell.step.registration": "Шаг 1. Регистрация и проверка",
  "shell.step.containers": "Шаг 2. Ёмкости и вложение",
  "shell.step.documents": "Шаг 3. Документы и вывоз",
  "shell.step.recommended": "текущий шаг",
  "shell.health.down": "Сервис недоступен — проверьте соединение и повторите",
  "shell.health.db": "Сервис отвечает, но база данных ещё не готова",
  "shell.health.retry": "Повторить проверку",
  "shell.errorBoundary": "Ошибка интерфейса — работа остановлена",
  "shell.errorBoundary.retry": "Продолжить работу",
  "shell.syntheticNotice": "Данные вымышленные.",

  "registration.label.title": "Этикетка отправления",
  "registration.label.scan": "Считать этикетку отправления",
  "registration.notFound": "не найдено",
  "registration.barcode.empty": "Введите штриховой идентификатор отправления",
  "registration.barcode.formats": "{domestic} цифр для внутреннего отправления или {s10} символов S10 (например, RR123456785RU)",
  "registration.barcode.container": "Введён ШИ ёмкости или накладной ({length} цифр). Ожидается ШИ отправления: {formats}.",
  "registration.barcode.invalid": "Неверный формат ШИ отправления: {formats}.",
  "registration.retryScan": "Проверьте номер на этикетке и повторите скан.",
  "registration.manual.open": "Ввести данные вручную",
  "registration.manual.close": "Закрыть и сбросить черновик",
  "registration.manual.title": "Ручной ввод данных отправления",
  "registration.manual.temporary": "Черновик сбрасывается при закрытии формы, изменении ШИ, новом поиске или обновлении страницы. Он не попадёт в ёмкость.",
  "registration.manual.scanHint": "Перед повторным сканом вернитесь в строку поиска ШИ клавишей {key}.",
  "registration.manual.barcode": "ШИ отправления",
  "registration.manual.mailKind": "Вид отправления",
  "registration.manual.weightG": "Вес, г",
  "registration.manual.category": "Категория",
  "registration.manual.deliveryMethod": "Способ пересылки",
  "registration.manual.origin": "Признак происхождения",
  "registration.manual.shortName": "Сокращённое наименование",
  "registration.manual.required": "Заполните поле.",
  "registration.manual.invalidWeight": "Введите целый вес больше нуля в граммах.",
  "registration.manual.save": "Сохранить черновик",
  "registration.manual.saved": "Черновик сохранён на этом экране. Отправление не зарегистрировано.",
  "registration.manual.edit": "Редактировать черновик",

  // Панель ёмкостей (способность 2)
  "containers.panelTitle": "Ёмкости исходящей почты",
  "containers.empty": "Ёмкостей пока нет — создайте первую.",
  "containers.addItem": "Вложить отправление",
  "containers.removeItem": "Вернуть из ёмкости",
  "containers.close": "Закрыть ёмкость",
  "containers.noShipment": "Сначала отсканируйте отправление",
  "containers.closed": "Ёмкость закрыта — состав менять нельзя",
  "containers.alreadyInside": "Отправление уже в этой ёмкости",
  "containers.attachedElsewhere": "Отправление уже вложено в другую ёмкость",
  "containers.attach.success": "Отправление вложено в ёмкость",
  "containers.attach.next": "Дальше: заполните реквизиты и закройте ёмкость — ярлык и накладная печатаются на шаге «Документы и вывоз».",
  "containers.invalidMaxWeight": "Лимит массы — целое число граммов (например, 10000). Проверьте ввод — ёмкость не создана.",
  "containers.itemsTable.barcode": "ШИ отправления",
  "containers.itemsTable.weight": "Вес, г",
  "containers.createTitle": "Новая ёмкость",
  "containers.create.contentKind": "Вид вложения",
  "containers.create.categoryAuto": "Категория определяется автоматически по BR-024: сразу для простого вида либо после первого вложения.",
  "containers.create.kind": "Вид ёмкости",
  "containers.create.taraModel": "Модель тары (необязательно)",
  "containers.create.maxWeight": "Лимит массы, г (по умолчанию — из справочника)",
  "containers.create.submit": "Создать ёмкость",
  "containers.overflow.suggestion": "Подходит ёмкость",
  "containers.overflow.noSuggestion": "Нет подходящей ёмкости — создайте новую.",
  "containers.loadError": "Не удалось получить ёмкости",
  "containers.create.direction": "Направление (план направлений, BR-018)",
  "containers.direction.unset": "— не указано —",
  "containers.create.open": "Новая ёмкость",
  "containers.create.cancel": "Отмена",
  "containers.category.pending": "авто при первом вложении",
  "containers.category.auto": "— авто по BR-024 —",
  "containers.compatibility.forbiddenContent": "В ёмкость «{kind}» вложения запрещены (BR-005)",
  "containers.compatibility.meshokKind": "В мешок М можно вложить только отправление вида «Мешок М» (BR-006)",
  "containers.compatibility.meshokFull": "Мешок М уже содержит одно отправление — второе запрещено (BR-006)",
  "containers.compatibility.emsOnly": "В ёмкость EMS вкладываются только отправления EMS (BR-005)",

  // Реквизиты ёмкости (change #10)
  "containers.details.title": "Реквизиты ёмкости",
  "containers.details.action": "Реквизиты",
  "containers.details.contentKind": "Вид вложения",
  "containers.details.category": "Категория",
  "containers.details.kind": "Вид ёмкости",
  "containers.details.taraModel": "Модель тары",
  "containers.details.taraNumber": "Номер тары (если имеется)",
  "containers.details.sealNumber": "Номер пломбы (если имеется)",
  "containers.details.taraWeight": "Масса тары, г",
  "containers.details.save": "Сохранить реквизиты",
  "containers.details.readOnly": "просмотр — ёмкость закрыта",
  "containers.details.incomplete": "Закрытие заблокировано — заполните обязательные реквизиты",
  "containers.details.invalidTaraWeight": "Масса тары — целое число граммов (например, 500). Проверьте ввод — реквизиты не сохранены.",
  // Issue #23: смена параметров непустой ёмкости очищает вложения
  "containers.details.clearItems":
    "Смена параметров исключит все вложения из ёмкости: {count} шт., {weight} г. После подтверждения состав и вес обнулятся, ярлык потребует повторной печати.",
  "containers.details.clearItemsLimit":
    "Новый лимит массы ({limit} г) меньше текущего веса вложений ({weight} г).",
  "containers.details.clearItemsConfirm": "Сменить",
  "containers.details.clearItemsCancel": "Отменить",

  // Негабарит → группа РПО (BR-004, SC-010)
  "containers.rpo.notice": "Отправление не помещается ни в одну ёмкость — сгруппируйте его в группу РПО.",
  "containers.rpo.action": "В группу РПО",

  // Карточка отправления
  "shipments.oversizeBadge": "Негабарит: не помещается в стандартную тару — направьте в группу РПО (BR-004)",

  // Панель документов (способность 3)
  "documents.panelTitle": "Документы и вывоз",
  "documents.empty": "Закрытых ёмкостей нет — печать ярлыков доступна после закрытия ёмкости.",
  "documents.printLabel": "Печать ярлыка",
  "documents.reprintLabel": "Повторная печать ярлыка",
  "documents.labelPrinted": "ярлык напечатан",
  "documents.labelNotPrinted": "ярлык не напечатан",
  "documents.noDirection": "направление не указано",
  "documents.printInvoice": "Накладная ф.23а (вся исходящая почта)",
  "documents.labelPreviewTitle": "Ярлык ёмкости — PDF-превью",
  "documents.invoicePreviewTitle": "Накладная ф.23а — PDF-превью",
  "documents.print": "Печать (PDF)",
  "documents.closePreview": "Закрыть",
  "documents.retryPrint": "Повторить печать",
  "documents.printErrorPrefix": "Печать не выполнена",
  "documents.invoiceLoadErrorPrefix": "Не удалось сформировать накладную",
  "documents.f16GroupTitle": "Группы РПО (открыто идущие РПО)",
  "documents.f16OpenRpo": "открыто идущие РПО",
  "documents.printF16": "Печать ф.16",
  "documents.reprintF16": "Повторная печать ф.16",
  "documents.f16PreviewTitle": "Накладная ф.16 — PDF-превью",
} as const;

export type I18nKey = keyof typeof ru;

export function t(key: I18nKey): string {
  return ru[key];
}
