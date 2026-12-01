// Нормализация лимита массы из формы создания ёмкости (RS-011):
// «10 000» (разрядность с пробелами) — валидно и становится 10000;
// пустое поле — «справочный лимит по виду тары»: max_weight_g не шлём,
// бэкенд подставит значение из KIND_MAX_WEIGHT_G (BR-003, см. kindLimits.ts);
// любой другой мусор — ошибка ДО запроса, иначе NaN молча превращался бы
// в ёмкость без лимита (замечание ревью PR #13).

export type WeightLimitParse =
  | { ok: true; value: number | null } // value=null — поле пустое, лимит подставит бэкенд
  | { ok: false };

export function parseWeightLimitG(raw: string): WeightLimitParse {
  // \s в JS покрывает и неразрывный пробел (U+00A0) — перечислять его не нужно
  const normalized = raw.replace(/\s/g, "");
  if (normalized === "") return { ok: true, value: null };
  if (!/^\d+$/.test(normalized)) return { ok: false };
  const value = Number(normalized);
  return value > 0 ? { ok: true, value } : { ok: false };
}
