# Onboarding: пошаговая настройка рабочего места

## Шаг 1. Получи GitHub-токен

1. GitHub → аватарка → **Settings → Developer settings → Personal access tokens → Tokens (classic)** → **Generate new token (classic)**.
2. Отметь **три галочки** (все нужны; без `project` доска вернёт 404):
   - ✅ `repo`
   - ✅ `read:org`
   - ✅ `project`
3. Сгенерируй и скопируй токен (`ghp_...`) — после ухода со страницы он больше не показывается.

> Для fine-grained токена вместо галочек: Repository access → все репозитории; Permissions → **Projects: Read and write**, **Contents: Read and write**, **Members: Read**.

## Шаг 2. Заполни .env

1. Скопируй шаблон: `Copy-Item .env.example .env`
2. Открой `.env` в редакторе и заполни:

```text
GH_TOKEN=<ghp_... — только для варианта Б; при gh auth login оставь пустым>
GH_PROJECT_ORG=<org или логин владельца>
GH_PROJECT_NUM=<номер проекта>
```

## Шаг 2.1. Ветка разработки

Вся работа — в ветке `dev` (RG-006). После клона:
```powershell
git switch dev
```
Свои задачи — в ветках `feat/12-...`, ответвлённых от `dev`; мерж — обратно в `dev`. Пуш зеркалится в GitLab (репозиторий команды для сдачи).

## Шаг 3. Проверка

```powershell
gh auth status                      # если выбрал вариант А
./scripts/gh-project.ps1 -List      # печатает таблицу задач: номер, статус, reviewer, название
```

Если `-List` вывел таблицу — настройка завершена.

## Шаг 4. Запуск агента

Запусти агента (opencode) в корне репозитория `C:\projects\TinyTeam` — он сам подхватит правила (`AGENTS.md`, `rules/`, `llm-wiki/`).

Дальше работай по инструкции: `docs/e-shaped-workflow.md`.
