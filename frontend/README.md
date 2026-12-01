# T.RSS frontend

Next.js 16 (App Router, Cache Components), TypeScript strict, Tailwind CSS 4, Lucide. Перед правками прочитайте [AGENTS.md](AGENTS.md): API Next.js 16 отличается от прежних версий, документация — в `node_modules/next/dist/docs/`.

## Запуск

```bash
npm install
npm run dev        # http://localhost:3000
```

Переменные окружения (server-side, в `frontend/.env.local`; не коммитятся):

| Переменная | Назначение |
|---|---|
| `BACKEND_INTERNAL_URL` | Адрес бэкенда, по умолчанию `http://localhost:8000` |
| `API_AUTH_TOKEN` | Токен API, если задан на бэкенде (в браузер не попадает) |

## Правила

- Бэкенд вызывается только с сервера: `src/lib/api/server.ts` (`import "server-only"`).
- Типы API **генерируются** из [`docs/spec/openapi.yaml`](../docs/spec/openapi.yaml): `npm run gen:api` → `src/lib/api/schema.d.ts`. Вручную не править; CI проверяет синхронность.
- `any` запрещён (`@typescript-eslint/no-explicit-any: error`), `dangerouslySetInnerHTML` запрещён (`react/no-danger`).
- Данные на запрос — в async Server Component внутри `<Suspense>` с `await connection()` (Cache Components).

## Проверки

```bash
npm run lint && npm run typecheck && npm run build
```
