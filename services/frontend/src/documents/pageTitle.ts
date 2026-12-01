// Имя файла при «Сохранить как PDF» (issue #12/#21): браузер берёт его из
// титула страницы, а не из титула iframe, в котором рендерится печатная форма.
// Пока превью открыто, титул вкладки подменяется на титул формы (ШИ/дата —
// их кладёт бэкенд в <title>), при закрытии — восстанавливается.

type DocumentWithTitle = { title: string };

/**
 * Подменяет титул страницы на титул печатной формы; возвращает функцию
 * восстановления. doc — зависимость-параметр (тестируемость без DOM, RT-009).
 */
export function applyPageTitle(doc: DocumentWithTitle, docTitle: string): () => void {
  const previous = doc.title;
  doc.title = docTitle;
  return () => {
    doc.title = previous;
  };
}
