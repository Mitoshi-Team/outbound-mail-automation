import { Registration } from "../features/registration/Registration";
import { PageHeader, ContainerCard, WarningBanner } from "../ui";
import { useAppStore } from "../store/useAppStore";

/**
 * Каркас рабочего места оператора (единый экран):
 * сканер — глобальный вход; центр — карточка отправления;
 * правая колонка — ёмкости; нижняя панель — статусы вывоза.
 */
export function AppShell({ containerError }: { containerError: string | null }) {
  const containers = useAppStore((s) => s.containers);

  return (
    <main style={{ maxWidth: 900, margin: "16px auto", padding: "0 12px" }}>
      <PageHeader
        title="Исходящая почта — рабочее место оператора"
        notice="Все данные в системе вымышленные (сгенерированы для хакатона)."
      />

      <div className="ui-layout" style={{ marginTop: 12 }}>
        <Registration />
        <aside>
          <h2>Ёмкости исходящей почты</h2>
          {containerError && <WarningBanner tone="error">{containerError}</WarningBanner>}
          {!containerError && containers.length === 0 && <p>Ёмкостей пока нет.</p>}
          {containers.map((c) => (
            <ContainerCard key={c.id} container={c} />
          ))}
        </aside>
      </div>

      <footer style={{ marginTop: 16, color: "var(--color-muted)" }}>
        Статусы: найдено → проверено → вложено в ёмкость → ёмкость закрыта → документы
        сформированы → напечатаны → готовы к вывозу.
      </footer>
    </main>
  );
}
