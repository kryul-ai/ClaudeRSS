import { Suspense } from "react";

import { Feed, FeedSkeleton } from "@/components/feed";

export default function Home(props: PageProps<"/">) {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col px-4 py-8 desktop:max-w-6xl desktop:px-8">
      {/* searchParams читаются внутри Suspense: каркас страницы пререндерится (Cache Components) */}
      <Suspense fallback={<FeedSkeleton />}>
        <Feed searchParams={props.searchParams} />
      </Suspense>
    </main>
  );
}
