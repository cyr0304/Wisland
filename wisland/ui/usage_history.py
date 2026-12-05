"""Date ranges and display data for the Codex usage dashboard."""
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import accumulate
from math import isfinite
from typing import NamedTuple

ACTIVITY_WEEKS = 42
ONE_DAY = timedelta(days=1)
TOKEN_UNITS = ("", "K", "M", "B", "T", "Q")


@dataclass(frozen=True)
class DayUsage:
    date: date
    total: int = 0
    price: float = 0
    unpriced: int = 0


class UsageHistory:
    def __init__(self, snapshot):
        self.today = date.fromisoformat(snapshot["asOf"]) if "asOf" in snapshot else date.today()
        self.available = "days" in snapshot
        daily = {day.date: day for day in (
            DayUsage(date.fromisoformat(row["date"]), row["total"], row["priceUsd"], row["unpricedTokens"])
            for row in snapshot.get("days", ())
        )}
        recent_start = self.today - timedelta(days=29)
        recent_dates = (recent_start + offset * ONE_DAY for offset in range(30))
        self.recent = tuple(daily.get(day, DayUsage(day)) for day in recent_dates)
        self.month = (sum(day.total for day in self.recent), sum(day.price for day in self.recent),
                      sum(day.unpriced for day in self.recent))

        this_monday = self.today - timedelta(days=self.today.weekday())
        start = this_monday - timedelta(weeks=ACTIVITY_WEEKS - 1)
        dates = (start + offset * ONE_DAY for offset in range((self.today - start).days + 1))
        self.calendar = tuple(daily.get(day, DayUsage(day)) for day in dates)
        self.weekly = tuple(DayUsage(self.calendar[index].date, sum(day.total for day in self.calendar[index:index + 7]))
                            for index in range(0, len(self.calendar), 7))
        earlier = sum(day.total for day in daily.values() if day.date < start)
        totals = accumulate((week.total for week in self.weekly), initial=earlier)
        next(totals)
        self.cumulative = tuple(DayUsage(week.date, total) for week, total in zip(self.weekly, totals))


def compact_number(value, decimals=0):
    unit = 0
    while unit < len(TOKEN_UNITS) - 1 and (value >= 1000 or (unit and round(value, 2) == 1000)):
        value /= 1000
        unit += 1
    precision = 2 if unit else decimals
    number = f"{value:.{precision}f}"
    if precision:
        number = number.rstrip("0").rstrip(".")
    return number + TOKEN_UNITS[unit]


def estimate_text(total, dollars, unpriced):
    if unpriced > 0 and unpriced == total:
        return "—"
    price = "<$0.01" if 0 < dollars < 0.01 else f"${dollars:,.2f}"
    return f"{price}*" if unpriced else price


class QuotaWindow(NamedTuple):
    remaining: float | None
    resets_at: int | None


class QuotaSummary(NamedTuple):
    week: QuotaWindow
    five_hour: QuotaWindow
    plan: str
    credits: str
    reset_credits: int | None


def _quota_window(codex, duration_minutes):
    window = next((value for key in ("primary", "secondary")
                   if (value := codex.get(key)) and value.get("windowDurationMins") == duration_minutes), {})
    used = window.get("usedPercent")
    remaining = 100 - min(100, max(0, used)) if isinstance(used, (float, int)) and isfinite(used) else None
    reset = window.get("resetsAt")
    return QuotaWindow(remaining, reset if isinstance(reset, int) and reset > 0 else None)


def quota_summary(result):
    default = result.get("rateLimits") or {}
    codex = (result.get("rateLimitsByLimitId") or {}).get("codex") or default
    plan = codex.get("planType") or default.get("planType")
    if plan:
        plan = {"prolite": "Pro Lite", "pro_lite": "Pro Lite", "proplus": "Pro Plus",
                "pro_plus": "Pro Plus", "pro5x": "Pro 5x", "pro_5x": "Pro 5x",
                "pro20x": "Pro 20x", "pro_20x": "Pro 20x"}.get(plan.lower(), plan.replace("_", " ").title())
    credits = codex.get("credits") or default.get("credits") or {}
    balance = credits.get("balance")
    reset_credits = (result.get("rateLimitResetCredits") or {}).get("availableCount")
    return QuotaSummary(_quota_window(codex, 10080), _quota_window(codex, 300), plan or "—",
                        "不限" if credits.get("unlimited") else str(balance) if balance is not None else "—",
                        reset_credits if type(reset_credits) is int and reset_credits >= 0 else None)
