using System.Text.Json;
using CodexAccountSwitcher.Core;
using static CodexAccountSwitcher.Checks.CheckSupport;

namespace CodexAccountSwitcher.Checks;

internal static class T3SwitchChecks
{
    internal static async Task RunAsync(string host, string root)
    {
        foreach (var name in new[] { "T3 Code", "T3 Code (Beta)", "T3 Code (Nightly)", "t3", "t3code" })
            Require(T3SwitchGuard.IsT3ProcessName(name), $"Expected to detect {name}.");
        foreach (var name in new[] { "ChatGPT", "codex", "t3-resource-monitor" })
            Require(!T3SwitchGuard.IsT3ProcessName(name), $"Unexpected match for {name}.");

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
        }
        File.WriteAllText(Path.Combine(data, "accounts.json"), JsonSerializer.Serialize(new { activeAccountID = first.id, accounts = new[] { first, second } }));

        var t3Running = true;
        var desktopDiscoveryCount = 0;
        var desktop = new DesktopController(_ => {
            desktopDiscoveryCount++;
            throw new FileNotFoundException("No Codex Desktop in the fixture.");
        }, allowMissingInstallation: true);

        // The host can request usage during startup. Route it to the synthetic app-server.
        const string cliEnv = "CODEX_CLI_PATH";
        var priorCli = Environment.GetEnvironmentVariable(cliEnv);
        Environment.SetEnvironmentVariable(cliEnv, Environment.ProcessPath);
        try {
            await using var client = new CoreClient(host, data, home, desktop, () => {
                if (t3Running) throw new IOException(T3SwitchGuard.RunningMessage);
            });
            await client.InitializeAsync().WaitAsync(TimeSpan.FromSeconds(30));
            await UntilAsync(() => client.State.ActiveAccountID == first.id);
            await client.CommandAsync("switch", second.id).WaitAsync(TimeSpan.FromSeconds(30));
            await UntilAsync(() => client.State.Error?.Contains(T3SwitchGuard.RunningMessage, StringComparison.Ordinal) == true);
            Require(File.ReadAllText(auth) == original, "A running T3 must prevent replacing shared credentials.");
            Require(client.State.ActiveAccountID == first.id, "A blocked switch must keep the active account.");
            Require(desktopDiscoveryCount == 0, "A blocked switch must leave Desktop alone.");

            t3Running = false;
            await client.CommandAsync("dismissError");
            await client.CommandAsync("switch", second.id).WaitAsync(TimeSpan.FromSeconds(30));
            await UntilAsync(() => client.State.ActiveAccountID == second.id);
            Require(File.ReadAllText(auth) == target, "The stopped-T3 switch must install the selected credentials.");
            Require(desktopDiscoveryCount == 1, "A successful switch must not attempt to rediscover or start Desktop.");
            Require(File.ReadAllText(config) == "# shared configuration fixture", "Switching must preserve shared Codex configuration.");
        }
        finally {
            Environment.SetEnvironmentVariable(cliEnv, priorCli);
        }
        Console.WriteLine("PASS: T3 guard before Desktop interaction, credential-only switch, and no Desktop launch.");
    }
}
