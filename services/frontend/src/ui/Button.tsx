import type { ButtonHTMLAttributes } from "react";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger";
};

export function Button({ variant = "primary", className, ...rest }: Props) {
  return <button className={`ui-button ui-button--${variant} ${className ?? ""}`} {...rest} />;
}
