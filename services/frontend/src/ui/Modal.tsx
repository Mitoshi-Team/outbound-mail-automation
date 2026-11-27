import type { ReactNode } from "react";

import { t } from "../shared/i18n";

type Props = {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
};

/** Крестик закрытия — справа сверху (стиль модалок, issue #12). */
export function ModalCloseIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M4 4l8 8M12 4l-8 8"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Modal({ open, title, onClose, children }: Props) {
  if (!open) return null;

  return (
    <div className="ui-modal-overlay" onClick={onClose}>
      <div
        className="ui-modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          className="ui-modal__close"
          aria-label={t("ui.modal.close")}
          onClick={onClose}
        >
          <ModalCloseIcon />
        </button>
        <h2 className="ui-card__title">{title}</h2>
        {children}
      </div>
    </div>
  );
}
