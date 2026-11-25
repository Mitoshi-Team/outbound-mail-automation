import { useRef, type FormEvent } from "react";

import { Button } from "./Button";
import { Input } from "./Input";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  placeholder: string;
  isLoading?: boolean;
  disabled?: boolean;
  invalid?: boolean;
  onClear?: () => void;
};

/** Глобальный вход оператора: сканер передаёт ШИ как текст, ручной ввод — равнозначен. */
export function SearchBar({ value, onChange, onSubmit, placeholder, isLoading = false, disabled = false, invalid = false, onClear }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (disabled) return;
    onSubmit();
    // Выделяем текст после скана/ввода, чтобы следующий скан сразу перезаписал поле
    inputRef.current?.select();
  };

  const handleClear = () => {
    onClear?.();
    inputRef.current?.focus();
  };

  return (
    <form className="ui-search-bar" onSubmit={submit}>
      <Input
        ref={inputRef}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
        aria-invalid={invalid}
        aria-describedby={invalid ? "scan-error" : undefined}
        readOnly={disabled}
        autoComplete="off"
        spellCheck={false}
        autoFocus
      />
      <Button type="submit" disabled={disabled || isLoading}>
        {isLoading ? "Поиск…" : "Проверить"}
      </Button>
      {onClear && value.trim().length > 0 && (
        <Button type="button" variant="secondary" onClick={handleClear} disabled={disabled}>
          Очистить
        </Button>
      )}
    </form>
  );
}
