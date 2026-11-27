using System.Diagnostics;
using System.Text;
using System.Text.Json;

static string EncodePaths(IEnumerable<string> paths)
{
    var json = JsonSerializer.Serialize(paths.ToArray());
    var b64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(json));
    return b64.TrimEnd('=').Replace('+', '-').Replace('/', '_');
}

static string? FindExe(string installDir)
{
    foreach (var name in new[] { "Orion Agent.exe", "orion-agent-desktop.exe" })
    {
        var candidate = Path.Combine(installDir, name);
        if (File.Exists(candidate)) return candidate;
    }
    return null;
}

var installDir = "";
var action = "";
var kbCollection = "";
var templateId = "";
var paths = new List<string>();

for (var i = 0; i < args.Length; i++)
{
    var arg = args[i];
    switch (arg)
    {
        case "--install-dir" when i + 1 < args.Length:
            installDir = args[++i];
            break;
        case "--action" when i + 1 < args.Length:
            action = args[++i];
            break;
        case "--kb-collection" when i + 1 < args.Length:
            kbCollection = args[++i];
            break;
        case "--template-id" when i + 1 < args.Length:
            templateId = args[++i];
            break;
        default:
            if (!arg.StartsWith("--", StringComparison.Ordinal))
            {
                paths.Add(arg.Trim('"'));
            }
            break;
    }
}

if (string.IsNullOrWhiteSpace(installDir) || string.IsNullOrWhiteSpace(action))
{
    Console.Error.WriteLine("Usage: orion-context --install-dir <dir> --action <action> [--kb-collection name] [--template-id id] <paths...>");
    return 1;
}

if (paths.Count == 0 && action != "kb_pick")
{
    Console.Error.WriteLine("No paths provided.");
    return 1;
}

var exe = FindExe(installDir);
if (exe is null)
{
    Console.Error.WriteLine($"Orion Agent executable not found in {installDir}");
    return 1;
}

var launchArgs = new List<string> { "--context-action", action };
if (paths.Count > 0)
{
    launchArgs.Add("--context-paths");
    launchArgs.Add(EncodePaths(paths));
}
if (!string.IsNullOrWhiteSpace(kbCollection))
{
    launchArgs.Add("--context-kb-collection");
    launchArgs.Add(kbCollection);
}
if (!string.IsNullOrWhiteSpace(templateId))
{
    launchArgs.Add("--context-template-id");
    launchArgs.Add(templateId);
}

var psi = new ProcessStartInfo
{
    FileName = exe,
    UseShellExecute = true,
};
foreach (var item in launchArgs)
{
    psi.ArgumentList.Add(item);
}
Process.Start(psi);

return 0;
