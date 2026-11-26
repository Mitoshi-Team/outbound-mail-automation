/** Константы валидации штриховых идентификаторов (RS-010, BR-007). */

/** Допустимые длины ШИ отправления (символов). */
export const SHIPMENT_BARCODE_LENGTHS = [11, 14] as const;

/** Длина ШИ ёмкости или накладной (цифр). */
export const CONTAINER_BARCODE_LENGTH = 16;

/** Допустимые символы в ШИ отправления (латиница и цифры). */
export const SHIPMENT_BARCODE_PATTERN = /^[A-Za-z0-9]+$/;

/** Паттерн ШИ ёмкости/накладной (ровно CONTAINER_BARCODE_LENGTH цифр). */
export const CONTAINER_BARCODE_PATTERN = new RegExp(`^\\d{${CONTAINER_BARCODE_LENGTH}}$`);

/** HTTP-статус «не найдено». */
export const HTTP_STATUS_NOT_FOUND = 404;

// Конфигурационные константы домена (RS-010): статусы ёмкости из контракта API.
// Значения — как в бэкенде (app/models.py: open / closed), меняются только вместе с контрактом.
export const CONTAINER_STATUS = {
  OPEN: "open",
  CLOSED: "closed",
} as const;

// Виртуальная ёмкость для негабарита (BR-004): значение — как в бэкенде
// (app/reference.py: RPO_GROUP_KIND), меняется только вместе с контрактом.
export const CONTAINER_KIND_RPO_GROUP = "группа РПО";

// Обязательные реквизиты закрытия ёмкости (спека containers, «Реквизиты
// ёмкости»): правило — как в бэкенде (app/routers/containers.py:
// REQUIRED_FOR_CLOSE), меняется только вместе с контрактом.
export const REQUIRED_FOR_CLOSE = {
  content_kind: "вид вложения",
  tara_model: "модель тары",
} as const satisfies Record<string, string>;
