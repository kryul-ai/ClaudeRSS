"""Сервис сбора новостных источников (FR-001…FR-005, FR-008, FR-010 L1).

Сеть — асинхронно; работа с SQLite и CPU-обработка — в потоках (asyncio.to_thread), чтобы
не блокировать event loop и обработку HTTP-запросов (NFR-005).

Дедупликация: L1 по canonical_url, затем L2 по заголовку/тексту (app.dedup.l2).
Затем дешёвый скоринг (FR-054) и правила block/keep (FR-021). Вакансии — отдельной частью.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import Engine, func, update
from sqlalchemy import select as sa_select
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, or_, select

from app.core.defaults import (
    DEDUP_L1_WINDOW_DAYS,
    FETCH_CONCURRENCY,
    INITIAL_BACKFILL_DAYS,
    INITIAL_BACKFILL_MAX_ITEMS,
)
from app.db.models import Article, FetchRun, RuleHit, Source, utcnow
from app.dedup.l2 import DedupItem, L2Config, find_original
from app.ingestion.errors import FetchError
from app.ingestion.http import FeedFetcher, FetchResult
from app.ingestion.normalize import NormalizedEntry, normalize_entry
from app.ingestion.parser import ParsedFeed, parse_feed
from app.rules.engine import ArticleFacts, decide
from app.scoring.cheap import KeywordMatcher, ScoreInput, cheap_score
from app.services.rules import load_active_rules
from app.services.settings import get_interest_profile
from app.services.source_health import HealthUpdate, after_failure, after_success

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]


def _required[T](value: T | None, what: str) -> T:
    if value is None:
        raise RuntimeError(f"{what} disappeared during ingest")
    return value


@dataclass(frozen=True)
class SourceSnapshot:
    id: int
    run_id: int
    url: str
    etag: str | None
    last_modified: str | None
    language: str | None
    interval_min: int
    error_count: int


@dataclass(frozen=True)
class IngestResult:
    source_id: int
    status: str  # success | not_modified | error | skipped
    new_items: int = 0
    duplicates: int = 0
    skipped_old: int = 0
    blocked: int = 0
    error_code: str | None = None


@dataclass
class _Parsed:
    feed: ParsedFeed
    entries: list[NormalizedEntry]
    invalid: int


@dataclass
class _BatchStats:
    new_items: int = 0
    duplicates: int = 0
    blocked: int = 0
    skipped_old: int = 0
    warnings: list[str] = field(default_factory=list)


def recover_interrupted_runs(engine: Engine, now: datetime) -> int:
    """После аварийного рестарта «running» навсегда блокировал бы источник (unique-индекс)."""
    with Session(engine) as session:
        result = session.execute(
            update(FetchRun)
            .where(col(FetchRun.status) == "running")
            .values(status="error", error_code="interrupted", finished_at=now)
        )
        session.commit()
        return int(getattr(result, "rowcount", 0) or 0)


def select_backfill(
    entries: Sequence[NormalizedEntry], cutoff: datetime, *, first_run: bool
) -> tuple[list[NormalizedEntry], int]:
    """FR-008: отбросить записи старше cutoff; в первом сборе — не больше N самых свежих."""
    fresh = [e for e in entries if e.published_at >= cutoff]
    if first_run:
        fresh.sort(key=lambda e: e.published_at, reverse=True)
        fresh = fresh[:INITIAL_BACKFILL_MAX_ITEMS]
    return fresh, len(entries) - len(fresh)


class Ingestor:
    def __init__(
        self,
        engine: Engine,
        fetcher: FeedFetcher,
        clock: Clock = utcnow,
        l2_config: L2Config | None = None,
    ) -> None:
        self._engine = engine
        self._fetcher = fetcher
        self._clock = clock
        self._l2_config = l2_config or L2Config()

    # ------------------------------------------------------------------ планирование

    def due_source_ids(self) -> list[int]:
        now = self._clock()
        with Session(self._engine) as session:
            stmt = select(Source.id).where(
                col(Source.enabled).is_(True),
                col(Source.deleted_at).is_(None),
                Source.status != "disabled",
                Source.category != "jobs",  # вакансии — отдельный конвейер (FR-110)
                Source.kind == "rss",
                or_(col(Source.next_fetch_at).is_(None), col(Source.next_fetch_at) <= now),
            )
            return [i for i in session.exec(stmt).all() if i is not None]

    async def ingest_due(self, concurrency: int = FETCH_CONCURRENCY) -> list[IngestResult]:
        ids = await asyncio.to_thread(self.due_source_ids)
        if not ids:
            return []
        semaphore = asyncio.Semaphore(concurrency)

        async def run(source_id: int) -> IngestResult:
            async with semaphore:
                return await self.ingest_source(source_id)

        results = await asyncio.gather(*(run(i) for i in ids))
        logger.info(
            "fetch cycle finished",
            extra={
                "job": "fetch_due_sources",
                "sources": len(results),
                "new_items": sum(r.new_items for r in results),
                "errors": sum(r.status == "error" for r in results),
            },
        )
        return results

    # ------------------------------------------------------------------ один источник

    async def ingest_source(self, source_id: int, trigger: str = "schedule") -> IngestResult:
        snapshot = await asyncio.to_thread(self._start_run, source_id, trigger)
        if snapshot is None:
            return IngestResult(source_id=source_id, status="skipped")

        try:
            result = await self._fetcher.fetch(
                snapshot.url, etag=snapshot.etag, last_modified=snapshot.last_modified
            )
            if result.status == "not_modified":
                await asyncio.to_thread(self._finish_not_modified, snapshot, result)
                return IngestResult(source_id=source_id, status="not_modified")
            parsed = await asyncio.to_thread(self._parse, snapshot, result)
            stats = await asyncio.to_thread(self._finish_success, snapshot, result, parsed)
        except FetchError as exc:
            await asyncio.to_thread(
                self._finish_failure, snapshot, exc.code, exc.message, exc.http_status
            )
            return IngestResult(source_id=source_id, status="error", error_code=exc.code)
        except Exception as exc:
            logger.exception("ingest failed unexpectedly", extra={"source_id": source_id})
            await asyncio.to_thread(
                self._finish_failure, snapshot, "internal_error", type(exc).__name__, None
            )
            return IngestResult(source_id=source_id, status="error", error_code="internal_error")

        return IngestResult(
            source_id=source_id,
            status="success",
            new_items=stats.new_items,
            duplicates=stats.duplicates,
            skipped_old=stats.skipped_old,
            blocked=stats.blocked,
        )

    def _start_run(self, source_id: int, trigger: str) -> SourceSnapshot | None:
        now = self._clock()
        with Session(self._engine) as session:
            source = session.get(Source, source_id)
            if source is None or source.deleted_at is not None or source.category == "jobs":
                return None
            run = FetchRun(source_id=source_id, trigger=trigger, started_at=now)
            session.add(run)
            source.last_fetched_at = now
            try:
                session.commit()
            except IntegrityError:  # сбор этого источника уже идёт (FR-004)
                session.rollback()
                return None
            return SourceSnapshot(
                id=_required(source.id, "source.id"),
                run_id=_required(run.id, "fetch_run.id"),
                url=source.url,
                etag=source.etag,
                last_modified=source.last_modified,
                language=source.language,
                interval_min=source.fetch_interval_min,
                error_count=source.error_count,
            )

    def _parse(self, snapshot: SourceSnapshot, result: FetchResult) -> _Parsed:
        feed = parse_feed(
            result.content, base_url=result.final_url, content_type=result.content_type
        )
        fetched_at = self._clock()
        entries: list[NormalizedEntry] = []
        invalid = 0
        for raw in feed.entries:
            entry = normalize_entry(
                raw,
                fetched_at=fetched_at,
                feed_language=feed.language,
                source_language=snapshot.language,
            )
            if entry is None:
                invalid += 1
            else:
                entries.append(entry)
        return _Parsed(feed=feed, entries=entries, invalid=invalid)

    def _finish_success(
        self, snapshot: SourceSnapshot, result: FetchResult, parsed: _Parsed
    ) -> _BatchStats:
        now = self._clock()
        with Session(self._engine) as session:
            source = _required(session.get(Source, snapshot.id), "source")
            run = _required(session.get(FetchRun, snapshot.run_id), "fetch_run")

            stats = self._store_entries(session, source, parsed.entries, now)
            if parsed.feed.warning:
                stats.warnings.append(f"feed: {parsed.feed.warning}")
            if parsed.invalid:
                stats.warnings.append(f"{parsed.invalid} entries without URL skipped")

            source.etag = result.etag
            source.last_modified = result.last_modified
            source.last_success_at = now
            source.last_error = None
            self._apply_health(source, after_success(now, source.fetch_interval_min), now)

            run.status = "success"
            run.http_status = result.http_status
            run.new_items = stats.new_items
            run.duplicates = stats.duplicates
            run.blocked = stats.blocked
            run.skipped_old = stats.skipped_old
            run.duration_ms = result.duration_ms
            run.warning = "; ".join(stats.warnings)[:2000] or None
            run.finished_at = now
            session.commit()
            return stats

    def _store_entries(
        self, session: Session, source: Source, entries: list[NormalizedEntry], now: datetime
    ) -> _BatchStats:
        source_id = _required(source.id, "source.id")
        stats = _BatchStats()
        first_run = source.last_success_at is None or source.backfill_cutoff_at is None
        if first_run:
            source.backfill_cutoff_at = now - timedelta(days=INITIAL_BACKFILL_DAYS)
        cutoff = _required(source.backfill_cutoff_at, "source.backfill_cutoff_at")
        candidates, stats.skipped_old = select_backfill(entries, cutoff, first_run=first_run)

        unique: dict[str, NormalizedEntry] = {}
        for entry in candidates:  # одинаковый guid дважды в одной ленте — берём первый
            unique.setdefault(entry.guid, entry)
        if not unique:
            return stats

        existing_guids = set(
            session.exec(
                select(Article.guid).where(
                    Article.source_id == source_id, col(Article.guid).in_(list(unique))
                )
            ).all()
        )
        new_entries = [e for g, e in unique.items() if g not in existing_guids]
        if not new_entries:
            return stats

        # L1 (FR-010): тот же canonical_url уже есть в окне 30 дней → дубль самой ранней статьи.
        window_start = now - timedelta(days=DEDUP_L1_WINDOW_DAYS)
        originals: dict[str, Article] = {}
        for article in session.exec(
            select(Article)
            .where(
                col(Article.canonical_url).in_({e.canonical_url for e in new_entries}),
                col(Article.duplicate_of_id).is_(None),
                col(Article.fetched_at) >= window_start,
            )
            .order_by(col(Article.fetched_at), col(Article.id))
        ).all():
            originals.setdefault(article.canonical_url, article)

        # L2 (FR-011): пул — оригиналы (не дубли) в окне вокруг дат пачки + принятые из пачки.
        pool, pool_articles = self._l2_pool(session, new_entries)

        # Скоринг (FR-054) и правила (FR-021) — до L3 и LLM; профиль и правила — раз на пачку.
        profile = get_interest_profile(session, source.user_id)
        matcher = KeywordMatcher.from_keywords(profile.keywords)
        rules = load_active_rules(session, source.user_id)
        pending_hits: list[tuple[Article, int, str]] = []

        category = source.category if source.category != "jobs" else "other"
        intra_source = 0
        for index, entry in enumerate(sorted(new_entries, key=lambda e: e.published_at)):
            original = originals.get(entry.canonical_url)
            article = Article(
                source_id=source_id,
                guid=entry.guid,
                url=entry.url,
                canonical_url=entry.canonical_url,
                title=entry.title,
                title_normalized=entry.title_normalized,
                author=entry.author,
                content_text=entry.content_text or None,
                excerpt=entry.excerpt,
                content_hash=entry.content_hash,
                simhash=entry.simhash,
                feed_tags=entry.feed_tags,
                language=entry.language,
                category=category,
                published_at=entry.published_at,
                published_estimated=entry.published_estimated,
                fetched_at=now,
            )
            score = cheap_score(
                ScoreInput(
                    title=entry.title,
                    text=entry.content_text,
                    tags=entry.feed_tags,
                    source_weight=source.weight,
                    published_at=entry.published_at,
                ),
                profile,
                matcher,
                now,
            )
            article.base_score = score
            article.relevance_score = score  # до LLM-скоринга (итерация 2) итог = дешёвый
            if original is not None:
                if original.id is None:
                    session.flush()
                article.duplicate_of_id = original.id
                article.dedup_level = "L1"
                stats.duplicates += 1
                if original.source_id == source_id:
                    intra_source += 1  # FR-012: аномалия фида
                session.add(article)
                continue

            item = DedupItem(
                key=-(index + 1),  # временный ключ: id появится после flush
                source_id=source_id,
                title_normalized=entry.title_normalized,
                simhash=entry.simhash,
                content_hash=entry.content_hash,
                text_chars=len(entry.content_text),
                published_at=entry.published_at,
            )
            match = find_original(item, pool, self._l2_config)
            if match is not None:
                candidate, _reason = match
                if candidate.key > 0:
                    article.duplicate_of_id = candidate.key
                else:
                    batch_original = pool_articles[candidate.key]
                    if batch_original.id is None:
                        session.flush()
                    article.duplicate_of_id = batch_original.id
                article.dedup_level = "L2"
                stats.duplicates += 1
                if candidate.source_id == source_id:
                    intra_source += 1
            else:
                originals[entry.canonical_url] = article
                pool.append(item)
                pool_articles[item.key] = article
                decision = decide(self._facts(article, entry, source), rules)
                article.visibility = decision.visibility
                article.blocked_reason = decision.blocked_reason
                article.blocked_by_rule_id = decision.blocked_by_rule_id
                pending_hits.extend((article, rule_id, action) for rule_id, action in decision.hits)
                if decision.visibility == "blocked":
                    stats.blocked += 1
                else:
                    stats.new_items += 1
            session.add(article)

        if pending_hits:  # FR-023: журнал срабатываний (нужны id статей)
            session.flush()
            for hit_article, rule_id, action in pending_hits:
                session.add(
                    RuleHit(
                        rule_id=rule_id,
                        article_id=_required(hit_article.id, "article.id"),
                        action=action,
                        created_at=now,
                    )
                )

        if intra_source:
            stats.warnings.append(f"intra_source_duplicate: {intra_source}")
        return stats

    @staticmethod
    def _facts(article: Article, entry: NormalizedEntry, source: Source) -> ArticleFacts:
        return ArticleFacts(
            source_id=article.source_id,
            title=entry.title,
            url=entry.url,
            content=entry.content_text,
            author=entry.author,
            category=article.category,
            tags=tuple(entry.feed_tags),
            source_name=source.name,
            language=entry.language,
            relevance_score=article.base_score,
        )

    def _l2_pool(
        self, session: Session, entries: Sequence[NormalizedEntry]
    ) -> tuple[list[DedupItem], dict[int, Article]]:
        window = self._l2_config.window
        low = min(e.published_at for e in entries) - window
        high = max(e.published_at for e in entries) + window
        rows = session.execute(
            sa_select(
                col(Article.id),
                col(Article.source_id),
                col(Article.title_normalized),
                col(Article.simhash),
                col(Article.content_hash),
                func.length(func.coalesce(col(Article.content_text), "")),
                col(Article.published_at),
            )
            .where(
                col(Article.duplicate_of_id).is_(None),
                col(Article.published_at) >= low,
                col(Article.published_at) <= high,
            )
            .order_by(col(Article.fetched_at), col(Article.id))
        ).all()
        pool = [
            DedupItem(
                key=row[0],
                source_id=row[1],
                title_normalized=row[2],
                simhash=row[3],
                content_hash=row[4],
                text_chars=int(row[5] or 0),
                published_at=row[6],
            )
            for row in rows
        ]
        return pool, {}

    def _finish_not_modified(self, snapshot: SourceSnapshot, result: FetchResult) -> None:
        now = self._clock()
        with Session(self._engine) as session:
            source = _required(session.get(Source, snapshot.id), "source")
            run = _required(session.get(FetchRun, snapshot.run_id), "fetch_run")
            source.last_success_at = now
            source.last_error = None
            self._apply_health(source, after_success(now, source.fetch_interval_min), now)
            run.status = "not_modified"
            run.http_status = result.http_status
            run.duration_ms = result.duration_ms
            run.finished_at = now
            session.commit()

    def _finish_failure(
        self, snapshot: SourceSnapshot, code: str, message: str, http_status: int | None
    ) -> None:
        now = self._clock()
        with Session(self._engine) as session:
            source = _required(session.get(Source, snapshot.id), "source")
            run = _required(session.get(FetchRun, snapshot.run_id), "fetch_run")
            health = after_failure(now, source.error_count, source.fetch_interval_min)
            self._apply_health(source, health, now)
            source.last_error = f"{code}: {message}"[:2000]
            source.last_error_at = now
            run.status = "error"
            run.error_code = code
            run.error = message[:2000]
            run.http_status = http_status
            run.finished_at = now
            run.duration_ms = int((now - run.started_at).total_seconds() * 1000)
            session.commit()
        logger.warning(
            "source fetch failed",
            extra={"source_id": snapshot.id, "error_code": code, "status": health.status},
        )

    @staticmethod
    def _apply_health(source: Source, health: HealthUpdate, now: datetime) -> None:
        source.status = health.status
        source.error_count = health.error_count
        source.next_fetch_at = health.next_fetch_at
        source.disabled_reason = health.disabled_reason
        source.updated_at = now
