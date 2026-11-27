using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;

namespace CodexAccountSwitcher.Core;

internal static class T3ActivityGuard
{
    internal const string ActiveTaskMessage =
        "T3 Code has an active or queued task. Wait for it to finish or stop it before switching accounts.";

    private const string UnknownActivityMessage =
        "Could not check the local T3 Code server for active tasks. Try again when T3 Code is idle.";

    internal static void EnsureLocalIdle()
    {
        var userProfile = Environment.GetEnvironmentVariable("USERPROFILE");
        if (string.IsNullOrWhiteSpace(userProfile))
            userProfile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var defaultHome = Path.Combine(userProfile, ".t3");
        var customHome = Environment.GetEnvironmentVariable("T3CODE_HOME");
        EnsureIdle(Path.Combine(defaultHome, "userdata"));
        if (!string.IsNullOrWhiteSpace(customHome) &&
            !Path.TrimEndingDirectorySeparator(Path.GetFullPath(customHome)).Equals(defaultHome, StringComparison.OrdinalIgnoreCase))
            EnsureIdle(Path.Combine(customHome, "userdata"));
    }

    internal static void EnsureIdle(string stateDirectory)
    {
        bool active;
        try
        {
            active = IsServerRunning(Path.Combine(stateDirectory, "server-runtime.json")) &&
                HasActiveRuns(Path.Combine(stateDirectory, "statev2.sqlite"));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException or
            InvalidOperationException or Win32Exception or DllNotFoundException or EntryPointNotFoundException)
        {
            throw new IOException(UnknownActivityMessage, error);
        }
        if (active) throw new IOException(ActiveTaskMessage);
    }

    private static bool IsServerRunning(string path)
    {
        int pid;
        DateTime startedAt;
        try
        {
            using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            using var runtime = JsonDocument.Parse(stream);
            if (!runtime.RootElement.TryGetProperty("pid", out var processId) || !processId.TryGetInt32(out pid) || pid <= 0 ||
                !runtime.RootElement.TryGetProperty("startedAt", out var start) || !start.TryGetDateTimeOffset(out var timestamp))
                throw new IOException("Invalid T3 Code server runtime file.");
            startedAt = timestamp.UtcDateTime;
        }
        catch (FileNotFoundException) { return false; }
        catch (DirectoryNotFoundException) { return false; }

        try
        {
            using var process = Process.GetProcessById(pid);
            return !process.HasExited && process.StartTime.ToUniversalTime() <= startedAt;
        }
        catch (ArgumentException) { return false; }
        catch (InvalidOperationException) { return false; }
    }

    private static bool HasActiveRuns(string databasePath)
    {
        // T3 records a run before starting provider work and keeps it waiting for approvals or subagents.
        // The normal SQLite read path includes the live WAL without changing the database.
        const string query = """
            SELECT EXISTS (
                SELECT 1 FROM orchestration_v2_projection_runs
                WHERE status IN ('preparing', 'queued', 'starting', 'running', 'waiting')
            )
            """;
        var result = Sqlite.Open(databasePath, out var database, Sqlite.OpenReadOnly, IntPtr.Zero);
        try
        {
            Sqlite.Check(result);
            Sqlite.Check(Sqlite.BusyTimeout(database, 500));
            result = Sqlite.Prepare(database, query, -1, out var statement, IntPtr.Zero);
            try
            {
                Sqlite.Check(result);
                if (Sqlite.Step(statement) != Sqlite.Row)
                    throw new IOException("T3 Code did not return its run status.");
                return Sqlite.ColumnInt(statement, 0) != 0;
            }
            finally { Sqlite.Finalize(statement); }
        }
        finally { Sqlite.Close(database); }
    }

    private static class Sqlite
    {
        private const string Library = "winsqlite3.dll";
        internal const int OpenReadOnly = 1;
        internal const int Row = 100;

        internal static void Check(int result)
        {
            if (result != 0) throw new IOException($"Could not read T3 Code's run status (SQLite error {result}).");
        }

        [DllImport(Library, EntryPoint = "sqlite3_open_v2", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        internal static extern int Open([MarshalAs(UnmanagedType.LPUTF8Str)] string path, out IntPtr database, int flags, IntPtr vfs);

        [DllImport(Library, EntryPoint = "sqlite3_busy_timeout", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        internal static extern int BusyTimeout(IntPtr database, int milliseconds);

        [DllImport(Library, EntryPoint = "sqlite3_prepare_v2", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        internal static extern int Prepare(IntPtr database, [MarshalAs(UnmanagedType.LPUTF8Str)] string query,
            int bytes, out IntPtr statement, IntPtr tail);

        [DllImport(Library, EntryPoint = "sqlite3_step", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        internal static extern int Step(IntPtr statement);

        [DllImport(Library, EntryPoint = "sqlite3_column_int", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        internal static extern int ColumnInt(IntPtr statement, int column);

        [DllImport(Library, EntryPoint = "sqlite3_finalize", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        internal static extern int Finalize(IntPtr statement);

        [DllImport(Library, EntryPoint = "sqlite3_close", CallingConvention = CallingConvention.Cdecl)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        internal static extern int Close(IntPtr database);
    }
}
