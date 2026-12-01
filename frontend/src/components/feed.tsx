import { Inbox } from "lucide-react";
import Link from "next/link";

import { ArticleCard, CATEGORY_LABELS } from "@/components/article-card";
import { type ArticleCategory, type ArticlePage, backendClient } from "@/lib/api/server";

const CATEGORIES: ArticleCategory[] = ["ai", "architecture", "other"];
const PAGE_SIZE = 30;

type SearchParams = Record<string, string | string[] | undefined>;

function single(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function parseCategory(value: string | undefined): ArticleCategory | undefined {
  return CATEGORIES.find((c) => c === value);
}

function feedHref(category: ArticleCategory | undefined, cursor?: string): string {
  const params = new URLSearchParams();
  if (category) params.set("category", category);
  if (cursor) params.set("cursor", cursor);
  const query = params.toString();
  return query ? `/?${query}` : "/";
}

type LoadResult = { ok: true; page: ArticlePage } | { ok: false; reason: string };

async function loadArticles(
  category: ArticleCategory | undefined,
  cursor: string | undefined,
): Promise<LoadResult> {
  try {
    const { data, error, response } = await backendClient().GET("/articles", {
      params: { query: { category, cursor, limit: PAGE_SIZE } },
    });
    if (data) return { ok: true, page: data };
    return { ok: false, reason: error?.detail ?? `HTTP ${response.status}` };
  } catch {
    return { ok: false, reason: "бэкенд недоступен" };
  }
}

function Tabs({ active }: { active: ArticleCategory | undefined }) {
  const tabs: { key: ArticleCategory | undefined; label: string }[] = [
    { key: undefined, label: "Все" },
    ...CATEGORIES.map((c) => ({ key: c, label: CATEGORY_LABELS[c] })),
  ];
  return (
    <nav aria-label="Категории" className="flex flex-wrap gap-2">
      {tabs.map(({ key, label }) => {
        const isActive = key === active;
        return (
          <Link
            key={label}
            href={feedHref(key)}
            aria-current={isActive ? "page" : undefined}
            className={
              isActive
                ? "rounded-full bg-zinc-900 px-3 py-1 text-sm text-white dark:bg-zinc-100 dark:text-zinc-900"
                : "rounded-full border border-zinc-300 px-3 py-1 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
            }
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

export async function Feed({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const category = parseCategory(single(params.category));
  const cursor = single(params.cursor);
  const result = await loadArticles(category, cursor);
  const now = new Date();

  return (
    <div className="flex flex-col gap-4">
      <Tabs active={category} />
      {!result.ok ? (
        <p role="alert" className="text-red-600 dark:text-red-400">
          Не удалось загрузить ленту: {result.reason}
        </p>
      ) : result.page.items.length === 0 ? (
        <div className="flex flex-col items-center gap-2 py-16 text-center text-zinc-500">
          <Inbox aria-hidden className="size-8" />
          <p>Статей пока нет.</p>
          <p className="text-sm">
            Первый сбор запускается при старте бэкенда и занимает около минуты — обновите страницу.
          </p>
        </div>
      ) : (
        <>
          <ul className="flex flex-col gap-3">
            {result.page.items.map((article) => (
              <li key={article.id}>
                <ArticleCard article={article} now={now} />
              </li>
            ))}
          </ul>
          <div className="flex justify-between text-sm">
            {cursor ? (
              <Link href={feedHref(category)} className="text-zinc-600 hover:underline dark:text-zinc-400">
                ← К свежим
              </Link>
            ) : (
              <span />
            )}
            {result.page.next_cursor && (
              <Link
                href={feedHref(category, result.page.next_cursor)}
                className="rounded-md border border-zinc-300 px-3 py-1.5 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
              >
                Показать ещё
              </Link>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export function FeedSkeleton() {
  return (
    <div aria-busy="true" className="flex flex-col gap-3">
      <div className="h-7 w-72 animate-pulse rounded-full bg-zinc-200 dark:bg-zinc-800" />
      {Array.from({ length: 5 }, (_, i) => (
        <div key={i} className="space-y-2 rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
          <div className="h-3 w-40 animate-pulse rounded bg-zinc-200 dark:bg-zinc-800" />
          <div className="h-5 w-3/4 animate-pulse rounded bg-zinc-200 dark:bg-zinc-800" />
          <div className="h-4 w-full animate-pulse rounded bg-zinc-200 dark:bg-zinc-800" />
        </div>
      ))}
    </div>
  );
}
