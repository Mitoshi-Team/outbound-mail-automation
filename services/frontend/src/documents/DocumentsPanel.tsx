import { useEffect, useRef, useState, type ReactNode } from "react";

import { loadContainers } from "../containers/containerActions";
import { CONTAINER_KIND_RPO_GROUP, CONTAINER_STATUS, DOCUMENTS_PAGE_SIZE } from "../shared/constants";
import { t } from "../shared/i18n";
import type { Container, DocumentItem } from "../shared/types";
import { useAppStore } from "../store/useAppStore";
import { Button, Input, Modal, SearchBar, StatusChip, WarningBanner } from "../ui";
import {
  dispatchShipments,
  documentTitleFromHtml,
  printContainerLabel,
  printF16,
  printOutgoingInvoice,
  reprintContainerLabel,
  reprintF16,
  reprintOutgoingInvoice,
  searchDocuments,
  type PrintResult,
} from "./documentActions";
import { applyPageTitle } from "./pageTitle";
import "./documents.css";

type Preview = { title: string; html: string; docTitle: string };

export type DocumentFilters = {
  q: string;
  date_from: string;
  date_to: string;
  direction: string;
};

const EMPTY_FILTERS: DocumentFilters = { q: "", date_from: "", date_to: "", direction: "" };

/** Цель печати: что повторять при сбое (SC-008 — документ не теряется). */
export type PrintTarget =
  | { kind: "label"; containerId: number; reprint: boolean }
  | { kind: "f16"; containerId: number; reprint: boolean }
  | { kind: "invoice"; invoiceId: number | null };

export type PrintError = { message: string; target: PrintTarget };

type DocumentsViewProps = {
  items: DocumentItem[];
  total: number;
  offset: number;
  filters: DocumentFilters;
  isLoading: boolean;
  loadError: string | null;
  preview: Preview | null;
  printError: PrintError | null;
  dispatchControls?: ReactNode;
  onFiltersChange: (filters: DocumentFilters) => void;
  onSearch: () => void;
  onClearQuery: () => void;
  onResetFilters: () => void;
  onPageChange: (offset: number) => void;
  onOpenDocument: (item: DocumentItem) => void;
  onPrintDocument: (item: DocumentItem, reprint: boolean) => void;
  onPrintInvoice: () => void;
  onRetry: () => void;
  onClosePreview: () => void;
};

function documentTitle(item: DocumentItem): string {
  if (item.document_type === "invoice") {
    return `${t("documents.invoiceKind")} · ${item.number ?? item.invoice_id ?? "—"}`;
  }
  const kind = item.document_type === "f16"
    ? t("documents.f16Kind")
    : t("documents.labelKind");
  return `${kind} · ${item.barcode ?? item.container_id ?? "—"}`;
}

function formatDocumentDate(value: string): string {
  return new Date(value).toLocaleString("ru-RU");
}

