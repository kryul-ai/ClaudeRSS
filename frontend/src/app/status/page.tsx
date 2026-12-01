import { Suspense } from "react";

import { BackendStatus, BackendStatusSkeleton } from "@/components/backend-status";

export const metadata = { title: "Состояние · T.RSS" };

export default function StatusPage() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-4 py-8">
      <h1 className="text-2xl font-semibold">Состояние сервиса</h1>
      <section className="rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
        <Suspense fallback={<BackendStatusSkeleton />}>
          <BackendStatus />
        </Suspense>
      </section>
    </main>
  );
}
