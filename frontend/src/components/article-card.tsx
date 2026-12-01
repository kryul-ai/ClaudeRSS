import { ArrowUpRight, Flame, Layers, Sparkles } from "lucide-react";

import type { ArticleListItem } from "@/lib/api/server";
import { CATEGORY_LABELS, CATEGORY_STYLE } from "@/lib/categories";
import { formatAbsolute, formatRelative } from "@/lib/format";

const URL_RE = /\bhttps?:\/\/\S+/g;
// Служебные подписи агрегаторов (hnrss): «Article URL:», «Comments URL:», «Points: 140», «# Comments: 52».
const SERVICE_LABELS_RE = /\b(?:article url|comments url):|\bpoints:\s*\d+|#\s*comments:\s*\d+/gi;
const MIN_READABLE_CHARS = 40;

/** Анонс без голых ссылок и служебных меток; null, если читать по сути нечего. */
export function readableExcerpt(text: string | undefined): string | null {
  if (!text) return null;
  const cleaned = text.replace(URL_RE, " ").replace(SERVICE_LABELS_RE, " ").replace(/\s+/g, " ").trim();
  return cleaned.length >= MIN_READABLE_CHARS ? cleaned : null;
}

const VERY_INTERESTING = 70;
const INTERESTING = 45;

/** Оценка релевантности по профилю интересов (FR-054); низкие оценки не показываем. */
function InterestBadge({ score }: { score: number | null | undefined }) {
  if (score == null || score < INTERESTING) return null;
  const hot = score >= VERY_INTERESTING;
  return (
    <span
      title={`Релевантность ${score} из 100 — по вашему профилю интересов`}
      className={
        hot
          ? "ml-auto inline-flex items-center gap-1 rounded-full bg-gradient-to-r from-rose-600 to-fuchsia-700 px-2 py-0.5 font-semibold text-white"
          : "ml-auto inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-900 dark:bg-amber-900/40 dark:text-amber-200"
      }
    >
      {hot ? <Flame aria-hidden className="size-3" /> : <Sparkles aria-hidden className="size-3" />}
      {hot ? "Очень интересно" : "Интересно"}
    </span>
  );
}

/**
 * Одна карточка для обоих видов: в ленте (телефон/планшет) — строка списка,
 * в плитке (ноутбук) — ячейка сетки на всю высоту ряда.
 */
export function ArticleCard({ article, now }: { article: ArticleListItem; now: Date }) {
  const style = CATEGORY_STYLE[article.category];
  const excerpt = readableExcerpt(article.excerpt);
  // Контент лент — недоверенный: выводится только как текст (NFR-026).
  return (
    <article className="group relative flex h-full flex-col overflow-hidden rounded-2xl bg-white/90 shadow-sm ring-1 ring-rose-100 transition duration-200 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-rose-200/60 dark:bg-white/5 dark:ring-white/10 dark:hover:shadow-fuchsia-950/40">
      <div aria-hidden className={`h-1.5 bg-gradient-to-r ${style.stripe}`} />
      <div className="flex flex-1 flex-col gap-2 p-4 desktop:p-5">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className={`rounded-full px-2.5 py-0.5 font-semibold shadow-sm ${style.chip}`}>
            {CATEGORY_LABELS[article.category]}
          </span>
          <time
            dateTime={article.published_at}
            title={formatAbsolute(article.published_at)}
            className="text-zinc-600 dark:text-zinc-400"
          >
            {formatRelative(article.published_at, now)}
          </time>
          <InterestBadge score={article.relevance_score} />
        </div>

        <h2 className="text-base font-bold leading-snug text-zinc-900 wrap-anywhere desktop:text-lg dark:text-zinc-50">
          <a
            href={article.url}
            target="_blank"
            rel="noopener noreferrer"
            className="decoration-rose-400 decoration-2 underline-offset-4 hover:underline focus-visible:underline focus-visible:outline-none"
          >
            {/* Растягиваем ссылку на всю карточку: кликабельна вся плитка. */}
            <span aria-hidden className="absolute inset-0" />
            {article.title}
            <span className="sr-only"> (откроется в новой вкладке)</span>
          </a>
        </h2>

        {excerpt && (
          <p className="line-clamp-3 text-sm leading-relaxed text-zinc-700 wrap-anywhere desktop:line-clamp-4 dark:text-zinc-300">
            {excerpt}
          </p>
        )}

        <div className="mt-auto flex items-center justify-between gap-2 pt-2 text-xs">
          <span className="truncate font-semibold text-rose-700 dark:text-rose-300">
            {article.source.name}
          </span>
          <span className="flex shrink-0 items-center gap-2">
            {article.duplicates_count > 0 && (
              <span
                className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-900 dark:bg-amber-900/40 dark:text-amber-200"
                title="Эта же публикация найдена в других источниках"
              >
                <Layers aria-hidden className="size-3" />+{article.duplicates_count}
              </span>
            )}
            <ArrowUpRight
              aria-hidden
              className="size-4 text-zinc-400 transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-rose-600"
            />
          </span>
        </div>
      </div>
    </article>
  );
}
