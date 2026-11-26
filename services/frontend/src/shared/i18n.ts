// RS-009: весь пользовательский текст новых компонентов — через ключи переводов.
// Минимальный словарь без внешних зависимостей (RS-003); при появлении второго
// языка словарь выносится в ru.ts/en.ts, вызовы t(key) не меняются.

const ru = {
  "registration.notFound": "не найдено",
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
  "containers.close": "Закрыть ёмкость",
  "containers.noShipment": "Сначала отсканируйте отправление",
  "containers.closed": "Ёмкость закрыта — состав менять нельзя",
  "containers.alreadyInside": "Отправление уже в этой ёмкости",
  "containers.invalidMaxWeight": "Лимит массы — целое число граммов (например, 10000). Проверьте ввод — ёмкость не создана.",
  "containers.itemsTable.barcode": "ШИ отправления",
  "containers.itemsTable.weight": "Вес, г",
  "containers.createTitle": "Новая ёмкость",
  "containers.create.category": "Категория",
  "containers.create.kind": "Вид ёмкости",
  "containers.create.taraModel": "Модель тары (необязательно)",
  "containers.create.maxWeight": "Лимит массы, г (по умолчанию — из справочника)",
  "containers.create.submit": "Создать ёмкость",
  "containers.overflow.suggestion": "Подходит ёмкость",
  "containers.overflow.noSuggestion": "Нет подходящей ёмкости — создайте новую.",
  "containers.loadError": "Не удалось получить ёмкости",
  "containers.create.direction": "Направление (план направлений, BR-018)",
  "containers.direction.unset": "— не указано —",

  // Панель документов (способность 3)
  "documents.panelTitle": "Документы и вывоз",
  "documents.empty": "Закрытых ёмкостей нет — печать ярлыков доступна после закрытия ёмкости.",
  "documents.printLabel": "Печать ярлыка",
  "documents.reprintLabel": "Повторная печать ярлыка",
  "documents.noDirection": "направление не указано",
  "documents.printInvoice": "Накладная ф.23а (вся исходящая почта)",
  "documents.labelPreviewTitle": "Ярлык ёмкости — PDF-превью",
  "documents.invoicePreviewTitle": "Накладная ф.23а — PDF-превью",
  "documents.print": "Печать (PDF)",
  "documents.closePreview": "Закрыть",
  "documents.retryPrint": "Повторить печать",
  "documents.printErrorPrefix": "Печать не выполнена",
  "documents.invoiceLoadErrorPrefix": "Не удалось сформировать накладную",
} as const;

export type I18nKey = keyof typeof ru;

export function t(key: I18nKey): string {
  return ru[key];
}
