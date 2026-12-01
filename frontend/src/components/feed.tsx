import { ArrowLeft, ChevronRight, Clock, Flame, Sparkles } from "lucide-react";
import Link from "next/link";

import { ArticleCard } from "@/components/article-card";
import { type ArticleCategory, type ArticlePage, backendClient } from "@/lib/api/server";
import { CATEGORIES, CATEGORY_LABELS, CATEGORY_STYLE } from "@/lib/categories";
import { greeting } from "@/lib/format";

const PAGE_SIZE = 30;

type SearchParams = Record<string, string | string[] | undefined>;

function single(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function parseCategory(value: string | undefined): ArticleCategory | undefined {
  return CATEGORIES.find((c) => c === value);
}

type Sort = "published_desc" | "relevance_desc";

function parseSort(value: string | undefined): Sort {
  return value === "relevance" ? "relevance_desc" : "published_desc";
}

function feedHref(category: ArticleCategory | undefined, sort: Sort, cursor?: string): string {
  const params = new URLSearchParams();
  if (category) params.set("category", category);
  if (sort === "relevance_desc") params.set("sort", "relevance");
  if (cursor) params.set("cursor", cursor);
  const query = params.toString();
  return query ? `/?${query}` : "/";
}

type LoadResult = { ok: true; page: ArticlePage } | { ok: false; reason: string };

async function loadArticles(
  category: ArticleCategory | undefined,
  sort: Sort,
  cursor: string | undefined,
): Promise<LoadResult> {
  try {
    const { data, error, response } = await backendClient().GET("/articles", {
      params: { query: { category, sort, cursor, limit: PAGE_SIZE } },
    });
    if (data) return { ok: true, page: data };
    return { ok: false, reason: error?.detail ?? `HTTP ${response.status}` };
  } catch {
    return { ok: false, reason: "бэкенд недоступен" };
  }
}

const TAB_BASE =
  "rounded-full border px-4 py-1.5 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-500";

function Tabs({ active, sort }: { active: ArticleCategory | undefined; sort: Sort }) {
  return (
    <nav aria-label="Категории" className="flex flex-wrap gap-2">
      <Link
        href={feedHref(undefined, sort)}
        aria-current={active === undefined ? "page" : undefined}
        className={`${TAB_BASE} ${
          active === undefined
            ? "border-transparent bg-gradient-to-r from-rose-600 to-violet-700 text-white shadow-md shadow-rose-300/50 dark:shadow-none"
            : "border-rose-300 bg-white/70 text-rose-800 hover:bg-rose-50 dark:border-rose-700 dark:bg-transparent dark:text-rose-200 dark:hover:bg-rose-950"
        }`}
      >
        Все
      </Link>
      {CATEGORIES.map((c) => {
        const isActive = c === active;
        const style = CATEGORY_STYLE[c];
        return (
          <Link
            key={c}
            href={feedHref(c, sort)}
            aria-current={isActive ? "page" : undefined}
            className={`${TAB_BASE} ${isActive ? `${style.tabActive} shadow-md` : `bg-white/70 dark:bg-transparent ${style.tab}`}`}
          >
            {CATEGORY_LABELS[c]}
          </Link>
        );
      })}
    </nav>
  );
}

const SORT_BASE =
  "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-500";

function SortSwitch({ category, sort }: { category: ArticleCategory | undefined; sort: Sort }) {
  const options: { value: Sort; label: string; Icon: typeof Clock }[] = [
    { value: "published_desc", label: "Свежие", Icon: Clock },
    { value: "relevance_desc", label: "Интересные", Icon: Flame },
  ];
  return (
    <nav aria-label="Сортировка" className="inline-flex gap-1 rounded-full bg-white/70 p-1 ring-1 ring-rose-200 dark:bg-white/5 dark:ring-white/10">
      {options.map(({ value, label, Icon }) => {
        const isActive = value === sort;
        return (
          <Link
            key={value}
            href={feedHref(category, value)}
            aria-current={isActive ? "page" : undefined}
            className={`${SORT_BASE} ${
              isActive
                ? "bg-gradient-to-r from-rose-600 to-violet-700 text-white shadow-sm"
                : "text-rose-800 hover:bg-rose-50 dark:text-rose-200 dark:hover:bg-rose-950"
            }`}
          >
            <Icon aria-hidden className="size-4" />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

// Лента (телефон/планшет) → плитка 2–3 колонки (ноутбук, см. вариант `desktop` в globals.css).
const LAYOUT = "flex flex-col gap-4 desktop:grid desktop:grid-cols-2 desktop:gap-5 desktop-wide:grid-cols-3";

export async function Feed({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const category = parseCategory(single(params.category));
  const sort = parseSort(single(params.sort));
  const cursor = single(params.cursor);
  const result = await loadArticles(category, sort, cursor);
  const now = new Date();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="bg-gradient-to-r from-orange-600 via-rose-600 to-violet-700 bg-clip-text text-3xl font-extrabold tracking-tight text-transparent dark:from-orange-400 dark:via-rose-400 dark:to-violet-400">
          {greeting(now)}
        </h1>
        <p className="text-zinc-700 dark:text-zinc-300">
          Свежее про ИИ и архитектуру ПО — выбирайте, что почитать.
        </p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs active={category} sort={sort} />
        <SortSwitch category={category} sort={sort} />
      </div>

      {!result.ok ? (
        <p
          role="alert"
          className="rounded-2xl bg-red-50 p-4 text-red-800 ring-1 ring-red-200 dark:bg-red-950/50 dark:text-red-200 dark:ring-red-900"
        >
          Не удалось загрузить ленту: {result.reason}
        </p>
      ) : result.page.items.length === 0 ? (
        <div className="flex flex-col items-center gap-3 rounded-3xl bg-white/70 px-6 py-16 text-center ring-1 ring-rose-100 dark:bg-white/5 dark:ring-white/10">
          <span className="rounded-full bg-gradient-to-br from-orange-400 via-rose-500 to-violet-600 p-3 text-white">
            <Sparkles aria-hidden className="size-6" />
          </span>
          <p className="text-lg font-semibold">Здесь скоро будет интересно</p>
          <p className="max-w-sm text-sm text-zinc-700 dark:text-zinc-300">
            Первый сбор запускается при старте бэкенда и занимает около минуты — обновите страницу.
          </p>
        </div>
      ) : (
        <>
          <ul className={LAYOUT}>
            {result.page.items.map((article) => (
              <li key={article.id}>
                <ArticleCard article={article} now={now} />
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between gap-4">
            {cursor ? (
              <Link
                href={feedHref(category, sort)}
                className="inline-flex items-center gap-1 rounded-full px-3 py-2 text-sm font-semibold text-rose-700 hover:bg-rose-100 dark:text-rose-300 dark:hover:bg-rose-950"
              >
                <ArrowLeft aria-hidden className="size-4" />К свежим
              </Link>
            ) : (
              <span />
            )}
            {result.page.next_cursor && (
              <Link
                href={feedHref(category, sort, result.page.next_cursor)}
                className="inline-flex items-center gap-1 rounded-full bg-gradient-to-r from-rose-600 to-violet-700 px-5 py-2.5 text-sm font-semibold text-white shadow-md shadow-rose-300/50 transition hover:shadow-lg hover:brightness-110 dark:shadow-none"
              >
                Показать ещё
                <ChevronRight aria-hidden className="size-4" />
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
    <div aria-busy="true" className="flex flex-col gap-6">
      <div className="space-y-2">
        <div className="h-9 w-64 animate-pulse rounded-xl bg-rose-200/60 dark:bg-white/10" />
        <div className="h-4 w-80 animate-pulse rounded bg-rose-100 dark:bg-white/5" />
      </div>
      <div className="h-9 w-96 max-w-full animate-pulse rounded-full bg-rose-100 dark:bg-white/5" />
      <div className={LAYOUT}>
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="overflow-hidden rounded-2xl bg-white/80 ring-1 ring-rose-100 dark:bg-white/5 dark:ring-white/10">
            <div className="h-1.5 bg-gradient-to-r from-orange-300 via-rose-300 to-violet-300" />
            <div className="space-y-3 p-5">
              <div className="h-4 w-24 animate-pulse rounded-full bg-rose-100 dark:bg-white/10" />
              <div className="h-5 w-11/12 animate-pulse rounded bg-zinc-200 dark:bg-white/10" />
              <div className="h-4 w-full animate-pulse rounded bg-zinc-100 dark:bg-white/5" />
              <div className="h-4 w-2/3 animate-pulse rounded bg-zinc-100 dark:bg-white/5" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
