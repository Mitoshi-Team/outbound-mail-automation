import { useState } from "react";

import {
  CONTAINER_CONTENT_KIND_OPTIONS,
  CONTAINER_KIND_OPTIONS as KIND_OPTIONS,
  CONTAINER_KIND_RPO_GROUP,
  CONTAINER_STATUS,
} from "../shared/constants";
import { sendabilityWarning } from "../shared/sendability";
import { t } from "../shared/i18n";
import type { Container, Shipment } from "../shared/types";
import { useAppStore, type AttachSuccess } from "../store/useAppStore";
import { Button, ContainerCard, Input, Modal, WarningBanner } from "../ui";
import { attachmentMatrixReason } from "./compatibility";
import {
  addShipmentToContainer,
  closeContainer,
  createContainer,
  removeShipmentFromContainer,
  sendToRpoGroup,
} from "./containerActions";
import { ContainerDetailsModal, incompleteRequisitesMessage } from "./ContainerDetailsModal";
import { defaultMaxWeightG } from "./kindLimits";
import { parseWeightLimitG } from "./parseWeightLimit";
import { suggestAlternativeContainer } from "./suggestAlternative";

import { DispatchFields, EMPTY_CHOICE, type DispatchChoice } from "./DispatchFields";

type ActionsViewProps = {
  container: Container;
  shipment: Shipment | null;
  /** Отправление уже вложено в какую-то ёмкость (запрет двойного учёта, issue #12) */
  attached: boolean;
  onAdd: () => void;
  onClose: () => void;
  onDetails: () => void;
  onRemove: () => void;
};

/** Фидбек успешного вложения: что произошло и что делать дальше (issue #12). */
export function AttachSuccessView({ info }: { info: AttachSuccess | null }) {
  if (!info) return null;
  return (
    <WarningBanner tone="info">
      <div>
        {t("containers.attach.success")} №{info.containerId} ({info.barcode})
      </div>
      <div>{t("containers.attach.next")}</div>
    </WarningBanner>
  );
}

/**
 * Действия по ёмкости в зависимости от её состояния (RS-012 в UI, замечание
 * ревью PR #19): закрытая — без «Закрыть», реквизиты открываются в режиме
 * просмотра; у группы РПО доступен выбор направления (ф.16 — в панели документов).
 * Чистая вьюха из пропсов — тестируемость в node-рендере (как DocumentsView).
 */
