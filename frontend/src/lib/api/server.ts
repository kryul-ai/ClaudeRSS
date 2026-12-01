import "server-only";

import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

/**
 * Серверный клиент бэкенда (§8.5 ТЗ). Используется только в Server Components / Route Handlers:
 * адрес бэкенда и API_AUTH_TOKEN не попадают в клиентский бандл (NFR-024).
 * Типы генерируются из docs/spec/openapi.yaml: `npm run gen:api`.
 */
export function backendClient() {
  const baseUrl = `${process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000"}/api/v1`;
  const token = process.env.API_AUTH_TOKEN;
  return createClient<paths>({
    baseUrl,
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
}

export type Health = components["schemas"]["Health"];
export type Problem = components["schemas"]["Problem"];
export type ArticleListItem = components["schemas"]["ArticleListItem"];
export type ArticlePage = components["schemas"]["ArticlePage"];
export type ArticleCategory = components["schemas"]["ArticleCategory"];
