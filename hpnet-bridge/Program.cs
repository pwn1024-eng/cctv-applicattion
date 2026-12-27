using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;

var builder = WebApplication.CreateBuilder(args);
var app = builder.Build();
var worker = Need("HPNET_WORKER_PATH");
var sdkDir = Need("HPNET_SDK_DIR");
var akFile = Need("HPNET_AK_FILE");
var skFile = Need("HPNET_SK_FILE");
var domain = Need("HPNET_DOMAIN").TrimEnd('/');
var bridgeToken = Need("HPNET_BRIDGE_TOKEN");
var publishToken = Need("HPNET_PUBLISH_TOKEN");
var publishHost = Need("HPNET_PUBLISH_HOST");
var ffmpegPath = Environment.GetEnvironmentVariable("HPNET_FFMPEG_PATH")?.Trim();
var publishPort = int.TryParse(Environment.GetEnvironmentVariable("HPNET_PUBLISH_PORT"), out var parsedPort) ? parsedPort : 18554;
if (publishPort is < 1 or > 65535) throw new InvalidOperationException("HPNET_PUBLISH_PORT must be between 1 and 65535.");

app.MapGet("/health", () => Results.Ok(new { ok = true }));

app.MapPost("/probe", async (HttpContext context, ProbeRequest input) =>
{
    if (!Authorized(context)) return (IResult)Results.Unauthorized();
    if (!ValidDevice(input.Serial, input.Channel) || (input.SafeKey is not null && !Regex.IsMatch(input.SafeKey, "^[A-Za-z0-9]{1,63}$")))
        return (IResult)Results.BadRequest(new { error = "Invalid serial, channel, or safe key." });
    var result = await RunProbe(input, context.RequestAborted);
    return (IResult)Results.Json(result);
});

app.MapPost("/stream", async (HttpContext context, StreamRequest input) =>
{
    if (!Authorized(context)) return (IResult)Results.Unauthorized();
    if (!ValidDevice(input.Serial, input.Channel) || input.Stream is < 0 or > 1
        || !Regex.IsMatch(input.Path ?? "", "^cam_[0-9a-f]{32}_(main|sub)$")
        || (input.SafeKey is not null && !Regex.IsMatch(input.SafeKey, "^[A-Za-z0-9]{1,63}$")))
        return (IResult)Results.BadRequest(new { error = "Invalid stream request." });
    if ((input.Start is null) != (input.Stop is null)
        || (input.Start is not null && (!Regex.IsMatch(input.Start, "^\\d{8}T\\d{6}$") || !Regex.IsMatch(input.Stop!, "^\\d{8}T\\d{6}$"))))
        return (IResult)Results.BadRequest(new { error = "Invalid playback time range." });

    var output = $"rtsp://hpnet:{Uri.EscapeDataString(publishToken)}@{publishHost}:{publishPort}/{input.Path}";
    var start = input.Start is null ? "stream" : "playback";
    var args = CommonArgs(start, input.Serial, input.Channel);
    if (input.Start is not null) args.AddRange(["--start", input.Start, "--stop", input.Stop!]);
    else args.AddRange(["--stream", input.Stream.ToString()]);
    if (!string.IsNullOrWhiteSpace(ffmpegPath)) args.AddRange(["--ffmpeg", ffmpegPath]);
    args.AddRange(["--out", output]);
    if (input.Transcode) args.Add("--transcode");
    const int maxNoVideoRetries = 3;
    for (var attempt = 1; attempt <= maxNoVideoRetries; attempt++)
    {
        using var process = StartWorker(args, redirectOutput: true, input.SafeKey);
        var stdoutTask = process.StandardOutput.ReadToEndAsync();
        var stderrTask = process.StandardError.ReadToEndAsync();
        using var registration = context.RequestAborted.Register(() => Kill(process));
        try
        {
            await process.WaitForExitAsync(context.RequestAborted);
            var workerError = await stderrTask;
            _ = await stdoutTask;
            if (process.ExitCode == 0) return (IResult)Results.Ok(new { ok = true });

            var safeError = Regex.Replace(workerError.Trim(), @"rtsp://\S+", "rtsp://<redacted>");
            var noVideo = safeError.Contains("no video from the device", StringComparison.OrdinalIgnoreCase);
            if (noVideo && attempt < maxNoVideoRetries)
            {
                app.Logger.LogWarning("HPNet worker received no video; restarting stream attempt {Attempt}/{MaxAttempts}.",
                    attempt, maxNoVideoRetries);
                await Task.Delay(TimeSpan.FromSeconds(2), context.RequestAborted);
                continue;
            }

            app.Logger.LogError("HPNet stream worker exited with code {ExitCode}: {WorkerError}", process.ExitCode,
                string.IsNullOrWhiteSpace(safeError) ? "no stderr output" : safeError);
            return (IResult)Results.Problem($"HPNet worker exited with code {process.ExitCode}; see Windows bridge console.", statusCode: 502);
        }
        catch (OperationCanceledException)
        {
            Kill(process);
            return (IResult)Results.StatusCode(499);
        }
    }
    return (IResult)Results.Problem("HPNet worker could not start a video stream.", statusCode: 502);
});

