## 5 — Karkas: store, shell-layout, UI-kit, OpenAPI types

### Why

Рабочее место оператора собирается из трёх способностей — им нужен общий каркас: единое состояние (store), каркас экрана (shell-layout), переиспользуемые компоненты (UI-kit) и типизированный контракт с бэкендом. Без этого каждый модуль тянет свою вёрстку и свои типы — при сборке они не совместятся.

### What Changes

- Общий store (zustand): состояние отправления, ошибки, список ёмкостей.
- Shell-layout рабочего места: глобальный ввод сканера, центр (карточка отправления), правая колонка (ёмкости), нижняя панель.
- UI-kit: дизайн-токены (палитра, типографика, отступы) + базовые компоненты (Button, Input, SearchBar, Card, StatusChip, WarningBanner, ShipmentCard, ContainerCard, PageHeader, Modal, DataTable).
- TS-типы, генерируемые из OpenAPI-схемы FastAPI (openapi-typescript + openapi-fetch) — единый контракт фронт↔бэк.

### Impact

- `services/frontend/src/`: новые `shared/`, `store/`, `ui/`, `shell/`; переписан `App.tsx`; удалены `src/api.ts`, `src/styles.css`.
- `services/backend/`: Pydantic response-модели (`app/schemas.py`) + скрипт экспорта OpenAPI (`scripts/export_openapi.py` → `openapi.json`).
- Спек-дельт нет: инфраструктурный change; требования способностей не меняются.
