"""QML-ready read facade for VG VISTA inspection history.

The production report database remains owned by :class:`ReportStore`.  This
module only resolves operator-facing date ranges and serializes its read model
into ordinary Python values that PySide can safely expose as QVariant maps and
lists.  It deliberately contains no Qt dependency, so it is also suitable for
exports, API endpoints, and focused unit tests.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Optional

from hmi_app.core.report_store import ReportStore
from hmi_app.vista_localization import JalaliDate, gregorian_to_jalali, jalali_to_gregorian


@dataclass(frozen=True)
class ReportRange:
    """An inclusive-start, exclusive-end report period."""

    key: str
    start: datetime
    end: datetime
    granularity: str
    label: str

    def as_dict(self) -> dict[str, str]:
        return {
            "key": self.key,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "granularity": self.granularity,
            "label": self.label,
        }


class VistaReportsFacade:
    """Build a complete, QML-friendly report dashboard from ``ReportStore``.

    ``snapshot`` is the primary API.  Its return value contains a resolved
    range, totals, coloured failure rows, signed detail, timeline buckets, and
    newest-first per-glass history.  Stored inspection data is never mutated.
    """

    ALL_RECIPES = "All recipes"
    RANGE_ALIASES = {
        "today": "today",
        "daily": "today",
        "day": "today",
        "week": "week",
        "weekly": "week",
        "month": "month",
        "monthly": "month",
        "year": "year",
        "yearly": "year",
        "custom": "custom",
        "custom range": "custom",
        "custom_range": "custom",
    }
    TIMELINE_COLORS = {
        "PASS": "#38D27B",
        "BASEPLATE NOT FOUND": "#80461B",
        "X": "#D2042D",
        "Y": "#E97451",
        "ANGLE": "#A63D68",
        "OTHER FAIL": "#B24C63",
    }

    def __init__(self, report_store: ReportStore) -> None:
        self._report_store = report_store

    @property
    def report_store(self) -> ReportStore:
        """Underlying durable store, exposed for diagnostics only."""
        return self._report_store

    def available_recipes(self, configured_recipes: Iterable[str] = ()) -> list[str]:
        """Return a stable filter list, including recipes with no history yet."""
        names: list[str] = []
        for source in (configured_recipes, self._report_store.available_recipes()):
            for name in source:
                cleaned = str(name or "").strip()
                if cleaned and cleaned not in names:
                    names.append(cleaned)
        return [self.ALL_RECIPES, *sorted(names, key=str.casefold)]

    def resolve_range(
        self,
        range_key: str = "today",
        *,
        custom_start: date | datetime | str | None = None,
        custom_end: date | datetime | str | None = None,
        week_start: int = 0,
        calendar_system: str = "gregorian",
        now: datetime | None = None,
    ) -> ReportRange:
        """Resolve a named period into local, database-compatible boundaries.

        ``week_start`` follows ``datetime.weekday`` (Monday is 0; Saturday is
        5).  A custom range is date-inclusive at both ends, so its returned
        ``end`` is midnight on the day after the requested end date.
        """
        key = self._normalise_range_key(range_key)
        current = now or datetime.now()
        current_day = current.date()
        safe_week_start = self._safe_week_start(week_start)
        use_jalali_calendar = str(calendar_system or "").strip().casefold() == "jalali"

        if key == "today":
            start = datetime.combine(current_day, time.min)
            end = start + timedelta(days=1)
            return ReportRange(key, start, end, "hour", f"Today · {self._long_date(start)}")

        if key == "week":
            start_day = current_day - timedelta(
                days=(current_day.weekday() - safe_week_start) % 7
            )
            start = datetime.combine(start_day, time.min)
            end = start + timedelta(days=7)
            last_day = end - timedelta(days=1)
            return ReportRange(
                key,
                start,
                end,
                "day",
                f"Week · {self._short_date(start)} – {self._short_date(last_day)}",
            )

        if key == "month":
            if use_jalali_calendar:
                start, end = self._jalali_month_bounds(current_day)
                return ReportRange(key, start, end, "week", "This month")
            start = datetime(current_day.year, current_day.month, 1)
            end = self._next_month(start)
            # A monthly view groups into calendar weeks, matching the mature
            # Widgets dashboard and avoiding an unreadable 31-column chart.
            return ReportRange(key, start, end, "week", start.strftime("%B %Y"))

        if key == "year":
            if use_jalali_calendar:
                start, end = self._jalali_year_bounds(current_day)
                return ReportRange(key, start, end, "month", "This year")
            start = datetime(current_day.year, 1, 1)
            end = datetime(current_day.year + 1, 1, 1)
            return ReportRange(key, start, end, "month", str(current_day.year))

        start_day = self._coerce_date(custom_start, field_name="custom_start")
        end_day = self._coerce_date(custom_end, field_name="custom_end")
        if end_day < start_day:
            start_day, end_day = end_day, start_day
        start = datetime.combine(start_day, time.min)
        end = datetime.combine(end_day + timedelta(days=1), time.min)
        span_days = (end - start).days
        granularity = self._custom_granularity(span_days)
        return ReportRange(
            key,
            start,
            end,
            granularity,
            f"Custom · {self._short_date(start)} – {self._short_date(end_day)}",
        )

    def snapshot(
        self,
        range_key: str = "today",
        *,
        recipe: str | None = None,
        custom_start: date | datetime | str | None = None,
        custom_end: date | datetime | str | None = None,
        week_start: int = 0,
        calendar_system: str = "gregorian",
        configured_recipes: Iterable[str] = (),
        history_limit: int = 250,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return all data required by the production Reports screen.

        ``recipe`` may be ``None`` or ``"All recipes"`` to include every
        recipe.  ``history_limit`` prevents an ever-growing local database
        from becoming an oversized QML model; the response tells the caller
        when older records remain available.
        """
        period = self.resolve_range(
            range_key,
            custom_start=custom_start,
            custom_end=custom_end,
            week_start=week_start,
            calendar_system=calendar_system,
            now=now,
        )
        recipe_filter = self._recipe_filter(recipe)
        summary = self._report_store.summary(
            start=period.start,
            end=period.end,
            recipe=recipe_filter,
        )
        causes = self._report_store.failure_causes(
            start=period.start,
            end=period.end,
            recipe=recipe_filter,
        )
        breakdown = self._report_store.failure_breakdown(
            start=period.start,
            end=period.end,
            recipe=recipe_filter,
        )
        raw_timeline = self._report_store.time_buckets(
            start=period.start,
            end=period.end,
            recipe=recipe_filter,
            granularity=period.granularity,
            week_start=self._safe_week_start(week_start),
            bucket_boundaries=self._calendar_bucket_boundaries(
                period,
                calendar_system=calendar_system,
            ),
        )
        events = self._report_store.inspection_events(
            start=period.start,
            end=period.end,
            recipe=recipe_filter,
        )
        limit = max(1, min(int(history_limit), 1000))
        selected_recipe = recipe_filter or self.ALL_RECIPES

        return {
            "range": period.as_dict(),
            "recipe": selected_recipe,
            "recipes": self.available_recipes(configured_recipes),
            "summary": {
                "total": int(summary.get("total", 0)),
                "pass": int(summary.get("pass", 0)),
                "fail": int(summary.get("fail", 0)),
                "pass_rate": round(float(summary.get("pass_rate", 0.0)), 1),
            },
            "timeline_categories": self.timeline_categories(),
            "failure_causes": self._serialise_causes(causes),
            "failure_breakdown": self._serialise_breakdown(breakdown),
            "timeline": self._serialise_timeline(raw_timeline, period),
            "events": [self._serialise_event(event) for event in events[:limit]],
            "history_total": len(events),
            "history_truncated": len(events) > limit,
        }

    @classmethod
    def timeline_categories(cls) -> list[dict[str, str]]:
        """Return the fixed legend and colour contract for stacked columns."""
        return [
            {"key": category, "label": category, "color": cls.TIMELINE_COLORS[category]}
            for category in ReportStore.TIMELINE_CATEGORIES
        ]

    @classmethod
    def _normalise_range_key(cls, value: str) -> str:
        key = str(value or "today").strip().lower().replace("-", "_")
        key = key.replace("_", " ")
        try:
            return cls.RANGE_ALIASES[key]
        except KeyError as exc:
            allowed = ", ".join(("today", "week", "month", "year", "custom"))
            raise ValueError(f"Unsupported report range '{value}'. Use one of: {allowed}.") from exc

    @staticmethod
    def _safe_week_start(value: int) -> int:
        try:
            return int(value) % 7
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _next_month(value: datetime) -> datetime:
        if value.month == 12:
            return datetime(value.year + 1, 1, 1)
        return datetime(value.year, value.month + 1, 1)

    @staticmethod
    def _jalali_month_bounds(current_day: date) -> tuple[datetime, datetime]:
        """Return Gregorian query bounds for the current Solar Hijri month."""

        current = gregorian_to_jalali(current_day)
        start_day = jalali_to_gregorian(JalaliDate(current.year, current.month, 1))
        next_month = (
            JalaliDate(current.year + 1, 1, 1)
            if current.month == 12
            else JalaliDate(current.year, current.month + 1, 1)
        )
        end_day = jalali_to_gregorian(next_month)
        return datetime.combine(start_day, time.min), datetime.combine(end_day, time.min)

    @staticmethod
    def _jalali_year_bounds(current_day: date) -> tuple[datetime, datetime]:
        """Return Gregorian query bounds for the current Solar Hijri year."""

        current = gregorian_to_jalali(current_day)
        start_day = jalali_to_gregorian(JalaliDate(current.year, 1, 1))
        end_day = jalali_to_gregorian(JalaliDate(current.year + 1, 1, 1))
        return datetime.combine(start_day, time.min), datetime.combine(end_day, time.min)

    @staticmethod
    def _calendar_bucket_boundaries(
        period: ReportRange,
        *,
        calendar_system: str,
    ) -> Optional[list[datetime]]:
        """Align yearly chart columns to Solar Hijri months when requested."""

        if (
            str(calendar_system or "").strip().casefold() != "jalali"
            or period.granularity != "month"
        ):
            return None

        boundaries: list[datetime] = []
        cursor = period.start
        while cursor < period.end:
            boundaries.append(cursor)
            current = gregorian_to_jalali(cursor.date())
            next_month = (
                JalaliDate(current.year + 1, 1, 1)
                if current.month == 12
                else JalaliDate(current.year, current.month + 1, 1)
            )
            cursor = datetime.combine(jalali_to_gregorian(next_month), time.min)
        boundaries.append(period.end)
        return boundaries

    @staticmethod
    def _long_date(value: date | datetime) -> str:
        return value.strftime("%b %d, %Y")

    @staticmethod
    def _short_date(value: date | datetime) -> str:
        return value.strftime("%b %d, %Y")

    @staticmethod
    def _coerce_date(value: date | datetime | str | None, *, field_name: str) -> date:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            text = value.strip()
            if text:
                try:
                    return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
                except ValueError:
                    try:
                        return date.fromisoformat(text)
                    except ValueError:
                        pass
        raise ValueError(f"{field_name} must be an ISO date (YYYY-MM-DD).")

    @staticmethod
    def _custom_granularity(span_days: int) -> str:
        if span_days <= 1:
            return "hour"
        if span_days <= 31:
            return "day"
        if span_days <= 183:
            return "week"
        return "month"

    @classmethod
    def _recipe_filter(cls, value: str | None) -> str | None:
        cleaned = str(value or "").strip()
        return None if not cleaned or cleaned == cls.ALL_RECIPES else cleaned

    @classmethod
    def _cause_category(cls, label: str) -> str:
        normalised = str(label or "").replace(" OFFSET", "").strip().upper()
        labels = [part.strip() for part in normalised.split("+") if part.strip()]
        for category in ("BASEPLATE NOT FOUND", "X", "Y", "ANGLE"):
            if any(
                item == category or item.startswith(category + " ")
                for item in labels
            ):
                return category
        return "OTHER FAIL"

    @classmethod
    def _cause_color(cls, label: str) -> str:
        return cls.TIMELINE_COLORS[cls._cause_category(label)]

    @classmethod
    def _serialise_causes(cls, causes: dict[str, int]) -> list[dict[str, Any]]:
        return [
            {
                "label": label,
                "count": int(count),
                "category": cls._cause_category(label),
                "color": cls._cause_color(label),
            }
            for label, count in sorted(causes.items(), key=lambda item: (-item[1], item[0].casefold()))
        ]

    @classmethod
    def _serialise_breakdown(
        cls, breakdown: dict[str, dict[str, int]]
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for label, values in breakdown.items():
            zero = int(values.get("zero", 0))
            other = int(values.get("other", 0))
            rows.append(
                {
                    "label": label,
                    "category": cls._cause_category(label),
                    "color": cls._cause_color(label),
                    "positive": int(values.get("positive", 0)),
                    "negative": int(values.get("negative", 0)),
                    "zero": zero,
                    "other": other,
                    "zero_other": zero + other,
                    "total": int(values.get("total", 0)),
                }
            )
        return sorted(rows, key=lambda row: (-row["total"], row["label"].casefold()))

    @staticmethod
    def _serialise_timeline(
        rows: list[dict[str, Any]], period: ReportRange
    ) -> list[dict[str, Any]]:
        timeline: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            bucket = row.get("bucket")
            if not isinstance(bucket, datetime):
                continue
            next_bucket = (
                rows[index + 1].get("bucket")
                if index + 1 < len(rows)
                else period.end
            )
            if not isinstance(next_bucket, datetime):
                next_bucket = period.end
            segments = {
                category: int((row.get("segments") or {}).get(category, 0))
                for category in ReportStore.TIMELINE_CATEGORIES
            }
            timeline.append(
                {
                    "start": bucket.isoformat(),
                    "end": next_bucket.isoformat(),
                    "label": str(row.get("label") or ""),
                    "total": int(row.get("total", 0)),
                    "pass": int(row.get("pass", 0)),
                    "fail": int(row.get("fail", 0)),
                    "pass_rate": round(float(row.get("pass_rate", 0.0)), 1),
                    "segments": segments,
                }
            )
        return timeline

    @classmethod
    def _serialise_event(cls, event: dict[str, Any]) -> dict[str, Any]:
        timestamp = event.get("timestamp")
        if isinstance(timestamp, datetime):
            timestamp_iso = timestamp.isoformat()
            timestamp_text = timestamp.strftime("%Y-%m-%d %H:%M:%S")
        else:
            timestamp_iso = str(event.get("timestamp_text") or "")
            timestamp_text = timestamp_iso
        result = str(event.get("result") or "").upper()
        cause = str(event.get("cause") or "").strip()
        return {
            "id": int(event.get("id", 0)),
            "timestamp": timestamp_iso,
            "timestamp_text": timestamp_text,
            "recipe": str(event.get("recipe") or ""),
            "result": result,
            "result_color": cls.TIMELINE_COLORS["PASS"] if result == "PASS" else "#FF6673",
            "cause": cause,
            "cause_category": cls._cause_category(cause),
            "cause_color": cls._cause_color(cause),
        }