export function ContainerActionsView({
  container,
  shipment,
  attached,
  onAdd,
  onClose,
  onDetails,
  onRemove,
}: ActionsViewProps) {
  if (container.container_kind === CONTAINER_KIND_RPO_GROUP) {
    return <div>
      <Button type="button" variant="secondary" onClick={onDetails}>{t("dispatch.direction")}</Button>
      {container.status === CONTAINER_STATUS.OPEN && <Button type="button" onClick={onClose}>{t("containers.close")}</Button>}
    </div>;
  }

  const alreadyInside =
    shipment != null && container.items.some((i) => i.barcode === shipment.barcode);
  const matrixReason = shipment ? attachmentMatrixReason(container, shipment) : null;
  // Состояние и явные запреты BR-005/006 блокируют кнопку до запроса; полный
  // расчёт категории нового состава остаётся на бэкенде (409 detail показывается).
  const disabledReason = container.status === CONTAINER_STATUS.DISPATCHED
    ? t("containers.dispatched")
    : !shipment
      ? t("containers.noShipment")
      : container.status !== CONTAINER_STATUS.OPEN
        ? t("containers.closed")
        : alreadyInside
        ? t("containers.alreadyInside")
        : attached
          ? t("containers.attachedElsewhere")
          : shipment.sendable ? matrixReason : sendabilityWarning(shipment);
  const closed = container.status !== CONTAINER_STATUS.OPEN;
  const showMatrixReason = matrixReason !== null && disabledReason === matrixReason;

  return (
    <div>
      <div style={{ marginTop: 8, display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Button
          type="button"
          disabled={disabledReason !== null}
          title={disabledReason ?? undefined}
          onClick={onAdd}
        >
          {t("containers.addItem")}
        </Button>
        {alreadyInside && container.status !== CONTAINER_STATUS.DISPATCHED && (
          // Отправление в этой ёмкости — можно вернуть до вывоза (BR-028);
          // после передачи водителю изменение состава запрещено.
          <Button type="button" variant="secondary" onClick={onRemove}>
            {t("containers.removeItem")}
          </Button>
        )}
        {!closed && (
          <Button type="button" variant="secondary" onClick={onClose}>
            {t("containers.close")}
          </Button>
        )}
        <Button type="button" variant="secondary" onClick={onDetails}>
          {t("containers.details.action")}
        </Button>
      </div>
      {showMatrixReason && (
        <div className="ui-container-card__items" role="note">
          {matrixReason}
        </div>
      )}
    </div>
  );
}

/**
 * Правая колонка рабочего места (способность 2, change 9-containers-screen,
 * реквизиты и негабарит — change 10-container-details): список ёмкостей
 * с составом, создание, вложение, реквизиты (Modal), группа РПО (SC-005, SC-010).
 */
export function ContainersPanel() {
  const containers = useAppStore((s) => s.containers);
  const shipment = useAppStore((s) => s.shipment);
  const warning = useAppStore((s) => s.containerWarning);
  const attachSuccess = useAppStore((s) => s.attachSuccess);
  // Отправление уже вложено хотя бы в одну ёмкость — двойной учёт запрещён
  // (решение issue #12: бэкенд отклоняет 409, UI блокирует кнопку)
  const shipmentAttached =
    shipment != null &&
    containers.some((c) => c.items.some((i) => i.barcode === shipment.barcode));

  const [contentKind, setContentKind] = useState<string>(CONTAINER_CONTENT_KIND_OPTIONS[0]);
  const [kind, setKind] = useState<string>(KIND_OPTIONS[2]); // ящик — самая ходовая тара (BR-001)
  const [route, setRoute] = useState<DispatchChoice>(EMPTY_CHOICE);
  const [taraModel, setTaraModel] = useState("");
  // Лимит предзаполнен справочным значением вида тары (BR-003): оператор видит
  // его до создания и может изменить; пустое поле → лимит подставит бэкенд.
  const [maxWeight, setMaxWeight] = useState(() =>
    String(defaultMaxWeightG(KIND_OPTIONS[2]) ?? ""),
  );
  // Реквизиты (change #10): открытая модалка + предупреждение о недостающих полях
  const [detailsFor, setDetailsFor] = useState<number | null>(null);
  const [detailsWarning, setDetailsWarning] = useState<string | null>(null);
  // Создание ёмкости — в модалке по кнопке «+» (issue #12: на странице только список)
  const [createOpen, setCreateOpen] = useState(false);
  const [rpoShipment, setRpoShipment] = useState<Shipment | null>(null);
  const [rpoRoute, setRpoRoute] = useState<DispatchChoice>(EMPTY_CHOICE);
  const [rpoSaving, setRpoSaving] = useState(false);

  /** Смена вида тары: лимит обновляем на справочный, только если оператор
   * не ввёл своё значение (поле пустое или ещё равно справочному прошлого вида). */
  const changeKind = (nextKind: string) => {
    const prevDefault = defaultMaxWeightG(kind);
    const current = parseWeightLimitG(maxWeight);
    const untouched =
      maxWeight.trim() === "" || (current.ok && current.value === prevDefault);
    if (untouched) {
      setMaxWeight(String(defaultMaxWeightG(nextKind) ?? ""));
    }
    setKind(nextKind);
  };

  const suggestion =
    warning && warning.containerId >= 0
      ? suggestAlternativeContainer(containers, warning.containerId, warning.itemWeightG)
      : null;

  const submitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    // Категория в запросе отсутствует: её определяет BR-024 на бэкенде.
    const ok = await createContainer({
      content_kind: contentKind,
      container_kind: kind,
      route,
      ...(taraModel.trim() ? { tara_model: taraModel.trim() } : {}),
      max_weight_raw: maxWeight,
    });
    if (ok) {
      setTaraModel("");
      setMaxWeight(String(defaultMaxWeightG(kind) ?? ""));
      setCreateOpen(false);
    }
  };

  /** Закрытие: с неполными реквизитами сначала модалка с перечнем недостающих (спека containers). */
  const requestClose = (containerId: number) => {
    const container = containers.find((c) => c.id === containerId);
    const incomplete = container ? incompleteRequisitesMessage(container) : null;
    if (incomplete) {
      setDetailsFor(containerId);
      setDetailsWarning(incomplete);
      return;
    }
    void closeContainer(containerId);
  };

  // Негабарит (BR-004): не вложен ни в одну ёмкость — баннер с действием «В группу РПО»
  const oversizeFree =
    shipment?.oversize === true &&
    !containers.some((c) => c.items.some((i) => i.barcode === shipment.barcode));
  const detailsContainer = containers.find((c) => c.id === detailsFor) ?? null;

  return (
    <aside>
      <div className="panel-heading">
        <h2>{t("containers.panelTitle")}</h2>
        {/* Создание ёмкости — модалка по «+» (issue #12): на странице только список */}
        <Button
          type="button"
          className="panel-heading__add"
          aria-label={t("containers.create.open")}
          title={t("containers.create.open")}
          onClick={() => {
            setRoute({ destination_index: shipment?.destination_index ?? null, delivery_method: shipment?.delivery_method ?? null, direction: null });
            setCreateOpen(true);
          }}
        >
          +
        </Button>
      </div>

      {shipment && !shipment.sendable && (
        <WarningBanner tone="warning">{sendabilityWarning(shipment)}</WarningBanner>
      )}

      {oversizeFree && shipment.sendable && (
        <WarningBanner tone="warning">
          <div>{t("containers.rpo.notice")}</div>
          <div>
            <Button type="button" onClick={() => {
              if (!shipment) return;
              setRpoShipment(shipment);
              setRpoRoute({ destination_index: shipment.destination_index ?? null,
                delivery_method: shipment.delivery_method ?? null, direction: null });
            }}>
              {t("containers.rpo.action")}
            </Button>
          </div>
        </WarningBanner>
      )}

      {attachSuccess && <AttachSuccessView info={attachSuccess} />}

      {warning && (
        <WarningBanner tone="warning">
          <div>{warning.message}</div>
          {warning.containerId >= 0 && (
            <div>
              {suggestion
                ? `${t("containers.overflow.suggestion")}: №${suggestion.id} — ${suggestion.container_kind} (${suggestion.weight_g}/${suggestion.max_weight_g ?? "∞"} г)`
                : t("containers.overflow.noSuggestion")}
            </div>
          )}
        </WarningBanner>
      )}

      {containers.length === 0 && <p>{t("containers.empty")}</p>}
      {containers.map((c) => (
        <ContainerCard
          key={c.id}
          container={c}
          actions={
            <ContainerActionsView
              container={c}
              shipment={shipment}
              attached={shipmentAttached}
              onAdd={() => void addShipmentToContainer(c.id)}
              onClose={() => requestClose(c.id)}
              onDetails={() => {
                setDetailsFor(c.id);
                setDetailsWarning(null);
              }}
              onRemove={() => {
                if (shipment) void removeShipmentFromContainer(c.id, shipment.barcode);
              }}
            />
          }
        />
      ))}

      <Modal open={createOpen} title={t("containers.create.open")} onClose={() => setCreateOpen(false)}>
        <form className="ui-form" onSubmit={(e) => void submitCreate(e)}>
          <label>
            {t("containers.create.contentKind")}
            <select value={contentKind} onChange={(e) => setContentKind(e.target.value)}>
              {CONTAINER_CONTENT_KIND_OPTIONS.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
          <div className="ui-container-card__items">
            {t("containers.create.categoryAuto")}
          </div>
          <label>
            {t("containers.create.kind")}
            <select value={kind} onChange={(e) => changeKind(e.target.value)}>
              {KIND_OPTIONS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          </label>
          {createOpen && <DispatchFields value={route} onChange={setRoute} />}
          <label>
            {t("containers.create.taraModel")}
            <Input value={taraModel} onChange={(e) => setTaraModel(e.target.value)} />
          </label>
          <label>
            {t("containers.create.maxWeight")}
            <Input
              value={maxWeight}
              inputMode="numeric"
              onChange={(e) => setMaxWeight(e.target.value)}
            />
          </label>
          <div className="ui-modal__footer">
            <Button type="submit">{t("containers.create.submit")}</Button>
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              {t("containers.create.cancel")}
            </Button>
          </div>
        </form>
      </Modal>

      {rpoShipment && <Modal open title={t("containers.rpo.action")}
        onClose={() => { if (!rpoSaving) setRpoShipment(null); }}>
        <form className="ui-form" onSubmit={async (event) => {
          event.preventDefault();
          setRpoSaving(true);
          try {
            if (await sendToRpoGroup(rpoRoute, rpoShipment)) setRpoShipment(null);
          } finally {
            setRpoSaving(false);
          }
        }}>
          <p>{rpoShipment.barcode}</p>
          <DispatchFields value={rpoRoute} onChange={setRpoRoute} lockCriteria />
          {warning && <WarningBanner>{warning.message}</WarningBanner>}
          <Button type="submit" disabled={!rpoRoute.direction || rpoSaving}>{t("containers.rpo.action")}</Button>
        </form>
      </Modal>}

      {detailsContainer && (
        <ContainerDetailsModal
          container={detailsContainer}
          warning={detailsWarning}
          readOnly={detailsContainer.status !== CONTAINER_STATUS.OPEN}
          onClose={() => {
            setDetailsFor(null);
            setDetailsWarning(null);
          }}
        />
      )}
    </aside>
  );
}
