import { Suspense } from "react";

import { BackendStatus, BackendStatusSkeleton } from "@/components/backend-status";

export const metadata = { title: "Состояние · T.RSS" };

export default function StatusPage() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-4 py-8">
      <h1 className="bg-gradient-to-r from-orange-600 via-rose-600 to-violet-700 bg-clip-text text-3xl font-extrabold tracking-tight text-transparent dark:from-orange-400 dark:via-rose-400 dark:to-violet-400">
        Состояние сервиса
      </h1>
      <section className="rounded-2xl bg-white/90 p-5 shadow-sm ring-1 ring-rose-100 dark:bg-white/5 dark:ring-white/10">
        <Suspense fallback={<BackendStatusSkeleton />}>
          <BackendStatus />
        </Suspense>
      </section>
    </main>
  );
}
