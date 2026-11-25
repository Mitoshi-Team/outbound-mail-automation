# changes/

Активные changes живут здесь, каждая — в своей папке:

```
changes/
└── add-<название>/
    ├── proposal.md   (Why / What Changes / Impact)
    ├── tasks.md      (чек-боксы работ)
    └── specs/        (spec-дельты)
```

После завершения change и прохождения всех чек-боксов папка переносится в `archive/`.

Пока не начатых changes нет — см. `openspec/AGENTS.md` для формата.

## Связь с задачами на доске (RB-005)

Каждый change создаётся агентом **вместе с issue** по поручению Product enabler'а: **номер change = номер issue** (`changes/12-.../` ↔ issue #12). Change без issue и issue без change не существуют — это пара «спека ↔ задача» (RB-005).
