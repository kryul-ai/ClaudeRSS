import { Suspense } from "react";

import { Feed, FeedSkeleton } from "@/components/feed";

export default function Home(props: PageProps<"/">) {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-4 py-8">
      <h1 className="text-2xl font-semibold">Лента</h1>
      {/* searchParams читаются внутри Suspense: заголовок и каркас пререндерятся (Cache Components) */}
      <Suspense fallback={<FeedSkeleton />}>
        <Feed searchParams={props.searchParams} />
      </Suspense>
    </main>
  );
}