/** Разметка поиска, карточек документов и PDF-превью (SC-006/SC-007/SC-008). */
export function DocumentsView({
  items,
  total,
  offset,
  filters,
  isLoading,
  loadError,
  preview,
  printError,
  dispatchControls,
  onFiltersChange,
  onSearch,
  onClearQuery,
  onResetFilters,
  onPageChange,
  onOpenDocument,
  onPrintDocument,
  onPrintInvoice,
  onRetry,
  onClosePreview,
}: DocumentsViewProps) {
  const frameRef = useRef<HTMLIFrameElement>(null);
  const hasFilters = Object.values(filters).some((value) => value.length > 0);
  const pageStart = items.length === 0 ? 0 : offset + 1;
  const pageEnd = offset + items.length;

  // Имя файла при «Сохранить как PDF»: титул вкладки совпадает с титулом формы.
  useEffect(() => {
    if (!preview?.docTitle) return undefined;
    return applyPageTitle(document, preview.docTitle);
  }, [preview]);

  const printPreview = () => {
    frameRef.current?.contentWindow?.print();
  };

  return (
    <section aria-labelledby="documents-title" className="documents-panel">
      <div className="panel-heading">
        <h2 id="documents-title">{t("documents.panelTitle")}</h2>
        <Button type="button" onClick={onPrintInvoice}>
          {t("documents.printInvoice")}
        </Button>
      </div>

      <div className="documents-search" aria-label={t("documents.searchTitle")}>
        <SearchBar
          value={filters.q}
          onChange={(q) => onFiltersChange({ ...filters, q })}
          onSubmit={onSearch}
          onClear={onClearQuery}
          placeholder={t("documents.searchPlaceholder")}
          submitLabel={t("documents.search")}
          loadingLabel={t("documents.searching")}
          clearLabel={t("documents.clear")}
          isLoading={isLoading}
          autoFocus={false}
        />
        <div className="documents-search__filters">
          <label>
            <span>{t("documents.dateFrom")}</span>
            <Input
              type="date"
              aria-label={t("documents.dateFrom")}
              value={filters.date_from}
              onChange={(event) => onFiltersChange({ ...filters, date_from: event.target.value })}
            />
          </label>
          <label>
            <span>{t("documents.dateTo")}</span>
            <Input
              type="date"
              aria-label={t("documents.dateTo")}
              value={filters.date_to}
              onChange={(event) => onFiltersChange({ ...filters, date_to: event.target.value })}
            />
          </label>
          <label>
            <span>{t("documents.directionFilter")}</span>
            <Input
              aria-label={t("documents.directionFilter")}
              value={filters.direction}
              onChange={(event) => onFiltersChange({ ...filters, direction: event.target.value })}
              placeholder={t("documents.directionPlaceholder")}
            />
          </label>
          {hasFilters && (
            <Button type="button" variant="secondary" onClick={onResetFilters}>
              {t("documents.resetFilters")}
            </Button>
          )}
        </div>
      </div>

      {loadError && (
        <WarningBanner tone="error">
          <div>{t("documents.loadError")}: {loadError}</div>
          <div><Button type="button" onClick={onSearch}>{t("documents.retrySearch")}</Button></div>
        </WarningBanner>
      )}

      {dispatchControls}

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

      <div className="documents-results-heading">
        <h3>{t("documents.resultsTitle")}</h3>
        {!isLoading && !loadError && <span>{t("documents.resultsCount")}: {total}</span>}
      </div>

      {isLoading ? (
        <p>{t("documents.searching")}</p>
      ) : items.length === 0 ? (
        <p>{t("documents.notFound")}</p>
      ) : (
        <div className="documents-grid">
          {items.map((item) => {
            const key = item.document_type === "invoice"
              ? `invoice-${item.invoice_id ?? item.number ?? ""}`
              : `${item.document_type}-${item.container_id ?? item.barcode ?? ""}`;
            const directionRequired = item.document_type === "f16" && !item.direction;
            const closeRequired = item.document_type === "label"
              && !item.label_printed
              && item.status !== CONTAINER_STATUS.CLOSED;
            return (
              <article className="document-card" key={key}>
                <div className="document-card__title">{documentTitle(item)}</div>
                {item.container_kind && <div className="document-card__note">{item.container_kind}</div>}
                <div className="document-card__note">
                  {item.direction ?? t("documents.noDirection")}
                </div>
                <div className="document-card__note">
                  {item.formed_at
                    ? `${t("documents.formedAt")}: ${formatDocumentDate(item.formed_at)}`
                    : t("documents.notFormed")}
                </div>
                {closeRequired && (
                  <div className="document-card__note">{t("documents.closedRequired")}</div>
                )}
                <div className="document-card__actions">
                  {item.status === CONTAINER_STATUS.DISPATCHED && (
                    <StatusChip status={t("documents.dispatched")} />
                  )}
                  {item.document_type === "label" && item.status !== CONTAINER_STATUS.DISPATCHED && (
                    <StatusChip status={item.label_printed
                      ? t("documents.labelPrinted")
                      : t("documents.labelNotPrinted")}
                    />
                  )}
                  {item.document_type === "invoice" && item.status !== CONTAINER_STATUS.DISPATCHED && (
                    <StatusChip status={t("documents.invoiceSaved")} />
                  )}
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={directionRequired}
                    onClick={() => onOpenDocument(item)}
                  >
                    {t("documents.open")}
                  </Button>
                  {item.document_type === "f16" && (
                    <Button
                      type="button"
                      disabled={directionRequired}
                      onClick={() => onPrintDocument(item, false)}
                    >
                      {t("documents.printF16")}
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant={item.document_type === "f16" ? "secondary" : "primary"}
                    disabled={directionRequired || closeRequired}
                    onClick={() => onPrintDocument(
                      item,
                      item.document_type !== "label" || item.label_printed,
                    )}
                  >
                    {item.document_type === "label"
                      ? item.label_printed
                        ? t("documents.reprintLabel")
                        : t("documents.printLabel")
                      : t("documents.reprint")}
                  </Button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {!isLoading && !loadError && total > DOCUMENTS_PAGE_SIZE && (
        <nav className="documents-pagination" aria-label={t("documents.resultsTitle")}>
          <span>
            {t("documents.pageRange")}: {pageStart}–{pageEnd} {t("documents.pageRangeOf")} {total}
          </span>
          <Button
            type="button"
            variant="secondary"
            disabled={offset === 0}
            onClick={() => onPageChange(Math.max(0, offset - DOCUMENTS_PAGE_SIZE))}
          >
            {t("documents.previousPage")}
          </Button>
          <Button
            type="button"
            variant="secondary"
            disabled={pageEnd >= total}
            onClick={() => onPageChange(offset + DOCUMENTS_PAGE_SIZE)}
          >
            {t("documents.nextPage")}
          </Button>
        </nav>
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

/** Панель работает с API документов; store — сигнал синхронизации после операций с ёмкостями. */
export function DocumentsPanel() {
  const containers = useAppStore((state) => state.containers);
  const activeModule = useAppStore((state) => state.activeModule);
  const [filters, setFilters] = useState<DocumentFilters>(EMPTY_FILTERS);
  const filtersRef = useRef(filters);
  filtersRef.current = filters;
  const submittedFiltersRef = useRef(filters);
  const [offset, setOffset] = useState(0);
  const offsetRef = useRef(offset);
  offsetRef.current = offset;
  const [items, setItems] = useState<DocumentItem[]>([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [printError, setPrintError] = useState<PrintError | null>(null);
  const searchSequence = useRef(0);

  const [confirming, setConfirming] = useState(false);
  const [dispatching, setDispatching] = useState(false);
  const dispatchPending = useRef(false);
  const [dispatchError, setDispatchError] = useState<string | null>(null);
  const [failedRefreshList, setFailedRefreshList] = useState<Container[] | null>(null);

  const canDispatch = containers.some((container) => {
    if (container.dispatched_at || container.status === CONTAINER_STATUS.DISPATCHED) return false;
    return container.container_kind === CONTAINER_KIND_RPO_GROUP
      ? [container.direction, container.destination_index, container.delivery_method]
        .every((field) => Boolean(field?.trim()))
      : container.label_printed;
  });

  async function confirmDispatch() {
    if (dispatchPending.current) return;
    dispatchPending.current = true;
    setDispatching(true);
    setDispatchError(null);
    setFailedRefreshList(null);
    try {
      const result = await dispatchShipments();
      if (!result.ok) {
        setDispatchError(result.error);
        return;
      }
      const { dispatched_at, container_ids } = result.data;
      if (dispatched_at !== null && container_ids.length > 0) {
        const ids = new Set(container_ids);
        const store = useAppStore.getState();
        store.setContainers(store.containers.map((container) => ids.has(container.id)
          ? { ...container, dispatched_at, status: CONTAINER_STATUS.DISPATCHED }
          : container));
        setItems((items) => items.map((item) => item.container_id != null && ids.has(item.container_id)
          ? { ...item, dispatched_at, status: CONTAINER_STATUS.DISPATCHED }
          : item));
      }
      if (!await loadContainers()) {
        setFailedRefreshList(useAppStore.getState().containers);
      }
    } finally {
      dispatchPending.current = false;
      setDispatching(false);
      setConfirming(false);
    }
  }

  const dispatchControls = (
    <>
      {!canDispatch && containers.some((container) => container.dispatched_at) && (
        <StatusChip status={t("documents.dispatched")} />
      )}
      {canDispatch && !confirming && (
        <Button type="button" onClick={() => setConfirming(true)}>{t("documents.dispatch")}</Button>
      )}
      {confirming && (
        <WarningBanner tone="warning">
          <div>{t("documents.dispatchConfirmText")}</div>
          <div className="ui-modal__footer">
            <Button type="button" disabled={dispatching} onClick={() => void confirmDispatch()}>
              {t("documents.dispatchConfirm")}
            </Button>
            <Button type="button" disabled={dispatching} onClick={() => setConfirming(false)}>
              {t("documents.dispatchCancel")}
            </Button>
          </div>
        </WarningBanner>
      )}
      {dispatchError && (
        <WarningBanner tone="error">{t("documents.dispatchErrorPrefix")}: {dispatchError}</WarningBanner>
      )}
      {failedRefreshList === containers && (
        <WarningBanner tone="warning">{t("documents.dispatchRefreshError")}</WarningBanner>
      )}
    </>
  );


  const performSearch = async (nextFilters: DocumentFilters, nextOffset = 0) => {
    // RS-014: параметры конкретного поиска зафиксированы до первого await.
    const requestedFilters = { ...nextFilters };
    const requestedOffset = nextOffset;
    const requestId = ++searchSequence.current;
    if (requestedFilters.date_from && requestedFilters.date_to
      && requestedFilters.date_from > requestedFilters.date_to) {
      setIsLoading(false);
      setLoadError(t("documents.invalidDateRange"));
      return;
    }
    submittedFiltersRef.current = requestedFilters;
    offsetRef.current = requestedOffset;
    setOffset(requestedOffset);
    setIsLoading(true);
    setLoadError(null);
    const result = await searchDocuments({
      ...requestedFilters,
      limit: DOCUMENTS_PAGE_SIZE,
      offset: requestedOffset,
    });
    if (requestId !== searchSequence.current) return;
    if (result.ok && result.total > 0) {
      const lastAvailableOffset = Math.floor(
        (result.total - 1) / DOCUMENTS_PAGE_SIZE,
      ) * DOCUMENTS_PAGE_SIZE;
      if (requestedOffset > lastAvailableOffset) {
        // Выдача могла сократиться на последней странице: не показываем ложный пустой результат.
        await performSearch(requestedFilters, lastAvailableOffset);
        return;
      }
    }
    setIsLoading(false);
    if (result.ok) {
      setItems(result.items);
      setTotal(result.total);
      return;
    }
    setLoadError(result.error);
  };

  // Панели остаются смонтированными при смене шага: при входе в документы и
  // после изменения ёмкостей выдача перечитывается из API, не из store.
  useEffect(() => {
    void performSearch(submittedFiltersRef.current, offsetRef.current);
  }, [activeModule, containers]);

  const showPrintResult = (
    result: PrintResult,
    target: PrintTarget,
    title: string,
  ): boolean => {
    if (result.ok) {
      setPrintError(null);
      setPreview({
        title,
        html: result.html,
        docTitle: documentTitleFromHtml(result.html),
      });
      return true;
    }
    setPrintError({ message: result.error, target });
    return false;
  };

  const printLabel = async (containerId: number, reprint: boolean) => {
    const result = reprint
      ? await reprintContainerLabel(containerId)
      : await printContainerLabel(containerId);
    const printed = showPrintResult(
      result,
      { kind: "label", containerId, reprint },
      t("documents.labelPreviewTitle"),
    );
    if (printed && !reprint) {
      // RS-020: успешная печать сохраняется, даже если последующее обновление не удалось.
      await loadContainers();
      // RT-021: за время POST фильтры могли измениться — обновляем актуальную выдачу.
      await performSearch(submittedFiltersRef.current, offsetRef.current);
    }
  };

  const printF16Doc = async (containerId: number, reprint: boolean) => {
    const result = reprint ? await reprintF16(containerId) : await printF16(containerId);
    const printed = showPrintResult(
      result,
      { kind: "f16", containerId, reprint },
      t("documents.f16PreviewTitle"),
    );
    if (printed && !reprint) await performSearch(submittedFiltersRef.current, offsetRef.current);
  };

  const printInvoice = async (invoiceId: number | null) => {
    const result = invoiceId === null
      ? await printOutgoingInvoice()
      : await reprintOutgoingInvoice(invoiceId);
    const printed = showPrintResult(
      result,
      { kind: "invoice", invoiceId },
      t("documents.invoicePreviewTitle"),
    );
    if (printed && invoiceId === null) {
      await performSearch(submittedFiltersRef.current, offsetRef.current);
    }
  };

  const printDocument = (item: DocumentItem, reprint: boolean) => {
    if (item.document_type === "invoice") {
      if (item.invoice_id != null) void printInvoice(item.invoice_id);
    } else if (item.container_id != null) {
      if (item.document_type === "f16") void printF16Doc(item.container_id, reprint);
      else void printLabel(item.container_id, reprint);
    }
  };

  const retryPrint = () => {
    if (!printError) return;
    const target = printError.target;
    if (target.kind === "invoice") void printInvoice(target.invoiceId);
    else if (target.kind === "f16") void printF16Doc(target.containerId, target.reprint);
    else void printLabel(target.containerId, target.reprint);
  };

  const updateFilters = (nextFilters: DocumentFilters) => {
    filtersRef.current = nextFilters;
    setFilters(nextFilters);
  };
  const resetFilters = () => {
    filtersRef.current = EMPTY_FILTERS;
    setFilters(EMPTY_FILTERS);
    void performSearch(EMPTY_FILTERS, 0);
  };
  const clearQuery = () => {
    const nextFilters = { ...filtersRef.current, q: "" };
    filtersRef.current = nextFilters;
    setFilters(nextFilters);
    void performSearch(nextFilters, 0);
  };

  return (
    <DocumentsView
      items={items}
      total={total}
      offset={offset}
      filters={filters}
      isLoading={isLoading}
      loadError={loadError}
      preview={preview}
      printError={printError}
      dispatchControls={dispatchControls}
      onFiltersChange={updateFilters}
      onSearch={() => void performSearch(filtersRef.current, 0)}
      onClearQuery={clearQuery}
      onResetFilters={resetFilters}
      onPageChange={(nextOffset) => void performSearch(submittedFiltersRef.current, nextOffset)}
      onOpenDocument={(item) => printDocument(item, true)}
      onPrintDocument={printDocument}
      onPrintInvoice={() => void printInvoice(null)}
      onRetry={retryPrint}
      onClosePreview={() => setPreview(null)}
    />
  );
}
