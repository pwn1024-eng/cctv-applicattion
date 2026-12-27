// Hik-Partner Pro stream worker: one process per stream, so an SDK fault cannot reach the API.
//
//   hpnet-worker probe  --sdk-dir D --ak-file F --sk-file F --domain URL --serial S --channel N
//       Opens the main and the sub stream for a moment and prints one JSON line:
//       {"ok":true,"streams":[{"label":"main","codec":"h264","audio":"aac"}, ...]}  or  {"ok":false,"error":317,"stage":"start"}
//   hpnet-worker stream --sdk-dir D --ak-file F --sk-file F --domain URL --serial S --channel N --stream 0|1
//                       --out rtsp://localhost:PORT/PATH [--ffmpeg ffmpeg] [--transcode]
//       Started by the media gateway while someone is watching (runOnDemand). Pulls the stream through
//       HPNetSDK and pipes it into FFmpeg, which publishes it to the gateway. Exits when either side stops.
//   hpnet-worker playback --sdk-dir D --ak-file F --sk-file F --domain URL --serial S --channel N
//                       --start yyyyMMddTHHmmss --stop yyyyMMddTHHmmss --out rtsp://localhost:PORT/PATH [--ffmpeg ffmpeg] [--transcode]
//       Like "stream", but plays the device's own recording of that time span (the device's clock) and exits at its end.
//
// The device verification code (only for encrypted streams) is read from --safekey or the HPNET_SAFEKEY variable.
// The AK and SK are read from files and never printed.
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;

namespace HpnetWorker;

[StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi)]
struct PlatformAddr
{
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 1024)] public string szAddr;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 1024)] public string szRes;
}

delegate void PreviewCallBack(int handle, int iType, int iSubType, IntPtr data, int len, IntPtr user);

[StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi)]
struct PreviewParam
{
    public IntPtr hPlayWnd;      // 0: no window, the raw stream is delivered to the callback
    public int iStreamType;      // 0 main, 1 sub
    public PreviewCallBack pDataCallBack;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string szSafeKey;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string szRes;
}

[StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi)]
struct PlaybackParam
{
    public IntPtr hPlayWnd;      // 0: no window, the raw stream is delivered to the callback
    public int iChannelNo;
    public PreviewCallBack pDataCallBack;   // PlayBackCallBack has the same signature
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)] public string szStartTime;   // yyyy-MM-dd HH:mm:ss
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 24)] public string szStopTime;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string szSafeKey;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string szRes;
}

static class Sdk
{
    const string Dll = "HPNetSDK.dll";
    public const int PlatformAddrConfig = 0;
    public const int StreamData = 2;     // iSubType of stream payload (1 = the vendor's 40-byte header)
    public const int Message = 1;        // iType of a message callback (0 = data)
    public const int ArchiveEnd = 5, ArchiveException = 28;   // iSubType of the playback messages

