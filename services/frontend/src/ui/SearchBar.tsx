import type { FormEvent } from "react";

import { Button } from "./Button";
import { Input } from "./Input";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  placeholder: string;
};

/** Глобальный вход оператора: сканер передаёт ШИ как текст, ручной ввод — равнозначен. */
export function SearchBar({ value, onChange, onSubmit, placeholder }: Props) {
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit();
  };

  return (
    <form className="ui-search-bar" onSubmit={submit}>
      <Input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        autoFocus
      />
      <Button type="submit">Проверить</Button>
    </form>
  );
}
