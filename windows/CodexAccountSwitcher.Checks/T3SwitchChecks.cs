using System.Runtime.InteropServices;
using System.Text.Json;
using CodexAccountSwitcher.Core;
using static CodexAccountSwitcher.Checks.CheckSupport;

namespace CodexAccountSwitcher.Checks;

internal static class T3SwitchChecks
{
    internal static async Task RunAsync(string host, string root)
    {
        var data = Path.Combine(root, "switch-data");
        var home = Path.Combine(root, "switch-home");
        Directory.CreateDirectory(home);
        var auth = Path.Combine(home, "auth.json");
        var config = Path.Combine(home, "config.toml");
        const string original = """{"tokens":{"account_id":"first-test-workspace"}}""";
        const string target = """{"tokens":{"account_id":"second-test-workspace"}}""";
        File.WriteAllText(auth, original);
        File.WriteAllText(config, "# shared configuration fixture");
        var first = new { id = Guid.NewGuid(), displayName = "Personal", accountID = "first-test-workspace", createdAt = "2026-01-01T00:00:00Z" };
        var second = new { id = Guid.NewGuid(), displayName = "Work", accountID = "second-test-workspace", createdAt = "2026-01-01T00:00:00Z" };
        foreach (var (id, json) in new[] { (first.id, original), (second.id, target) }) {
            var profile = Path.Combine(data, "accounts", id.ToString().ToUpperInvariant());
            Directory.CreateDirectory(profile);
            File.WriteAllText(Path.Combine(profile, "auth.json"), json);
            File.WriteAllText(Path.Combine(profile, "fixture-mode"), id == second.id ? "monthly" : "quota");
        }
        File.WriteAllText(Path.Combine(data, "accounts.json"), JsonSerializer.Serialize(new { activeAccountID = first.id, accounts = new[] { first, second } }));

        var t3State = Path.Combine(root, "t3", "userdata");
        Directory.CreateDirectory(t3State);
        File.WriteAllText(Path.Combine(t3State, "server-runtime.json"),
            JsonSerializer.Serialize(new { pid = Environment.ProcessId, startedAt = DateTimeOffset.UtcNow }));
        using var runs = new RunDatabase(Path.Combine(t3State, "statev2.sqlite"));
        var desktopDiscoveryCount = 0;
        var startTaskDuringClose = false;
        var desktop = new DesktopController(_ => {
            desktopDiscoveryCount++;
            if (startTaskDuringClose) runs.SetStatus("starting");
            throw new FileNotFoundException("No Codex Desktop in the fixture.");
        }, allowMissingInstallation: true);

        // The host can request usage during startup. Route it to the synthetic app-server.
        const string cliEnv = "CODEX_CLI_PATH";
        var priorCli = Environment.GetEnvironmentVariable(cliEnv);
        Environment.SetEnvironmentVariable(cliEnv, Environment.ProcessPath);
        try {
            await using var client = new CoreClient(host, data, home, desktop, () => T3ActivityGuard.EnsureIdle(t3State));
            await client.InitializeAsync().WaitAsync(TimeSpan.FromSeconds(30));
            await UntilAsync(() => client.State.ActiveAccountID == first.id);
            await UntilAsync(() => client.State.Accounts.Single(row => row.Profile.Id == second.id).Usage
                is { PlanType: "free", Period: "monthly", RemainingPercent: 0 }, timeoutSeconds: 30);

            async Task VerifyBlockedAsync()
            {
                await client.CommandAsync("dismissError");
                await client.CommandAsync("switch", second.id).WaitAsync(TimeSpan.FromSeconds(30));
                await UntilAsync(() => client.State.Error == T3ActivityGuard.ActiveTaskMessage);
                Require(File.ReadAllText(auth) == original, "T3 activity must prevent changing the shared credential.");
                Require(client.State.ActiveAccountID == first.id, "A blocked switch must keep the active account.");
            }

            foreach (var status in new[] { "preparing", "queued", "starting", "running", "waiting" }) {
                runs.SetStatus(status);
                await VerifyBlockedAsync();
            }
            Require(desktopDiscoveryCount == 0, "A blocked switch must leave Desktop alone.");

            runs.SetStatus("completed");
            startTaskDuringClose = true;
            await VerifyBlockedAsync();
            Require(desktopDiscoveryCount == 1, "The guard must check again immediately before activation.");

            runs.SetStatus("completed");
            startTaskDuringClose = false;
            await client.CommandAsync("dismissError");
            await client.CommandAsync("switch", second.id).WaitAsync(TimeSpan.FromSeconds(30));
            await UntilAsync(() => client.State.ActiveAccountID == second.id);
            Require(File.ReadAllText(auth) == target, "The switch must install the selected credentials.");
            Require(desktopDiscoveryCount == 2, "A successful switch must not attempt to rediscover or start Desktop.");
            Require(File.ReadAllText(config) == "# shared configuration fixture", "Switching must preserve shared Codex configuration.");
        }
        finally {
            Environment.SetEnvironmentVariable(cliEnv, priorCli);
        }
        Console.WriteLine("PASS: monthly quota display data, active T3 task protection, idle T3 switch, and no Desktop launch.");
    }

    private sealed class RunDatabase : IDisposable
    {
        private const string Sqlite = "winsqlite3.dll";
        private readonly IntPtr database;

        internal RunDatabase(string path)
        {
            Require(Open(path, out database) == 0, "Could not open the test database.");
            Execute("PRAGMA journal_mode=WAL; CREATE TABLE orchestration_v2_projection_runs(status TEXT NOT NULL);");
            Execute("INSERT INTO orchestration_v2_projection_runs VALUES ('completed');");
        }

        internal void SetStatus(string status) => Execute($"UPDATE orchestration_v2_projection_runs SET status = '{status}';");

        private void Execute(string sql) =>
            Require(Exec(database, sql, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero) == 0, "Could not seed the test run status.");

        public void Dispose() => Close(database);

        [DllImport(Sqlite, EntryPoint = "sqlite3_open", CallingConvention = CallingConvention.Cdecl)]
        private static extern int Open([MarshalAs(UnmanagedType.LPUTF8Str)] string path, out IntPtr database);

        [DllImport(Sqlite, EntryPoint = "sqlite3_exec", CallingConvention = CallingConvention.Cdecl)]
        private static extern int Exec(IntPtr database, [MarshalAs(UnmanagedType.LPUTF8Str)] string sql,
            IntPtr callback, IntPtr context, IntPtr error);

        [DllImport(Sqlite, EntryPoint = "sqlite3_close", CallingConvention = CallingConvention.Cdecl)]
        private static extern int Close(IntPtr database);
    }
}
