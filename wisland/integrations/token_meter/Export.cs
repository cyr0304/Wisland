using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;

namespace CodexTokenMeter
{
    internal static class Export
    {
        private static int Main(string[] args)
        {
            Console.OutputEncoding = new UTF8Encoding(false);
            string root = args.Length == 1 ? args[0] : Environment.GetEnvironmentVariable("CODEX_HOME");
            if (String.IsNullOrWhiteSpace(root))
                root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".codex");
            var meter = new UsageMonitor(root);
            var json = new JavaScriptSerializer();
            while (Console.ReadLine() != null)
            {
                try
                {
                    var now = DateTimeOffset.Now;
                    var today = now.LocalDateTime.Date;
                    var snapshot = meter.Scan(now);
                    var week = UsagePeriods.Sum(snapshot.Days, UsagePeriods.Start(today, UsageScope.Week), UsageScope.Week);
                    var month = UsagePeriods.Sum(snapshot.Days, UsagePeriods.Start(today, UsageScope.Month), UsageScope.Month);
                    var recent = snapshot.Sessions.FirstOrDefault();
                    Console.WriteLine(json.Serialize(new {
                        found = snapshot.SourceExists,
                        issues = snapshot.ReadIssues,
                        asOf = UsagePeriods.Label(today, UsageScope.Day),
                        days = snapshot.Days.Select(day => new {
                            date = UsagePeriods.Label(day.Date, UsageScope.Day),
                            total = day.Usage.Total,
                            priceUsd = day.Cost.Dollars,
                            unpricedTokens = day.Cost.UnpricedTokens
                        }).ToArray(),
                        today = Counters(snapshot.Today, snapshot.TodayCost),
                        week = Counters(week.Usage, week.Cost),
                        month = Counters(month.Usage, month.Cost),
                        lifetime = Counters(snapshot.Lifetime, snapshot.LifetimeCost),
                        recent = recent == null ? null : Counters(recent.Lifetime, recent.LifetimeCost),
                        live = new {
                            available = recent != null,
                            outputRate = UsageMonitor.OutputRate(snapshot.Recent),
                            priceUsd = snapshot.TodayCost.Dollars,
                            unpricedTokens = snapshot.TodayCost.UnpricedTokens
                        }
                    }));
                }
                catch (Exception error)
                {
                    Console.WriteLine(json.Serialize(new { error = error.GetType().Name }));
                }
            }
            return 0;
        }

        private static object Counters(Tokens value, ApiCost cost)
        {
            return new { total = value.Total, input = value.Input, output = value.Output, cached = value.Cached,
                         priceUsd = cost.Dollars, unpricedTokens = cost.UnpricedTokens };
        }
    }
}
