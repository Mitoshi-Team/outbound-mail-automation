import { useEffect, useRef, useState } from "react";

import { loadContainers } from "../containers/containerActions";
import { CONTAINER_KIND_RPO_GROUP, CONTAINER_STATUS } from "../shared/constants";
import { t } from "../shared/i18n";
import type { Container } from "../shared/types";
import { useAppStore } from "../store/useAppStore";
import { Button, Modal, StatusChip, WarningBanner } from "../ui";
import {
  dispatchShipments,
  documentTitleFromHtml,
  loadOutgoingInvoice,
  printContainerLabel,
  printF16,
  reprintContainerLabel,
  reprintF16,
} from "./documentActions";
import { applyPageTitle } from "./pageTitle";
import "./documents.css";

type Preview = { title: string; html: string; docTitle: string };

/** Цель печати: что повторять при сбое (SC-008 — документ не теряется). */
export type PrintTarget =
  | { kind: "label"; containerId: number; reprint: boolean }
  | { kind: "f16"; containerId: number; reprint: boolean }
  | { kind: "invoice" };

export type PrintError = { message: string; target: PrintTarget };

type DispatchState = {
  confirming: boolean;
  error: string | null;
  dispatchedAt: string | null;
};

type DocumentsViewProps = {
  closed: Container[];
  rpoGroups: Container[];
  candidatesCount: number;
  allDispatched: boolean;
  dispatchState: DispatchState;
  dispatching: boolean;
  refreshFailedAfterDispatch: boolean;
  preview: Preview | null;
  printError: PrintError | null;
  onPrintLabel: (containerId: number, reprint: boolean) => void;
  onPrintF16: (containerId: number, reprint: boolean) => void;
  onPrintInvoice: () => void;
  onDispatch: () => void;
  onDispatchConfirm: () => void;
  onDispatchCancel: () => void;
  onRetry: () => void;
  onClosePreview: () => void;
};

/**
 * Разметка панели документов (способность 3, change 11-labels-invoice):
 * печать ярлыков закрытых ёмкостей и накладной ф.23а, PDF-превью в Modal,
 * ошибка печати → предупреждение с кнопкой «Повторить печать» (SC-008).
 * Выделена от store-обёртки — рендерится из пропсов (тестируемость).
 */
