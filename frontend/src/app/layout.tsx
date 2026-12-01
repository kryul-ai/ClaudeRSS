import { Activity, Rss } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "T.RSS",
  description: "Агрегатор новостей и вакансий с AI-выжимками",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ru" className="h-full antialiased">
      <body className="flex min-h-full flex-col">
        <header className="border-b border-zinc-200 dark:border-zinc-800">
          <div className="mx-auto flex w-full max-w-3xl items-center gap-6 px-4 py-3">
            <Link href="/" className="flex items-center gap-2 font-semibold">
              <Rss aria-hidden className="size-5 text-orange-500" />
              T.RSS
            </Link>
            <nav aria-label="Основная навигация" className="flex gap-4 text-sm">
              <Link href="/" className="hover:underline">
                Лента
              </Link>
              <Link href="/status" className="inline-flex items-center gap-1 hover:underline">
                <Activity aria-hidden className="size-4" />
                Состояние
              </Link>
            </nav>
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}
