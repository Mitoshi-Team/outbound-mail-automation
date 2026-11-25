# Frontend — интерфейс оператора исходящей почты

SPA на **React 18 + TypeScript + Vite**: единый экран оператора — ввод ШИ (сканер/ручной ввод), карточка отправления, очередь ёмкостей. Пока каркас: работает поиск отправления по ШИ и просмотр списка ёмкостей.

## Состав

- `src/App.tsx` — экран оператора: форма ввода ШИ, карточка отправления, список ёмкостей;
- `src/api.ts` — все обращения к API (относительные пути `/api/...`), ошибки показываются оператору как есть (`detail`);
- `src/types.ts` — TS-типы, в дальнейшем генерируются из OpenAPI-схемы бэкенда (единый контракт);
- `src/styles.css`, `src/main.tsx` — оформление и точка входа;
- `nginx.conf` + `Dockerfile` — production-обвязка: сборка Vite, затем nginx отдаёт статику и проксирует `/api/` на `backend:8000`.

Как фронт находит API:
- **dev** — vite-сервер проксирует `/api` на `http://localhost:8000` (переопределяется переменной `API_ORIGIN`);
- **docker** — nginx проксирует `/api` на сервис `backend`.

## Локальный запуск

Нужен запущенный бэкенд на порту 8000 (см. `../backend/README.md`, либо `docker compose up -d backend` из корня).

```bash
cd services/frontend
npm ci
npm run dev
```

- Интерфейс: http://localhost:5173 (vite dev, хот-релоад)
- Другой бэкенд: `API_ORIGIN=http://localhost:9000 npm run dev`

Сборка и предпросмотр production-версии:

```bash
npm run build     # tsc -b && vite build → dist/
npm run preview
```

Нужно: Node.js 20+ (в Docker — 22, см. `Dockerfile`) и npm.
