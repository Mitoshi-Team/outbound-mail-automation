import { useEffect, useRef, type FormEvent } from "react";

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
  focusShortcut?: string;
  submitLabel?: string;
  loadingLabel?: string;
  clearLabel?: string;
  autoFocus?: boolean;
};

/** Глобальный вход оператора: сканер передаёт ШИ как текст, ручной ввод — равнозначен. */
export function SearchBar({
  value,
  onChange,
  onSubmit,
  placeholder,
  isLoading = false,
  disabled = false,
  invalid = false,
  onClear,
  focusShortcut,
  submitLabel = "Проверить",
  loadingLabel = "Поиск…",
  clearLabel = "Очистить",
  autoFocus = true,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!focusShortcut || disabled) return;
    function focusSearch(event: KeyboardEvent) {
      if (event.defaultPrevented || event.key !== focusShortcut
        || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      inputRef.current?.focus();
      inputRef.current?.select();
    }
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, [disabled, focusShortcut]);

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
        aria-keyshortcuts={focusShortcut}
        aria-invalid={invalid}
        aria-describedby={invalid ? "scan-error" : undefined}
        readOnly={disabled}
        autoComplete="off"
        spellCheck={false}
        autoFocus={autoFocus}
      />
      <Button type="submit" disabled={disabled || isLoading}>
        {isLoading ? loadingLabel : submitLabel}
      </Button>
      {onClear && value.trim().length > 0 && (
        <Button type="button" variant="secondary" onClick={handleClear} disabled={disabled}>
          {clearLabel}
        </Button>
      )}
    </form>
  );
}
