import { CircleCheck, CircleX } from "lucide-react";
import { connection } from "next/server";

import { backendClient, type Health } from "@/lib/api/server";

type HealthResult = { ok: true; health: Health } | { ok: false; reason: string };

async function loadHealth(): Promise<HealthResult> {
  // Данные нужны на каждый запрос, а не на этапе сборки (cacheComponents).
  await connection();
  try {
    const { data, error, response } = await backendClient().GET("/health");
    if (data) {
      return { ok: true, health: data };
    }
    return { ok: false, reason: error?.detail ?? `HTTP ${response.status}` };
  } catch {
    return { ok: false, reason: "бэкенд недоступен" };
  }
}

function Flag({ label, on }: { label: string; on: boolean }) {
  return (
    <li className="flex items-center gap-2">
      {on ? (
        <CircleCheck aria-hidden className="size-4 text-emerald-600" />
      ) : (
        <CircleX aria-hidden className="size-4 text-zinc-400" />
      )}
      <span>{label}</span>
      <span className="sr-only">{on ? "настроено" : "не настроено"}</span>
    </li>
  );
}

export async function BackendStatus() {
  const result = await loadHealth();

  if (!result.ok) {
    return (
      <p role="alert" className="text-red-600 dark:text-red-400">
        Нет связи с бэкендом: {result.reason}
      </p>
    );
  }

  const { health } = result;
  return (
    <div className="space-y-3">
      <p>
        Бэкенд <strong>{health.status}</strong>, версия {health.version}
      </p>
      <ul className="space-y-1 text-sm">
        <Flag label="База данных" on={health.db.ok} />
        <Flag label="LLM (Gemini)" on={health.llm.configured} />
        <Flag label="Telegram: чат новостей" on={health.telegram.configured} />
        <Flag label="Telegram: чат вакансий" on={health.telegram.jobs_chat_configured ?? false} />
      </ul>
    </div>
  );
}

export function BackendStatusSkeleton() {
  return (
    <div aria-busy="true" className="space-y-2">
      <div className="h-5 w-56 animate-pulse rounded bg-zinc-200 dark:bg-zinc-800" />
      <div className="h-4 w-40 animate-pulse rounded bg-zinc-200 dark:bg-zinc-800" />
      <div className="h-4 w-44 animate-pulse rounded bg-zinc-200 dark:bg-zinc-800" />
    </div>
  );
}
