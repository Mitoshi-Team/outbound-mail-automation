// RS-009: весь пользовательский текст новых компонентов — через ключи переводов.
// Минимальный словарь без внешних зависимостей (RS-003); при появлении второго
// языка словарь выносится в ru.ts/en.ts, вызовы t(key) не меняются.

const ru = {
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
} as const;

export type I18nKey = keyof typeof ru;

export function t(key: I18nKey): string {
  return ru[key];
}