    [DllImport(Dll, CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
    [return: MarshalAs(UnmanagedType.I1)] public static extern bool HPNet_Init(string ak, string sk);
    [DllImport(Dll, CallingConvention = CallingConvention.StdCall)]
    [return: MarshalAs(UnmanagedType.I1)] public static extern bool HPNet_Fini();
    [DllImport(Dll, CallingConvention = CallingConvention.StdCall)]
    [return: MarshalAs(UnmanagedType.I1)] public static extern bool HPNet_SetLocalConfig(int type, IntPtr buf);
    [DllImport(Dll, CallingConvention = CallingConvention.StdCall)] public static extern int HPNet_GetLastError();
    [DllImport(Dll, CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
    public static extern int HPNet_StartRealPlay(string serial, int channel, ref PreviewParam param, IntPtr user);
    [DllImport(Dll, CallingConvention = CallingConvention.StdCall)]
    [return: MarshalAs(UnmanagedType.I1)] public static extern bool HPNet_StopRealPlay(int handle);
    [DllImport(Dll, CharSet = CharSet.Ansi, CallingConvention = CallingConvention.StdCall)]
    public static extern int HPNet_StartPlayBack(string serial, ref PlaybackParam param, IntPtr user);
    [DllImport(Dll, CallingConvention = CallingConvention.StdCall)]
    [return: MarshalAs(UnmanagedType.I1)] public static extern bool HPNet_StopPlayBack(int handle);
}

/// Children (FFmpeg, the SDK's HPStreamCom helper) die with this process, even when the gateway kills it.
static class KillChildrenOnExit
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr attrs, string? name);
    [DllImport("kernel32.dll")] static extern bool SetInformationJobObject(IntPtr job, int infoClass, IntPtr info, uint length);
    [DllImport("kernel32.dll")] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

    [StructLayout(LayoutKind.Sequential)]
    struct BasicLimits
    {
        public long PerProcessUserTimeLimit, PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct IoCounters { public ulong a, b, c, d, e, f; }
    [StructLayout(LayoutKind.Sequential)]
    struct ExtendedLimits
    {
        public BasicLimits Basic;
        public IoCounters Io;
        public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
    }

    public static void Enable()
    {
        var job = CreateJobObject(IntPtr.Zero, null);   // the handle is kept open for the life of the process on purpose
        var info = new ExtendedLimits { Basic = new BasicLimits { LimitFlags = 0x2000 } };   // KILL_ON_JOB_CLOSE
        int size = Marshal.SizeOf<ExtendedLimits>();
        var ptr = Marshal.AllocHGlobal(size);
        Marshal.StructureToPtr(info, ptr, false);
        SetInformationJobObject(job, 9, ptr, (uint)size);   // JobObjectExtendedLimitInformation
        Marshal.FreeHGlobal(ptr);
        AssignProcessToJobObject(job, Process.GetCurrentProcess().Handle);
    }
}

static class Program
{
    static readonly Dictionary<string, string> Opt = new();
    static PreviewCallBack? _callback;   // referenced for the whole run so the GC cannot collect it

    static string Need(string name) =>
        Opt.TryGetValue(name, out var v) && v.Length > 0 ? v : throw new ArgumentException($"--{name} is required");

    static int Main(string[] args)
    {
        string mode = args.Length > 0 ? args[0] : "";
        for (int i = 1; i < args.Length; i++)
        {
            if (!args[i].StartsWith("--")) continue;
            bool hasValue = i + 1 < args.Length && !args[i + 1].StartsWith("--");
            Opt[args[i][2..]] = hasValue ? args[++i] : "1";
        }
        try
        {
            if (mode != "probe" && mode != "stream" && mode != "playback")
                throw new ArgumentException("usage: hpnet-worker probe|stream|playback --serial ... (see Program.cs)");
            if (mode == "playback") { SdkTime("start"); SdkTime("stop"); }   // a wrong time is reported before anything is contacted
            KillChildrenOnExit.Enable();
            string serial = Need("serial");
            int channel = int.Parse(Need("channel"));
            string safeKey = Opt.GetValueOrDefault("safekey") ?? Environment.GetEnvironmentVariable("HPNET_SAFEKEY") ?? "";
            int error = Login();
            if (error != 0) return Fail(mode, "init", error);
            return mode == "probe" ? Probe(serial, channel, safeKey) : Stream(serial, channel, safeKey, mode == "playback");
        }
        catch (Exception e) when (e is ArgumentException or FormatException or IOException or DllNotFoundException or BadImageFormatException)
        {
            if (mode == "probe") Console.WriteLine(JsonSerializer.Serialize(new { ok = false, error = -1, stage = "setup", message = e.Message }));
            else Console.Error.WriteLine("hpnet-worker: " + e.Message);
            return 2;
        }
    }

    static int Fail(string mode, string stage, int error)
    {
        if (mode == "probe") Console.WriteLine(JsonSerializer.Serialize(new { ok = false, error, stage }));
        else Console.Error.WriteLine($"hpnet-worker: {stage} failed, SDK error {error}");
        return 3;
    }

    /// 0, or the SDK error code.
    static int Login()
    {
        string sdkDir = Path.GetFullPath(Need("sdk-dir"));
        if (!File.Exists(Path.Combine(sdkDir, "HPNetSDK.dll"))) throw new IOException("HPNetSDK.dll was not found in --sdk-dir");
        // The SDK loads its companion libraries by name, so its folder must be on the search path.
        Environment.SetEnvironmentVariable("PATH", sdkDir + ";" + Environment.GetEnvironmentVariable("PATH"));
        string ak = File.ReadAllText(Need("ak-file")).Trim(), sk = File.ReadAllText(Need("sk-file")).Trim();
        string domain = Need("domain").Trim().TrimEnd('/');
        if (ak.Length == 0 || sk.Length == 0) throw new IOException("The AK or SK file is empty");

        if (!Sdk.HPNet_Init(ak, sk)) return NonZero(Sdk.HPNet_GetLastError());
        var ptr = Marshal.AllocHGlobal(Marshal.SizeOf<PlatformAddr>());
        try
        {
            Marshal.StructureToPtr(new PlatformAddr { szAddr = domain, szRes = "" }, ptr, false);
            if (!Sdk.HPNet_SetLocalConfig(Sdk.PlatformAddrConfig, ptr)) return NonZero(Sdk.HPNet_GetLastError());
        }
        finally { Marshal.FreeHGlobal(ptr); }
        return 0;
    }

    static int NonZero(int error) => error == 0 ? -1 : error;

    static int Start(string serial, int channel, int streamType, string safeKey, PreviewCallBack callback, out int error)
    {
        _callback = callback;
        var param = new PreviewParam { hPlayWnd = IntPtr.Zero, iStreamType = streamType, pDataCallBack = callback, szSafeKey = safeKey, szRes = "" };
        int handle = Sdk.HPNet_StartRealPlay(serial, channel, ref param, IntPtr.Zero);
        error = handle < 0 ? NonZero(Sdk.HPNet_GetLastError()) : 0;
        return handle;
    }

    /// --start / --stop (yyyyMMddTHHmmss, no spaces for the command line) in the SDK's format.
    static string SdkTime(string name) =>
        DateTime.ParseExact(Need(name), "yyyyMMdd'T'HHmmss", System.Globalization.CultureInfo.InvariantCulture).ToString("yyyy-MM-dd HH:mm:ss");

    static int StartPlayback(string serial, int channel, string safeKey, PreviewCallBack callback, out int error)
    {
        _callback = callback;
        var param = new PlaybackParam { hPlayWnd = IntPtr.Zero, iChannelNo = channel, pDataCallBack = callback,
                                        szStartTime = SdkTime("start"), szStopTime = SdkTime("stop"), szSafeKey = safeKey, szRes = "" };
        int handle = Sdk.HPNet_StartPlayBack(serial, ref param, IntPtr.Zero);
        error = handle < 0 ? NonZero(Sdk.HPNet_GetLastError()) : 0;
        return handle;
    }

    // ---- probe ----

    static int Probe(string serial, int channel, string safeKey)
    {
        var streams = new List<object>();
        int firstError = 0;
        foreach (var (label, type) in new[] { ("main", 0), ("sub", 1) })
        {
            var buffer = new MemoryStream();
            (string? video, string? audio) found = (null, null);
            var done = new ManualResetEventSlim();
            int handle = Start(serial, channel, type, safeKey, (_, _, subType, data, len, _) =>
            {
                if (subType != Sdk.StreamData || len <= 0 || data == IntPtr.Zero) return;
                lock (buffer)
                {
                    if (done.IsSet || buffer.Length > 4_000_000) return;
                    var chunk = new byte[len];
                    Marshal.Copy(data, chunk, 0, len);
                    buffer.Write(chunk, 0, len);
                    found = ProgramStreamMap.Codecs(buffer.GetBuffer(), (int)buffer.Length);
                    if (found.video != null) done.Set();
                }
            }, out int error);
            if (handle < 0)
            {
                if (type == 0) { firstError = error; break; }   // no main stream: the device cannot be used
                continue;                                        // the sub stream is optional
            }
            done.Wait(TimeSpan.FromSeconds(type == 0 ? 12 : 6));
            Sdk.HPNet_StopRealPlay(handle);
            long received;
            lock (buffer) { received = buffer.Length; done.Set(); }
            if (received > 0) streams.Add(new { label, codec = found.video, audio = found.audio });
            else if (type == 0) { firstError = -2; break; }      // started, but no video arrived
        }
        Sdk.HPNet_Fini();
        if (streams.Count == 0) return Fail("probe", firstError == -2 ? "data" : "start", firstError);
        Console.WriteLine(JsonSerializer.Serialize(new { ok = true, streams }));
        return 0;
    }

    // ---- stream ----

    static int Stream(string serial, int channel, string safeKey, bool playback)
    {
        string output = Need("out");
        int streamType = int.Parse(Opt.GetValueOrDefault("stream") ?? "0");
        string video = Opt.ContainsKey("transcode")
            ? "-c:v libx264 -preset veryfast -tune zerolatency -profile:v baseline -pix_fmt yuv420p -g 30"
            : "-c:v copy";

        // The SDK callback can deliver several small MPEG chunks per frame. Keep enough
        // headroom for short FFmpeg/RTSP stalls without declaring the stream dead.
        var queue = new BlockingCollection<byte[]>(12000);
        long lastData = Environment.TickCount64;
        bool overflow = false;
        // FFmpeg guesses the audio codec (wrongly) when it meets audio before the stream map, so nothing is
        // passed on until the first map has arrived; the stream then starts at the pack that carries it.
        var head = new MemoryStream();
        var mapped = new ManualResetEventSlim();
        string? audioCodec = null;
        bool ended = false;   // playback only: the recording is finished (or the device has none for this time)
        PreviewCallBack onData = (_, type, subType, data, len, _) =>
        {
            if (playback && type == Sdk.Message)
            {
                if (subType is Sdk.ArchiveEnd or Sdk.ArchiveException) ended = true;
                return;
            }
            if (subType != Sdk.StreamData || len <= 0 || data == IntPtr.Zero) return;
            var chunk = new byte[len];
            Marshal.Copy(data, chunk, 0, len);
            Interlocked.Exchange(ref lastData, Environment.TickCount64);
            lock (head)
            {
                if (!mapped.IsSet)
                {
                    if (head.Length > 8_000_000) { overflow = true; return; }
                    head.Write(chunk, 0, len);
                    var (found, audio, at) = ProgramStreamMap.Find(head.GetBuffer(), (int)head.Length);
                    if (found == null) return;
                    int from = ProgramStreamMap.PackStart(head.GetBuffer(), at);
                    chunk = head.GetBuffer()[from..(int)head.Length];
                    audioCodec = audio;
                    mapped.Set();
                }
            }
            if (!queue.IsAddingCompleted && !queue.TryAdd(chunk)) overflow = true;   // FFmpeg is not keeping up
        };
        int handle = playback ? StartPlayback(serial, channel, safeKey, onData, out int error)
                              : Start(serial, channel, streamType, safeKey, onData, out error);
        void Stop() { if (playback) Sdk.HPNet_StopPlayBack(handle); else Sdk.HPNet_StopRealPlay(handle); }
        if (handle < 0)
        {
            Sdk.HPNet_Fini();
            return Fail("stream", "start", error);
        }
        if (!mapped.Wait(TimeSpan.FromSeconds(20)))
        {
            Stop();
            Sdk.HPNet_Fini();
            return Fail("stream", "data", -2);
        }

        // The device's audio and video clocks are unrelated, so both are re-stamped with the arrival time.
        string audioIn = audioCodec is "aac" ? "-c:a aac " : "";
        var ffmpeg = Process.Start(new ProcessStartInfo
        {
            FileName = Opt.GetValueOrDefault("ffmpeg") ?? "ffmpeg",
            Arguments = "-hide_banner -loglevel error -use_wallclock_as_timestamps 1 -analyzeduration 1500000 -probesize 1000000 "
                        + $"-f mpeg {audioIn}-i pipe:0 -map 0:v:0 -map 0:a:0? {video} -c:a libopus -f rtsp -rtsp_transport tcp \"{output}\"",
            RedirectStandardInput = true,
            UseShellExecute = false,
        }) ?? throw new IOException("FFmpeg could not be started");

        var writer = new Thread(() =>
        {
            try
            {
                var stdin = ffmpeg.StandardInput.BaseStream;
                // BaseStream is already buffered by the pipe. Flushing every SDK chunk
                // turns a burst of small chunks into a synchronous pipe write and makes
                // the callback queue overflow even when FFmpeg can keep up overall.
                foreach (var chunk in queue.GetConsumingEnumerable()) stdin.Write(chunk, 0, chunk.Length);
            }
            catch (IOException) { }   // FFmpeg closed its input: the main loop sees it exit
        }) { IsBackground = true };
        writer.Start();

        string reason = "FFmpeg stopped";
        while (!ffmpeg.WaitForExit(1000))
        {
            if (overflow) { reason = "FFmpeg could not keep up with the stream"; break; }
            if (ended && queue.Count == 0) { reason = "end of the recording"; break; }
            if (Environment.TickCount64 - Interlocked.Read(ref lastData) > 20_000) { reason = "no video from the device for 20 s"; break; }
        }
        Console.Error.WriteLine("hpnet-worker: stopping, " + reason);
        queue.CompleteAdding();
        Stop();
        try { if (!ffmpeg.HasExited) ffmpeg.Kill(); } catch (InvalidOperationException) { }
        Sdk.HPNet_Fini();
        return 1;   // non-zero: the gateway restarts the stream while someone is still watching
    }
}

/// Reads the codecs from the MPEG program stream map (start code 00 00 01 BC) the device sends with each key frame.
static class ProgramStreamMap
{
    public static (string? video, string? audio) Codecs(byte[] b, int length)
    {
        var (video, audio, _) = Find(b, length);
        return (video, audio);
    }

    /// Offset of the pack header (00 00 01 BA) that the map at `mapOffset` belongs to; the map itself if none precedes it.
    public static int PackStart(byte[] b, int mapOffset)
    {
        for (int i = mapOffset - 4; i >= 0; i--)
            if (b[i] == 0 && b[i + 1] == 0 && b[i + 2] == 1 && b[i + 3] == 0xBA) return i;
        return mapOffset;
    }

    /// The codecs of the first complete map and its offset; video is null while there is none.
    public static (string? video, string? audio, int offset) Find(byte[] b, int length)
    {
        for (int i = 0; i + 12 <= length; i++)
        {
            if (b[i] != 0 || b[i + 1] != 0 || b[i + 2] != 1 || b[i + 3] != 0xBC) continue;
            int mapLength = (b[i + 4] << 8) | b[i + 5];
            int end = i + 6 + mapLength - 4;                    // the last 4 bytes are a CRC
            if (end > length) return (null, null, 0);           // the map is not complete yet
            int p = i + 8;
            p += 2 + ((b[p] << 8) | b[p + 1]);                  // program stream info
            p += 2;                                             // elementary stream map length
            string? video = null, audio = null;
            while (p + 4 <= end)
            {
                int type = b[p], id = b[p + 1];
                if (id >= 0xE0 && id <= 0xEF) video ??= type switch { 0x1B => "h264", 0x24 => "h265", 0x10 => "mpeg4", _ => $"type_{type:x2}" };
                else if (id >= 0xC0 && id <= 0xDF) audio ??= type switch { 0x0F => "aac", 0x90 => "pcm_alaw", 0x91 => "pcm_mulaw", _ => $"type_{type:x2}" };
                p += 4 + ((b[p + 2] << 8) | b[p + 3]);
            }
            if (video != null) return (video, audio, i);
        }
        return (null, null, 0);
    }
}
