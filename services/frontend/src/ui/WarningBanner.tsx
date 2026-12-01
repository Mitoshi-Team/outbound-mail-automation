import type { ReactNode } from "react";

type Tone = "error" | "warning" | "info";

type Props = {
  tone?: Tone;
  children: ReactNode;
};

export function WarningBanner({ tone = "warning", children }: Props) {
  return (
    <div role="alert" className={`ui-banner ui-banner--${tone}`}>
      {children}
    </div>
  );
}
