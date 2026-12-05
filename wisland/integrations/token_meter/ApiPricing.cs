using System;
using System.Collections.Generic;

namespace CodexTokenMeter
{
    internal struct ApiCost
    {
        public decimal Dollars;
        public long UnpricedTokens;

        public static ApiCost operator +(ApiCost a, ApiCost b)
        {
            return new ApiCost { Dollars = a.Dollars + b.Dollars, UnpricedTokens = a.UnpricedTokens + b.UnpricedTokens };
        }
    }

    internal static class ApiPricing
    {
        public const string CheckedOn = "2026-11-18";
        private const long LongContextThreshold = 272000;
        private const decimal Million = 1000000m;

        private static readonly Dictionary<string, Rates> Standard = new Dictionary<string, Rates>(StringComparer.OrdinalIgnoreCase)
        {
            { "gpt-6.2-astra", new Rates(8m, 0.40m, 40m) },
            { "gpt-6.2-sol", new Rates(2m, 0.10m, 10m) },
            { "gpt-6.1-sol", new Rates(2m, 0.10m, 10m) },
            { "gpt-6.1-terra", new Rates(1m, 0.05m, 5m) },
            { "gpt-6-astra", new Rates(10m, 1m, 50m) },
            { "gpt-6-luna", new Rates(0.10m, 0.01m, 0.50m) },
            { "gpt-5.6-terra", new Rates(2m, 0.20m, 12m) }
        };

        public static ApiCost Estimate(string provider, string model, Tokens increment, Tokens? request)
        {
            Rates rates;
            if (!String.Equals(provider, "openai", StringComparison.OrdinalIgnoreCase) ||
                model == null || !Standard.TryGetValue(model, out rates) ||
                !request.HasValue || !increment.SameCounters(request.Value))
                return new ApiCost { UnpricedTokens = increment.Total };

            Tokens usage = request.Value;
            // A local context-size estimate can contain a total without actual input/output counts.
            if (usage.Total < usage.Input || usage.Total - usage.Input != usage.Output ||
                usage.Cached > usage.Input || usage.CacheWrite > usage.Input - usage.Cached)
                return new ApiCost { UnpricedTokens = increment.Total };

            long uncached = usage.Input - usage.Cached - usage.CacheWrite;
            decimal inputCost = uncached * rates.Input + usage.Cached * rates.Cached + usage.CacheWrite * rates.Input * 1.25m;
            decimal outputCost = usage.Output * rates.Output;
            if (usage.Input > LongContextThreshold)
            {
                inputCost *= 2m;
                outputCost *= 1.5m;
            }
            return new ApiCost { Dollars = (inputCost + outputCost) / Million };
        }

        private struct Rates
        {
            public readonly decimal Input, Cached, Output;

            public Rates(decimal input, decimal cached, decimal output)
            {
                Input = input;
                Cached = cached;
                Output = output;
            }
        }
    }
}
