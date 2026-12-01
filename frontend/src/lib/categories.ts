import type { ArticleCategory } from "@/lib/api/server";

export const CATEGORIES: ArticleCategory[] = ["ai", "architecture", "other"];

export const CATEGORY_LABELS: Record<ArticleCategory, string> = {
  architecture: "Архитектура",
  ai: "ИИ",
  other: "Прочее",
};

/**
 * Палитра «Закат». Оттенки подобраны под контраст текста ≥ 4.5:1 (NFR-037):
 * белый текст только на 600–700-х оттенках, на светлых плашках — тёмный текст.
 */
export const CATEGORY_STYLE: Record<
  ArticleCategory,
  { chip: string; stripe: string; tab: string; tabActive: string }
> = {
  ai: {
    chip: "bg-gradient-to-r from-violet-600 to-fuchsia-600 text-white",
    stripe: "from-violet-500 via-fuchsia-500 to-pink-500",
    tab: "border-fuchsia-300 text-fuchsia-800 hover:bg-fuchsia-50 dark:border-fuchsia-700 dark:text-fuchsia-200 dark:hover:bg-fuchsia-950",
    tabActive: "bg-gradient-to-r from-violet-600 to-fuchsia-600 text-white border-transparent",
  },
  architecture: {
    chip: "bg-gradient-to-r from-sky-700 to-cyan-700 text-white",
    stripe: "from-sky-500 via-cyan-500 to-teal-400",
    tab: "border-sky-300 text-sky-800 hover:bg-sky-50 dark:border-sky-700 dark:text-sky-200 dark:hover:bg-sky-950",
    tabActive: "bg-gradient-to-r from-sky-700 to-cyan-700 text-white border-transparent",
  },
  other: {
    chip: "bg-gradient-to-r from-amber-300 to-orange-300 text-orange-950",
    stripe: "from-amber-400 via-orange-400 to-rose-400",
    tab: "border-orange-300 text-orange-800 hover:bg-orange-50 dark:border-orange-700 dark:text-orange-200 dark:hover:bg-orange-950",
    tabActive: "bg-gradient-to-r from-amber-300 to-orange-300 text-orange-950 border-transparent",
  },
};
