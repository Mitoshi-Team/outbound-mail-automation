import { ContainersPanel } from "../containers/ContainersPanel";
import { DocumentsPanel } from "../documents/DocumentsPanel";
import { Registration } from "../features/registration/Registration";
import { PageHeader } from "../ui";

/**
 * Каркас рабочего места оператора (единый экран):
 * сканер — глобальный вход; центр — карточка отправления;
 * правая колонка — ёмкости; нижняя панель — статусы вывоза.
 * Оба модуля читают/пишут store сами (openspec/project.md), пропсы не нужны.
 */
export function AppShell() {
  return (
    <main style={{ maxWidth: 900, margin: "16px auto", padding: "0 12px" }}>
      <PageHeader
        title="Исходящая почта — рабочее место оператора"
        notice="Все данные в системе вымышленные (сгенерированы для хакатона)."
      />

      <div className="ui-layout" style={{ marginTop: 12 }}>
        <Registration />
        <ContainersPanel />
      </div>

      <DocumentsPanel />

      <footer style={{ marginTop: 16, color: "var(--color-muted)" }}>
        Статусы: найдено → проверено → вложено в ёмкость → ёмкость закрыта → документы
        сформированы → напечатаны → готовы к вывозу.
      </footer>
    </main>
  );
}
