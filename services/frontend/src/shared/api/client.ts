import createClient from "openapi-fetch";
import type { paths } from "./api-schema";

// baseUrl пустой: в docker compose путь /api проксируется nginx'ом на бэкенд,
// в dev-режиме — через прокси vite (vite.config.ts)
export const api = createClient<paths>({ baseUrl: "" });
