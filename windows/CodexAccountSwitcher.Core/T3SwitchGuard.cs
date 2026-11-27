using System.Diagnostics;

namespace CodexAccountSwitcher.Core;

internal static class T3SwitchGuard
{
    internal const string RunningMessage =
        "Quit T3 Code and stop any local T3 Code server before switching. Reopen T3 Code after the switch. " +
        "To switch while T3 Code is open, select another configured Codex account in its model picker.";

    internal static void EnsureStopped()
    {
        var processes = Process.GetProcesses();
        try
        {
            if (processes.Any(process => IsT3ProcessName(process.ProcessName)))
                throw new IOException(RunningMessage);
        }
        finally
        {
            foreach (var process in processes) process.Dispose();
        }
    }

    internal static bool IsT3ProcessName(string name) =>
        name.Equals("T3 Code", StringComparison.OrdinalIgnoreCase) ||
        name.StartsWith("T3 Code (", StringComparison.OrdinalIgnoreCase) ||
        name.Equals("t3code", StringComparison.OrdinalIgnoreCase) ||
        name.Equals("t3", StringComparison.OrdinalIgnoreCase);
}
