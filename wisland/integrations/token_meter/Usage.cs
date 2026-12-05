using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace CodexTokenMeter
{
    internal struct Tokens
    {
        public long Input, Cached, CacheWrite, Output, Total;

        public static Tokens operator +(Tokens a, Tokens b)
        {
            return new Tokens { Input = a.Input + b.Input, Cached = a.Cached + b.Cached, CacheWrite = a.CacheWrite + b.CacheWrite,
                Output = a.Output + b.Output, Total = a.Total + b.Total };
        }

        public static Tokens operator -(Tokens a, Tokens b)
        {
            return new Tokens { Input = Math.Max(0, a.Input - b.Input), Cached = Math.Max(0, a.Cached - b.Cached),
                CacheWrite = Math.Max(0, a.CacheWrite - b.CacheWrite),
                Output = Math.Max(0, a.Output - b.Output), Total = Math.Max(0, a.Total - b.Total) };
        }

        public bool SameCounters(Tokens other)
        {
            return Total == other.Total && Input == other.Input && Output == other.Output &&
                Cached == other.Cached && CacheWrite == other.CacheWrite;
        }
    }

    internal sealed class SessionUsage
    {
        public string Id, Name;
        public Tokens Lifetime, Today, Recent;
        public ApiCost LifetimeCost, TodayCost;
        public DailyUsage[] Days;
        public DateTimeOffset Updated;
    }

    internal struct DailyUsage
    {
        public DateTime Date;
        public Tokens Usage;
        public ApiCost Cost;
        public OutputTiming Timing;
        public double? AverageOutputRate { get { return Timing.Rate; } }
    }

    internal struct OutputTiming
    {
        public long Output;
        public double Seconds;
        public double? Rate { get { return Seconds > 0 ? (double?)(Output / Seconds) : null; } }

        public static OutputTiming operator +(OutputTiming first, OutputTiming second)
        {
            return new OutputTiming { Output = first.Output + second.Output, Seconds = first.Seconds + second.Seconds };
        }
    }

    internal sealed class UsageSnapshot
    {
        public SessionUsage[] Sessions = new SessionUsage[0];
        public DailyUsage[] Days = new DailyUsage[0];
        public Tokens Lifetime, Today, Recent;
        public ApiCost LifetimeCost, TodayCost;
        public double? TodayAverageOutputRate;
        public bool SourceExists;
        public int ReadIssues;
    }

    internal sealed class UsageMonitor
    {
        public const int RateSeconds = 30;
        public static double OutputRate(Tokens recent) { return (double)recent.Output / RateSeconds; }
        private const int MaximumEventBytes = 64 * 1024;
        private static readonly Regex ThreadId = new Regex(
            @"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
        private readonly string root;
        private readonly JavaScriptSerializer json = new JavaScriptSerializer();
        private readonly Dictionary<string, Rollout> rollouts = new Dictionary<string, Rollout>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, string> names = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        private readonly byte[] buffer = new byte[128 * 1024];
        private readonly byte[] line = new byte[MaximumEventBytes];
        private long indexLength = -1;
        private DateTime indexWrite;

        public UsageMonitor(string root) { this.root = root; }

        public UsageSnapshot Scan(DateTimeOffset now)
        {
            DateTime localDay = now.LocalDateTime.Date;
            var snapshot = new UsageSnapshot();
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var threads = new Dictionary<string, Rollout>(StringComparer.OrdinalIgnoreCase);
            foreach (string folder in new[] { "sessions", "archived_sessions" })
            {
                string path = Path.Combine(root, folder);
                try
                {
                    if (!Directory.Exists(path)) continue;
                    snapshot.SourceExists = true;
                    foreach (FileInfo file in new DirectoryInfo(path).EnumerateFiles("rollout-*.jsonl*", SearchOption.AllDirectories))
                    {
                        bool compressed = file.Name.EndsWith(".jsonl.zst", StringComparison.OrdinalIgnoreCase);
                        if (!compressed && !file.Name.EndsWith(".jsonl", StringComparison.OrdinalIgnoreCase)) continue;
                        seen.Add(file.FullName);
                        Rollout rollout;
                        try { rollout = ReadRollout(file, compressed, now); }
                        catch (IOException) { snapshot.ReadIssues++; continue; }
                        catch (UnauthorizedAccessException) { snapshot.ReadIssues++; continue; }
                        if (rollout.ReadFailed) { snapshot.ReadIssues++; continue; }
                        if (rollout.Updated == default(DateTimeOffset)) continue;
                        Rollout current;
                        if (!threads.TryGetValue(rollout.Id, out current) || rollout.Updated > current.Updated ||
                            (rollout.Updated == current.Updated && rollout.Offset > current.Offset))
                            threads[rollout.Id] = rollout;
                    }
                }
                catch (IOException) { snapshot.ReadIssues++; }
                catch (UnauthorizedAccessException) { snapshot.ReadIssues++; }
            }

            foreach (string path in rollouts.Keys.Where(path => !seen.Contains(path)).ToArray()) rollouts.Remove(path);
            RefreshNames();
            var history = new Dictionary<DateTime, DailyUsage>();
            var timings = new Dictionary<DateTime, OutputTiming>();
            snapshot.Sessions = threads.Values.OrderByDescending(value => value.Updated).Select(value =>
            {
                DailyUsage today;
                value.Days.TryGetValue(localDay, out today);
                var session = new SessionUsage { Id = value.Id, Lifetime = value.Lifetime, Today = today.Usage,
                    LifetimeCost = value.LifetimeCost, TodayCost = today.Cost,
                    Days = value.Days.Values.ToArray(),
                    Updated = value.Updated, Recent = value.Recent(now.AddSeconds(-RateSeconds)) };
                if (!names.TryGetValue(value.Id, out session.Name)) session.Name = "会话 " + value.Id.Substring(0, 8);
                foreach (DailyUsage day in session.Days)
                    AddDay(history, day.Date, day.Usage, day.Cost);
                foreach (var entry in value.Timings)
                    AddTiming(timings, entry.Key, entry.Value);
                snapshot.Lifetime += session.Lifetime;
                snapshot.LifetimeCost += session.LifetimeCost;
                snapshot.Recent += session.Recent;
                return session;
            }).ToArray();
            snapshot.Days = history.Values.OrderByDescending(day => day.Date).Select(day =>
            {
                day.Timing = TimingAt(timings, day.Date);
                return day;
            }).ToArray();
            DailyUsage todayUsage;
            history.TryGetValue(localDay, out todayUsage);
            snapshot.Today = todayUsage.Usage;
            snapshot.TodayCost = todayUsage.Cost;
            snapshot.TodayAverageOutputRate = TimingAt(timings, localDay).Rate;
            return snapshot;
        }

        private static OutputTiming TimingAt(Dictionary<DateTime, OutputTiming> timings, DateTime date)
        {
            OutputTiming value;
            timings.TryGetValue(date, out value);
            return value;
        }

        private static void AddTiming(Dictionary<DateTime, OutputTiming> timings, DateTime date, OutputTiming value)
        {
            timings[date] = TimingAt(timings, date) + value;
        }

        private static void AddDay(Dictionary<DateTime, DailyUsage> days, DateTime date, Tokens usage, ApiCost cost)
        {
            DailyUsage day;
            days.TryGetValue(date, out day);
            days[date] = new DailyUsage { Date = date, Usage = day.Usage + usage, Cost = day.Cost + cost };
        }

        private Rollout ReadRollout(FileInfo file, bool compressed, DateTimeOffset now)
        {
            Rollout rollout;
            long length = file.Length;
            DateTime created = file.CreationTimeUtc;
            if (rollouts.TryGetValue(file.FullName, out rollout) && rollout.Creation == created &&
                rollout.LastLength == length && rollout.LastWrite == file.LastWriteTimeUtc) return rollout;

            if (rollout == null || compressed || rollout.Creation != created ||
                length < rollout.LastLength || (length == rollout.LastLength && file.LastWriteTimeUtc != rollout.LastWrite))
            {
                string name = compressed ? Path.GetFileNameWithoutExtension(file.Name) : file.Name;
                Match match = ThreadId.Match(name);
                rollout = new Rollout { Id = match.Success ? match.Groups[1].Value : name, Creation = created };
                rollouts[file.FullName] = rollout;
            }

            if (compressed)
            {
                try
                {
                    using (var archive = new CompressedRollout(file.FullName, buffer.Length))
                        ReadLines(rollout, archive.Read, Int64.MaxValue, now, true);
                }
                catch (IOException) { rollout.ReadFailed = true; }
                catch (DllNotFoundException) { rollout.ReadFailed = true; }
                catch (EntryPointNotFoundException) { rollout.ReadFailed = true; }
                rollout.LastLength = length;
            }
            else
            {
                using (var stream = new FileStream(file.FullName, FileMode.Open, FileAccess.Read,
                    FileShare.ReadWrite | FileShare.Delete, buffer.Length, FileOptions.SequentialScan))
                {
                    stream.Position = rollout.Offset;
                    rollout.LastLength = ReadLines(rollout, (bytes, count) => stream.Read(bytes, 0, count), length, now, false);
                }
            }
            rollout.LastWrite = file.LastWriteTimeUtc;
            return rollout;
        }

        private long ReadLines(Rollout rollout, Func<byte[], int, int> readBytes, long length, DateTimeOffset now, bool completeFile)
        {
            long readOffset = rollout.Offset;
            int lineLength = 0;
            bool oversized = false;
            while (readOffset < length)
            {
                int read = readBytes(buffer, (int)Math.Min(buffer.Length, length - readOffset));
                if (read == 0) break;
                int cursor = 0;
                while (cursor < read)
                {
                    int newline = Array.IndexOf(buffer, (byte)10, cursor, read - cursor);
                    int end = newline < 0 ? read : newline;
                    int count = end - cursor;
                    if (!oversized && count <= line.Length - lineLength)
                    {
                        Buffer.BlockCopy(buffer, cursor, line, lineLength, count);
                        lineLength += count;
                    }
                    else oversized = true;

                    if (newline < 0) break;
                    if (!oversized) ReadEvent(rollout, lineLength, now);
                    rollout.Offset = readOffset + newline + 1;
                    lineLength = 0;
                    oversized = false;
                    cursor = newline + 1;
                }
                readOffset += read;
            }
            if (completeFile && !oversized && lineLength > 0) ReadEvent(rollout, lineLength, now);
            if (completeFile) rollout.Offset = readOffset;
            return readOffset;
        }

        private void ReadEvent(Rollout rollout, int length, DateTimeOffset now)
        {
            if (length < 32) return;
            // Codex puts the record and payload types before the rest of the event.
            string header = Encoding.UTF8.GetString(line, 0, Math.Min(length, 200)).TrimStart('\uFEFF');
            if (header.IndexOf("\"token_count\"", StringComparison.Ordinal) < 0 &&
                header.IndexOf("\"session_meta\"", StringComparison.Ordinal) < 0 &&
                header.IndexOf("\"turn_context\"", StringComparison.Ordinal) < 0 &&
                header.IndexOf("\"model_reroute", StringComparison.Ordinal) < 0 &&
                header.IndexOf("\"task_started\"", StringComparison.Ordinal) < 0 &&
                header.IndexOf("\"task_complete\"", StringComparison.Ordinal) < 0 &&
                header.IndexOf("\"turn_aborted\"", StringComparison.Ordinal) < 0) return;
            var entry = ParseObject(Encoding.UTF8.GetString(line, 0, length).TrimStart('\uFEFF'));
            var payload = Child(entry, "payload");
            string entryType = StringField(entry, "type");
            if (entryType == "session_meta" && !rollout.FoundMetadata)
            {
                rollout.Provider = StringField(payload, "model_provider");
                rollout.FoundMetadata = true;
            }
            if (entryType == "turn_context") rollout.Model = StringField(payload, "model");
            string eventType = StringField(payload, "type");
            if (entryType != "event_msg") return;
            if (eventType == "model_reroute" || eventType == "model_rerouted")
                rollout.Model = StringField(payload, "to_model");
            bool turnEvent = eventType == "task_started" || eventType == "task_complete" || eventType == "turn_aborted";
            if (!turnEvent && eventType != "token_count") return;
            DateTimeOffset stamp;
            if (!DateTimeOffset.TryParse(StringField(entry, "timestamp"), CultureInfo.InvariantCulture,
                DateTimeStyles.AssumeUniversal, out stamp)) return;
            if (turnEvent)
            {
                rollout.TrackTurn(eventType, StringField(payload, "turn_id"), stamp);
                return;
            }
            var info = Child(payload, "info");
            Tokens total, last;
            if (!TryTokens(Child(info, "total_token_usage"), out total)) return;

            // Repeated reports (for example, a rate-limit refresh) carry the same cumulative counter.
            if (rollout.HasCounter && total.SameCounters(rollout.Counter)) return;

            bool hasRequest = TryTokens(Child(info, "last_token_usage"), out last);
            Tokens increment;
            if (!rollout.HasCounter || total.Total < rollout.Counter.Total)
            {
                // Forks may inherit a cumulative baseline. Only their first reported request is new usage.
                increment = hasRequest && last.Total <= total.Total ? last : total;
            }
            else increment = total - rollout.Counter;

            rollout.Counter = total;
            rollout.HasCounter = true;
            if (increment.Total == 0) return;

            if (stamp > rollout.Updated) rollout.Updated = stamp;
            rollout.Lifetime += increment;
            ApiCost cost = ApiPricing.Estimate(rollout.Provider, rollout.Model, increment, hasRequest ? last : (Tokens?)null);
            rollout.LifetimeCost += cost;
            AddDay(rollout.Days, stamp.LocalDateTime.Date, increment, cost);
            if (rollout.Turn != null && stamp >= rollout.Turn.Start)
                rollout.Turn.RecordOutput(stamp.LocalDateTime.Date, increment.Output);
            if (stamp > now.AddSeconds(-RateSeconds))
                rollout.Window.Add(new UsageEvent { Stamp = stamp, Amount = increment });
        }

        private void RefreshNames()
        {
            var index = new FileInfo(Path.Combine(root, "session_index.jsonl"));
            try
            {
                if (!index.Exists || (index.Length == indexLength && index.LastWriteTimeUtc == indexWrite)) return;
                var updated = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                using (var file = new FileStream(index.FullName, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (var reader = new StreamReader(file, Encoding.UTF8))
                {
                    string row;
                    while ((row = reader.ReadLine()) != null)
                    {
                        var entry = ParseObject(row);
                        string id = StringField(entry, "id");
                        string name = StringField(entry, "thread_name");
                        if (!String.IsNullOrWhiteSpace(id) && !String.IsNullOrWhiteSpace(name))
                            updated[id] = name.Replace('\r', ' ').Replace('\n', ' ').Trim();
                    }
                }
                names.Clear();
                foreach (var entry in updated) names[entry.Key] = entry.Value;
                indexLength = index.Length;
                indexWrite = index.LastWriteTimeUtc;
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        private Dictionary<string, object> ParseObject(string row)
        {
            try { return json.DeserializeObject(row) as Dictionary<string, object>; }
            catch (ArgumentException) { return null; }
            catch (InvalidOperationException) { return null; }
        }

        private static Dictionary<string, object> Child(Dictionary<string, object> fields, string key)
        {
            object value;
            return fields != null && fields.TryGetValue(key, out value) ? value as Dictionary<string, object> : null;
        }

        private static string StringField(Dictionary<string, object> fields, string key)
        {
            object value;
            return fields != null && fields.TryGetValue(key, out value) ? value as string : null;
        }

        private static bool TryTokens(Dictionary<string, object> fields, out Tokens value)
        {
            value = default(Tokens);
            if (fields == null) return false;
            value.Input = Number(fields, "input_tokens");
            value.Output = Number(fields, "output_tokens");
            value.Cached = Number(fields, "cached_input_tokens");
            value.CacheWrite = Number(fields, "cache_write_input_tokens");
            value.Total = Number(fields, "total_tokens");
            return fields.ContainsKey("total_tokens") && value.Total >= 0 && value.Input >= 0 &&
                value.Output >= 0 && value.Cached >= 0 && value.CacheWrite >= 0;
        }

        private static long Number(Dictionary<string, object> fields, string key)
        {
            object value;
            if (!fields.TryGetValue(key, out value)) return 0;
            if (value is int) return (int)value;
            return value is long ? (long)value : -1;
        }

        private struct UsageEvent { public DateTimeOffset Stamp; public Tokens Amount; }

        private sealed class TimedTurn
        {
            public readonly string Id;
            public readonly DateTimeOffset Start;
            private readonly Dictionary<DateTime, long> outputByDate = new Dictionary<DateTime, long>();

            public TimedTurn(string id, DateTimeOffset start) { Id = id; Start = start; }

            public void RecordOutput(DateTime date, long tokens)
            {
                long output;
                outputByDate.TryGetValue(date, out output);
                outputByDate[date] = output + tokens;
            }

            public void Finish(DateTimeOffset end, Dictionary<DateTime, OutputTiming> timings)
            {
                if (outputByDate.Count == 0 || end <= Start) return;
                // Use each turn's elapsed time, split by the same local date used for token reports.
                for (DateTimeOffset cursor = Start; cursor < end;)
                {
                    DateTime date = cursor.LocalDateTime.Date;
                    var midnight = new DateTimeOffset(date.AddDays(1));
                    DateTimeOffset stop = end < midnight ? end : midnight;
                    long output;
                    outputByDate.TryGetValue(date, out output);
                    AddTiming(timings, date, new OutputTiming { Output = output, Seconds = (stop - cursor).TotalSeconds });
                    cursor = stop;
                }
            }
        }

        private sealed class Rollout
        {
            public string Id, Provider, Model;
            public DateTime Creation, LastWrite;
            public long Offset, LastLength = -1;
            public bool HasCounter, FoundMetadata, ReadFailed;
            public Tokens Counter, Lifetime;
            public ApiCost LifetimeCost;
            public readonly Dictionary<DateTime, DailyUsage> Days = new Dictionary<DateTime, DailyUsage>();
            public readonly Dictionary<DateTime, OutputTiming> Timings = new Dictionary<DateTime, OutputTiming>();
            public TimedTurn Turn;
            public DateTimeOffset Updated;
            public readonly List<UsageEvent> Window = new List<UsageEvent>();

            public void TrackTurn(string type, string id, DateTimeOffset stamp)
            {
                if (String.IsNullOrEmpty(id)) return;
                if (type == "task_started")
                {
                    if (Turn == null || Turn.Id != id) Turn = new TimedTurn(id, stamp);
                }
                else if (Turn != null && Turn.Id == id)
                {
                    Turn.Finish(stamp, Timings);
                    Turn = null;
                }
            }

            public Tokens Recent(DateTimeOffset cutoff)
            {
                Window.RemoveAll(value => value.Stamp <= cutoff);
                var amount = new Tokens();
                foreach (UsageEvent value in Window) amount += value.Amount;
                return amount;
            }
        }
    }
}
