import type { ReactNode } from "react";

type Props = {
  title?: string;
  children: ReactNode;
};

export function Card({ title, children }: Props) {
  return (
    <section className="ui-card">
      {title && <h2 className="ui-card__title">{title}</h2>}
      {children}
    </section>
  );
}
