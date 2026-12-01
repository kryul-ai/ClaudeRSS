import { Rss } from "lucide-react";
import { Suspense } from "react";

import { BackendStatus, BackendStatusSkeleton } from "@/components/backend-status";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-8 px-4 py-12">
      <header className="flex items-center gap-3">
        <Rss aria-hidden className="size-7 text-orange-500" />
        <h1 className="text-2xl font-semibold">T.RSS</h1>
      </header>
      <p className="text-zinc-600 dark:text-zinc-400">
        Агрегатор новостей об архитектуре ПО и ИИ и вакансий по программированию. Лента, источники
        и правила появятся в итерации 3.
      </p>
      <section aria-labelledby="status-heading" className="rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
        <h2 id="status-heading" className="mb-3 font-medium">
          Состояние сервиса
        </h2>
        <Suspense fallback={<BackendStatusSkeleton />}>
          <BackendStatus />
        </Suspense>
      </section>
    </main>
  );
}
