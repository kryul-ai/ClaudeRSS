// Отображение дат в часовом поясе приложения (APP_TIMEZONE, A-27).
const TIME_ZONE = "Europe/Moscow";

const absolute = new Intl.DateTimeFormat("ru-RU", {
  day: "numeric",
  month: "long",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: TIME_ZONE,
});

const relative = new Intl.RelativeTimeFormat("ru", { numeric: "auto" });

export function formatAbsolute(iso: string): string {
  return absolute.format(new Date(iso));
}

/** «5 минут назад», «3 часа назад», «вчера»… Вызывать только при рендере на запрос. */
export function formatRelative(iso: string, now: Date): string {
  const diffSeconds = Math.round((new Date(iso).getTime() - now.getTime()) / 1000);
  const abs = Math.abs(diffSeconds);
  if (abs < 60) return "только что";
  if (abs < 3600) return relative.format(Math.round(diffSeconds / 60), "minute");
  if (abs < 86_400) return relative.format(Math.round(diffSeconds / 3600), "hour");
  return relative.format(Math.round(diffSeconds / 86_400), "day");
}
