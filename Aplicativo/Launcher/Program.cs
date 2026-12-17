using System.Diagnostics;

if (!OperatingSystem.IsWindows())
{
    Console.Error.WriteLine("O iniciador é destinado ao Windows.");
    return 1;
}
if (args.Length > 1 || (args.Length == 1 && args[0] != "--offline"))
{
    Console.Error.WriteLine("Uso: AlexIA.exe [--offline]");
    return 2;
}

try
{
    Console.Title = "AlexIA";
    // BaseDirectory points to the folder containing the published single-file exe.
    var root = AppContext.BaseDirectory;
    if (Directory.Exists(Path.Combine(root, "Update", "Backups", ".maintenance.lock")))
    {
        Console.Error.WriteLine("Uma atualização está em andamento ou foi interrompida. Não abra a AlexIA antes de concluir a recuperação.");
        return 1;
    }
    if (!File.Exists(Path.Combine(root, "Iniciar_AlexIA.bat")))
    {
        Console.Error.WriteLine("Coloque AlexIA.exe na pasta raiz da aplicação.");
        return 1;
    }
    // Only a fixed command and a validated flag are passed to cmd; no dynamic
    // path or user input is interpolated into the shell command.
    var start = new ProcessStartInfo
    {
        FileName = Path.Combine(Environment.SystemDirectory, "cmd.exe"),
        WorkingDirectory = root,
        UseShellExecute = false,
        Arguments = args.Length == 1
            ? "/d /c call Iniciar_AlexIA.bat --offline"
            : "/d /c call Iniciar_AlexIA.bat"
    };
    using var process = Process.Start(start);
    if (process is null) return 1;
    process.WaitForExit();
    return process.ExitCode;
}
catch (Exception ex)
{
    Console.Error.WriteLine("Falha ao iniciar a AlexIA: " + ex.Message);
    return 1;
}
