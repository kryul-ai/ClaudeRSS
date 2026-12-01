import { Copy, ExternalLink } from "lucide-react";

import type { ArticleCategory, ArticleListItem } from "@/lib/api/server";
import { formatAbsolute, formatRelative } from "@/lib/format";

export const CATEGORY_LABELS: Record<ArticleCategory, string> = {
  architecture: "Архитектура",
  ai: "ИИ",
  other: "Прочее",
};

const CATEGORY_STYLES: Record<ArticleCategory, string> = {
  architecture: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300",
  ai: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300",
  other: "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300",
};

export function ArticleCard({ article, now }: { article: ArticleListItem; now: Date }) {
  // Контент лент — недоверенный: выводится только как текст (NFR-026).
  return (
    <article className="rounded-lg border border-zinc-200 p-4 transition-colors hover:border-zinc-300 dark:border-zinc-800 dark:hover:border-zinc-700">
      <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-zinc-500 dark:text-zinc-400">
        <span className={`rounded px-1.5 py-0.5 font-medium ${CATEGORY_STYLES[article.category]}`}>
          {CATEGORY_LABELS[article.category]}
        </span>
        <span className="font-medium text-zinc-700 dark:text-zinc-300">{article.source.name}</span>
        <span aria-hidden>·</span>
        <time dateTime={article.published_at} title={formatAbsolute(article.published_at)}>
          {formatRelative(article.published_at, now)}
        </time>
        {article.duplicates_count > 0 && (
          <span
            className="inline-flex items-center gap-1"
            title="Эта же публикация найдена в других источниках"
          >
            <Copy aria-hidden className="size-3" />
            ещё {article.duplicates_count}
          </span>
        )}
      </div>
      <h2 className="text-base font-semibold leading-snug">
        <a
          href={article.url}
          target="_blank"
          rel="noopener noreferrer"
          className="hover:underline"
        >
          {article.title}
          <ExternalLink aria-hidden className="ml-1 inline size-3.5 align-baseline text-zinc-400" />
          <span className="sr-only"> (откроется в новой вкладке)</span>
        </a>
      </h2>
      {article.excerpt && (
        <p className="mt-1.5 line-clamp-3 text-sm text-zinc-600 dark:text-zinc-400">
          {article.excerpt}
        </p>
      )}
    </article>
  );
}