export function DocumentsView({
  closed,
  rpoGroups,
  candidatesCount,
  allDispatched,
  dispatchState,
  dispatching,
  refreshFailedAfterDispatch,
  preview,
  printError,
  onPrintLabel,
  onPrintF16,
  onPrintInvoice,
  onDispatch,
  onDispatchConfirm,
  onDispatchCancel,
  onRetry,
  onClosePreview,
}: DocumentsViewProps) {
  const frameRef = useRef<HTMLIFrameElement>(null);

  // Имя файла при «Сохранить как PDF» (issue #21): браузер берёт его из титула
  // страницы, а не iframe — пока превью открыто, титул вкладки = титул формы
  // (ШИ/дата из <title> HTML бэкенда), при закрытии — восстановление
  useEffect(() => {
    if (!preview?.docTitle) return undefined;
    return applyPageTitle(document, preview.docTitle);
  }, [preview]);

  const printPreview = () => {
    // PDF-превью (BR-011): печать iframe средствами браузера («Сохранить как PDF»)
    frameRef.current?.contentWindow?.print();
  };

  return (
    <section aria-labelledby="documents-title" className="documents-panel">
      <div className="panel-heading">
        <h2 id="documents-title">{t("documents.panelTitle")}</h2>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {allDispatched && <StatusChip status={t("documents.dispatched")} />}
          {candidatesCount > 0 && !allDispatched && !dispatchState.confirming && (
            <Button type="button" onClick={onDispatch} disabled={dispatching}>
              {t("documents.dispatch")}
            </Button>
          )}
          <Button type="button" onClick={onPrintInvoice}>
            {t("documents.printInvoice")}
          </Button>
        </div>
      </div>

      {dispatchState.confirming && (
        <WarningBanner tone="warning">
          <div>{t("documents.dispatchConfirmText")}</div>
            <div className="ui-modal__footer">
              <Button type="button" onClick={onDispatchConfirm} disabled={dispatching}>
                {t("documents.dispatchConfirm")}
              </Button>
              <Button type="button" variant="secondary" onClick={onDispatchCancel} disabled={dispatching}>
                {t("documents.dispatchCancel")}
              </Button>
            </div>
        </WarningBanner>
      )}

      {dispatchState.error && (
        <WarningBanner tone="error">
          <div>
            {t("documents.dispatchErrorPrefix")}: {dispatchState.error}
          </div>
        </WarningBanner>
      )}
      {refreshFailedAfterDispatch && !dispatchState.error && (
        <WarningBanner tone="warning">
          <div>
            {t("documents.dispatchSuccess")}: список не обновился — нажмите «Накладная ф.23а» или обновите страницу, чтобы увидеть статус «Отправлено».
          </div>
        </WarningBanner>
      )}

      {printError && (
        <WarningBanner tone="error">
          <div>
            {printError.target.kind === "invoice"
              ? t("documents.invoiceLoadErrorPrefix")
              : t("documents.printErrorPrefix")}
            : {printError.message}
          </div>
          <div>
            <Button type="button" onClick={onRetry}>
              {t("documents.retryPrint")}
            </Button>
          </div>
        </WarningBanner>
      )}

      {rpoGroups.length > 0 && (
        <section aria-label={t("documents.f16GroupTitle")}>
          <h3>{t("documents.f16GroupTitle")}</h3>
          <div className="documents-grid">
            {rpoGroups.map((g) => (
              <div className="document-card" key={g.id}>
                <div className="document-card__title">
                  №{g.id} · {g.container_kind}
                </div>
                <div className="document-card__note">{g.direction ?? t("dispatch.required")}</div>
                <div className="document-card__actions">
                  <StatusChip
                    status={
                      g.status === CONTAINER_STATUS.DISPATCHED
                        ? t("documents.dispatched")
                        : t("documents.f16OpenRpo")
                    }
                  />
                  <Button type="button" disabled={!g.direction || !g.destination_index || !g.delivery_method} onClick={() => onPrintF16(g.id, false)}>
                    {t("documents.printF16")}
                  </Button>
                  <Button type="button" variant="secondary" disabled={!g.direction || !g.destination_index || !g.delivery_method} onClick={() => onPrintF16(g.id, true)}>
                    {t("documents.reprintF16")}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {closed.length === 0 ? (
        <p>{t("documents.empty")}</p>
      ) : (
        <div className="documents-grid">
          {closed.map((c) => (
            <div className="document-card" key={c.id}>
              <div className="document-card__title">
                №{c.id} · {c.container_kind}
              </div>
              <div className="document-card__note">
                {c.direction ?? t("documents.noDirection")}
              </div>
              <div className="document-card__actions">
                <StatusChip
                  status={
                    c.status === CONTAINER_STATUS.DISPATCHED
                      ? t("documents.dispatched")
                      : c.label_printed
                        ? t("documents.labelPrinted")
                        : t("documents.labelNotPrinted")
                  }
                />
                <Button type="button" onClick={() => onPrintLabel(c.id, c.label_printed)}>
                  {c.label_printed ? t("documents.reprintLabel") : t("documents.printLabel")}
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}

      <Modal
        open={preview !== null}
        title={preview?.docTitle || preview?.title || ""}
        onClose={onClosePreview}
      >
        <div className="ui-doc-preview">
          <iframe
            ref={frameRef}
            title={preview?.title ?? ""}
            className="ui-doc-preview__frame"
            srcDoc={preview?.html ?? ""}
          />
        </div>
        <div className="ui-modal__footer">
          <Button type="button" onClick={printPreview}>
            {t("documents.print")}
          </Button>
          <Button type="button" variant="secondary" onClick={onClosePreview}>
            {t("documents.closePreview")}
          </Button>
        </div>
      </Modal>
    </section>
  );
}

/**
 * Store-обёртка панели: ёмкости — из store (данные способности 2), состояние
 * печати — локальное; действия документа — из documentActions (контракт API).
 */
export function DocumentsPanel() {
  const containers = useAppStore((s) => s.containers);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [printError, setPrintError] = useState<PrintError | null>(null);
  const [dispatchState, setDispatchState] = useState<DispatchState>({
    confirming: false,
    error: null,
    dispatchedAt: null,
  });
  const [refreshFailedAfterDispatch, setRefreshFailedAfterDispatch] = useState(false);

  // Вывезенные ёмкости остаются в списке: их статус меняется, но документы
  // доступны для повторной печати (tasks.md #31).
  const closed = containers.filter(
    (c) =>
      (c.status === CONTAINER_STATUS.CLOSED || c.status === CONTAINER_STATUS.DISPATCHED) &&
      c.container_kind !== CONTAINER_KIND_RPO_GROUP,
  );
  // Группа РПО уезжает открытой (BR-004) — ф.16 доступна и без закрытия
  const rpoGroups = containers.filter((c) => c.container_kind === CONTAINER_KIND_RPO_GROUP);
  // Набор кандидатов на вывоз — тот же, что у ф.23а (BR-029): напечатанный
  // ярлык или группа РПО. Оба действия видят одинаковый состав (RS-002).
  const candidates = containers.filter(
    (c) => c.label_printed || c.container_kind === CONTAINER_KIND_RPO_GROUP,
  );
  // Ревью krangras #31 (RS-020): успех вывоза определяем по ответу POST.
  // Даже если GET после POST упал, «Передать водителю» больше не показываем;
  // после успешного обновления списка кнопка не вернётся для вывезенных кандидатов.
  const allDispatched =
    candidates.length > 0 &&
    (refreshFailedAfterDispatch || candidates.every((c) => c.status === CONTAINER_STATUS.DISPATCHED));

  const printLabel = async (containerId: number, reprint: boolean) => {
    const result = reprint
      ? await reprintContainerLabel(containerId)
      : await printContainerLabel(containerId);
    if (result.ok) {
      setPrintError(null);
      setPreview({
        title: t("documents.labelPreviewTitle"),
        html: result.html,
        docTitle: documentTitleFromHtml(result.html),
      });
      if (!reprint) {
        // Флаг «ярлык напечатан» — в контейнерах: кнопка сменится на «Повторная печать».
        // loadContainers — действие-синхронизатор store ёмкостей (контракт через store)
        await loadContainers();
      }
      return;
    }
    setPrintError({ message: result.error, target: { kind: "label", containerId, reprint } });
  };

  const printF16Doc = async (containerId: number, reprint: boolean) => {
    const result = reprint ? await reprintF16(containerId) : await printF16(containerId);
    if (result.ok) {
      setPrintError(null);
      setPreview({
        title: t("documents.f16PreviewTitle"),
        html: result.html,
        docTitle: documentTitleFromHtml(result.html),
      });
      return;
    }
    setPrintError({ message: result.error, target: { kind: "f16", containerId, reprint } });
  };

  const printInvoice = async () => {
    const result = await loadOutgoingInvoice();
    if (result.ok) {
      setPrintError(null);
      setPreview({
        title: t("documents.invoicePreviewTitle"),
        html: result.html,
        docTitle: documentTitleFromHtml(result.html),
      });
      return;
    }
    setPrintError({ message: result.error, target: { kind: "invoice" } });
  };

  const retryPrint = () => {
    // SC-008: повторяет ровно последнюю неудачную попытку
    if (!printError) return;
    const target = printError.target;
    if (target.kind === "invoice") void printInvoice();
    else if (target.kind === "f16") void printF16Doc(target.containerId, target.reprint);
    else void printLabel(target.containerId, target.reprint);
  };

  const [dispatching, setDispatching] = useState(false);
  const confirmDispatch = async () => {
    if (dispatching) return;
    setDispatching(true);
    setRefreshFailedAfterDispatch(false);
    try {
      const result = await dispatchShipments();
      if (!result.ok) {
        setDispatchState({ confirming: false, error: result.error, dispatchedAt: null });
        return;
      }
      // RS-020: успех вывоза — по ответу POST. Ошибка обновления списка отдельна.
      setDispatchState({ confirming: false, error: null, dispatchedAt: result.dispatchedAt });
      await loadContainers();
      // После успешного обновления флаг сброшен (dispatchState.dispatchedAt остаётся
      // для баннера успеха до следующего действия; кнопка видимость — по данным списка).
      setRefreshFailedAfterDispatch(false);
    } catch {
      // loadContainers уже выставил containerWarning в store; фиксируем состояние для UI.
      setRefreshFailedAfterDispatch(true);
    } finally {
      setDispatching(false);
    }
  };

  return (
    <DocumentsView
      closed={closed}
      rpoGroups={rpoGroups}
      candidatesCount={candidates.length}
      allDispatched={allDispatched}
      dispatchState={dispatchState}
      dispatching={dispatching}
      refreshFailedAfterDispatch={refreshFailedAfterDispatch}
      preview={preview}
      printError={printError}
      onPrintLabel={(id, reprint) => void printLabel(id, reprint)}
      onPrintF16={(id, reprint) => void printF16Doc(id, reprint)}
      onPrintInvoice={() => void printInvoice()}
      onDispatch={() => setDispatchState((s) => ({ ...s, confirming: true, error: null }))}
      onDispatchConfirm={() => void confirmDispatch()}
      onDispatchCancel={() => setDispatchState((s) => ({ ...s, confirming: false }))}
      onRetry={retryPrint}
      onClosePreview={() => setPreview(null)}
    />
  );
}