app.Run("http://0.0.0.0:8765");

string Need(string name) => Environment.GetEnvironmentVariable(name) is { Length: > 0 } value
    ? value : throw new InvalidOperationException($"{name} must be set.");

bool Authorized(HttpContext context)
{
    var supplied = context.Request.Headers.Authorization.ToString();
    var prefix = "Bearer ";
    if (!supplied.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) return false;
    var bytes = System.Text.Encoding.UTF8.GetBytes(supplied[prefix.Length..]);
    var expected = System.Text.Encoding.UTF8.GetBytes(bridgeToken);
    return bytes.Length == expected.Length && CryptographicOperations.FixedTimeEquals(bytes, expected);
}

bool ValidDevice(string serial, int channel) => Regex.IsMatch(serial, "^[A-Za-z0-9]{6,32}$") && channel is >= 1 and <= 256;

List<string> CommonArgs(string mode, string serial, int channel) =>
    [mode, "--sdk-dir", sdkDir, "--ak-file", akFile, "--sk-file", skFile,
     "--domain", domain, "--serial", serial, "--channel", channel.ToString()];

Process StartWorker(List<string> args, bool redirectOutput, string? safeKey = null)
{
    var info = new ProcessStartInfo { FileName = worker, WorkingDirectory = Path.GetDirectoryName(worker)!,
        UseShellExecute = false, RedirectStandardOutput = redirectOutput, RedirectStandardError = redirectOutput,
        CreateNoWindow = true };
    foreach (var arg in args) info.ArgumentList.Add(arg);
    info.Environment["PATH"] = sdkDir + ";" + Environment.GetEnvironmentVariable("PATH");
    if (!string.IsNullOrEmpty(safeKey)) info.Environment["HPNET_SAFEKEY"] = safeKey;
    var process = Process.Start(info) ?? throw new InvalidOperationException("Could not start HPNet worker.");
    return process;
}

async Task<JsonElement> RunProbe(ProbeRequest input, CancellationToken cancellationToken)
{
    var args = CommonArgs("probe", input.Serial, input.Channel);
    var info = new ProcessStartInfo { FileName = worker, WorkingDirectory = Path.GetDirectoryName(worker)!,
        UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true };
    foreach (var arg in args) info.ArgumentList.Add(arg);
    info.Environment["PATH"] = sdkDir + ";" + Environment.GetEnvironmentVariable("PATH");
    if (!string.IsNullOrEmpty(input.SafeKey)) info.Environment["HPNET_SAFEKEY"] = input.SafeKey;
    using var process = Process.Start(info) ?? throw new InvalidOperationException("Could not start HPNet worker.");
    var stdoutTask = process.StandardOutput.ReadToEndAsync(cancellationToken);
    _ = process.StandardError.ReadToEndAsync(cancellationToken);
    using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
    timeout.CancelAfter(TimeSpan.FromSeconds(60));
    try { await process.WaitForExitAsync(timeout.Token); }
    catch (OperationCanceledException)
    {
        Kill(process);
        return JsonSerializer.SerializeToElement(new { ok = false, error = 0, stage = "timeout" });
    }
    var output = await stdoutTask;
    foreach (var line in output.Split('\n').Reverse())
        if (line.TrimStart().StartsWith('{'))
            try { return JsonDocument.Parse(line).RootElement.Clone(); } catch (JsonException) { }
    return JsonSerializer.SerializeToElement(new { ok = false, error = -1, stage = "setup", message = $"hpnet-worker exit code {process.ExitCode}" });
}

void Kill(Process process)
{
    try { if (!process.HasExited) process.Kill(entireProcessTree: true); } catch (InvalidOperationException) { }
}

record ProbeRequest(string Serial, int Channel, string? SafeKey);
record StreamRequest(string Serial, int Channel, int Stream, string? Path, string? SafeKey,
    string? Start, string? Stop, bool Transcode);
