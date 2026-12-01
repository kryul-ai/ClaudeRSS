import { Activity, Newspaper, Rss } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "T.RSS",
  description: "Агрегатор новостей и вакансий с AI-выжимками",
};

const NAV_LINK =
  "inline-flex items-center gap-1.5 rounded-full bg-white/90 px-3 py-1.5 text-sm font-semibold text-rose-800 shadow-sm transition hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white";

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ru" className="h-full antialiased">
      <body className="flex min-h-full flex-col">
        <header className="bg-gradient-to-r from-orange-600 via-rose-600 to-violet-700 shadow-md shadow-rose-300/40 dark:shadow-none">
          <div className="mx-auto flex w-full max-w-3xl items-center justify-between gap-4 px-4 py-3 desktop:max-w-6xl desktop:px-8">
            <Link
              href="/"
              className="flex shrink-0 items-center gap-2 text-2xl font-extrabold tracking-tight text-white drop-shadow-sm"
            >
              <span className="rounded-xl bg-white/95 p-1.5 shadow-sm">
                <Rss aria-hidden className="size-5 text-rose-600" />
              </span>
              T.RSS
            </Link>
            <nav aria-label="Основная навигация" className="flex gap-2">
              <Link href="/" className={NAV_LINK}>
                <Newspaper aria-hidden className="size-4" />
                <span className="sr-only sm:not-sr-only">Лента</span>
              </Link>
              <Link href="/status" className={NAV_LINK}>
                <Activity aria-hidden className="size-4" />
                <span className="sr-only sm:not-sr-only">Состояние</span>
              </Link>
            </nav>
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}
