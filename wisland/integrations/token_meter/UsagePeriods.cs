using System;
using System.Collections.Generic;
using System.Globalization;

namespace CodexTokenMeter
{
    internal enum UsageScope { Day, Week, Month, Session }

    internal static class UsagePeriods
    {
        public static DateTime Start(DateTime date, UsageScope scope)
        {
            if (scope == UsageScope.Week) return date.Date.AddDays(-(((int)date.DayOfWeek + 6) % 7));
            if (scope == UsageScope.Month) return new DateTime(date.Year, date.Month, 1);
            return date.Date;
        }

        public static DateTime Next(DateTime start, UsageScope scope)
        {
            if (scope == UsageScope.Month) return start.AddMonths(1);
            return start.AddDays(scope == UsageScope.Week ? 7 : 1);
        }

        public static string Label(DateTime start, UsageScope scope)
        {
            var invariant = CultureInfo.InvariantCulture;
            if (scope == UsageScope.Month) return start.ToString("yyyy-MM", invariant);
            string date = start.ToString("yyyy-MM-dd", invariant);
            if (scope != UsageScope.Week) return date;
            var end = start.AddDays(6);
            return date + " ~ " + end.ToString(end.Year == start.Year ? "MM-dd" : "yyyy-MM-dd", invariant);
        }

        public static DailyUsage Sum(IEnumerable<DailyUsage> days, DateTime start, UsageScope scope)
        {
            var result = new DailyUsage { Date = start };
            var end = Next(start, scope);
            foreach (DailyUsage day in days)
            {
                if (day.Date < start || day.Date >= end) continue;
                result.Usage += day.Usage;
                result.Cost += day.Cost;
                result.Timing += day.Timing;
            }
            return result;
        }

        public static Dictionary<DateTime, DailyUsage> Rollup(IEnumerable<DailyUsage> days, UsageScope scope)
        {
            var groups = new Dictionary<DateTime, DailyUsage>();
            foreach (DailyUsage day in days)
            {
                DateTime start = Start(day.Date, scope);
                DailyUsage period;
                groups.TryGetValue(start, out period);
                groups[start] = new DailyUsage { Date = start, Usage = period.Usage + day.Usage, Cost = period.Cost + day.Cost,
                    Timing = period.Timing + day.Timing };
            }
            return groups;
        }
    }
}
