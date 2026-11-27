/** Константы валидации штриховых идентификаторов (RS-010, BR-007). */

/** Допустимые длины ШИ отправления (символов). */
export const SHIPMENT_BARCODE_LENGTHS = [13, 14] as const;
export const [S10_BARCODE_LENGTH, DOMESTIC_BARCODE_LENGTH] = SHIPMENT_BARCODE_LENGTHS;

/** Длина ШИ ёмкости или накладной (цифр). */
export const CONTAINER_BARCODE_LENGTH = 16;

const S10_LETTERS_PER_EDGE = 2;
const S10_DIGIT_COUNT = S10_BARCODE_LENGTH - 2 * S10_LETTERS_PER_EDGE;
export const DOMESTIC_BARCODE_PATTERN = new RegExp(`^[0-9]{${DOMESTIC_BARCODE_LENGTH}}$`);
export const S10_BARCODE_PATTERN = new RegExp(
  `^[A-Za-z]{${S10_LETTERS_PER_EDGE}}[0-9]{${S10_DIGIT_COUNT}}[A-Za-z]{${S10_LETTERS_PER_EDGE}}$`,
);

/** Паттерн ШИ ёмкости/накладной (ровно CONTAINER_BARCODE_LENGTH цифр). */
export const CONTAINER_BARCODE_PATTERN = new RegExp(`^\\d{${CONTAINER_BARCODE_LENGTH}}$`);

/** HTTP-статус «не найдено». */
export const HTTP_STATUS_NOT_FOUND = 404;

export const SHIPMENT_SEARCH_FOCUS_KEY = "F8";
export const SHIPMENT_DRAFT_WEIGHT_PATTERN = /^(?:\d+|\d{1,3}(?:[ \u00a0\u202f]\d{3})+)$/;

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
