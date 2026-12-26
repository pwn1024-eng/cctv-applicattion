import Hls from 'hls.js';
import { api, ApiError, MediaSession } from '../api/client';

export type PlayerState = 'connecting' | 'live' | 'reconnecting' | 'error';
export interface PlayerInfo { state: PlayerState; mode?: 'webrtc' | 'hls'; message?: string; quality?: string; transcode?: boolean }

// A camera that comes back is picked up again within this time (the gateway keeps live streams connected, so a retry is cheap).
const MAX_BACKOFF_MS = 10_000;
const TOKEN_RENEW_MS = 60_000;
// Longest wait for the browser's own network candidates. The gateway's address is in its answer, so
// the connection does not depend on a complete list; waiting longer only delays the first picture.
const ICE_GATHER_MS = 150;
// The tiles of one wall page start together: their streams are asked for in a single request (see liveSession) and
// the gateway already holds them, so a page is up in about a second. More tiles than one page holds wait their turn,
// and a stream that is slow to start is not allowed to hold up the rest.
const MAX_STARTING = 36;
const START_SLOT_MS = 3000;   // longest one stream holds a start slot
// Tiles that ask for a stream within this time of each other (ms) share one request to the server.
const SESSION_BATCH_MS = 15;
// Shortest buffer the browser may hold before showing a live WebRTC picture (ms): less delay behind the camera.
const LIVE_JITTER_MS = 120;
// A picture that stops moving (the gateway or camera stalled while the connection stayed open) is restarted
// instead of staying frozen, and an HLS picture that has fallen behind live jumps forward.
const WATCH_MS = 4000;
const STALL_CHECKS = 3;         // checks in a row without progress (about 12 s) before the stream is restarted
const MAX_HLS_LATENCY_S = 6;    // behind live by more than this (seconds): jump to the live edge
// A browser sets up its WebRTC machinery when the first connection is made, which can take seconds on a busy
// computer. Done once here, shortly after the app loads (the sign-in page), so the first camera does not wait for it.
window.setTimeout(() => { try { new RTCPeerConnection().close(); } catch { /* no WebRTC: HLS is used */ } }, 1200);
// A connected live picture whose tile has just closed (a camera opened full screen, or stepped to the next one) stays
// connected for this long (ms). A view of the same camera and stream that opens meanwhile takes it over and shows
// the picture at once, instead of building a new connection (which takes seconds on a busy computer).
const PARK_MS = 3000;
interface Parked { pc: RTCPeerConnection; stream: MediaStream; label: string; transcode: boolean; timer: number }
const parked = new Map<string, Parked>();
function dropParked(cameraId: string) {
  const p = parked.get(cameraId);
  if (!p) return;
  window.clearTimeout(p.timer);
  parked.delete(cameraId);
  p.pc.onconnectionstatechange = null;
  p.pc.close();
}
let starting = 0;
const startQueue: (() => void)[] = [];
function enterStartQueue(): Promise<() => void> {
  return new Promise((resolve) => {
    const grant = () => {
      starting += 1;
      let left = false;
      resolve(() => { if (left) return; left = true; starting -= 1; startQueue.shift()?.(); });
    };
    if (starting < MAX_STARTING) grant(); else startQueue.push(grant);
  });
}

type BatchAnswer = { sessions: Record<string, MediaSession | { error: { status: number; reason_code: string; message: string } }> };
interface Waiting { cameraId: string; resolve: (s: MediaSession) => void; reject: (e: unknown) => void }
const waiting = new Map<string, Waiting[]>();   // by quality
let batchSupported = true;                       // false once the server turned out not to have the batch request

const single = (cameraId: string, quality: string) => api<MediaSession>('POST', '/media/sessions', { camera_id: cameraId, quality });

/** A live stream session. The tiles of a wall ask together, so the server answers them all in one request. */
function liveSession(cameraId: string, quality: string): Promise<MediaSession> {
  if (!batchSupported) return single(cameraId, quality);
  return new Promise((resolve, reject) => {
    let list = waiting.get(quality);
    if (!list) {
      const mine: Waiting[] = list = [];
      waiting.set(quality, mine);
      window.setTimeout(() => { waiting.delete(quality); void sendBatch(quality, mine); }, SESSION_BATCH_MS);
    }
    list.push({ cameraId, resolve, reject });
  });
}

async function sendBatch(quality: string, list: Waiting[]) {
  const alone = (w: Waiting) => single(w.cameraId, quality).then(w.resolve, w.reject);
  if (list.length === 1) return alone(list[0]!);
  let answer: BatchAnswer;
  try {
    answer = await api<BatchAnswer>('POST', '/media/sessions/batch', { camera_ids: [...new Set(list.map((w) => w.cameraId))], quality });
  } catch (e) {
    const status = (e as ApiError).status;
    if (status === 404 || status === 405) {   // an older server: ask one by one, as before
      batchSupported = false;
      list.forEach((w) => void alone(w));
    } else list.forEach((w) => w.reject(e));
    return;
  }
  for (const w of list) {
    const s = answer.sessions?.[w.cameraId];
    if (!s) w.reject(new ApiError(404, 'NOT_FOUND', 'Camera not found'));
    else if ('error' in s) w.reject(new ApiError(s.error.status, s.error.reason_code, s.error.message));
    else w.resolve(s);
  }
}

/**
 * Plays one camera. Strategy: WebRTC (WHEP) -> HLS fallback -> retry with
 * exponential backoff + jitter. The browser only ever sees tokenised media
 * URLs from /media/sessions; it never receives a camera address or credential.
 */
export class PlayerController {
  private pc: RTCPeerConnection | null = null;
  private hls: Hls | null = null;
  private stopped = false;
  private attempt = 0;
  private retryTimer: number | undefined;
  private renewTimer: number | undefined;
  private watchTimer: number | undefined;
  private token = '';
  private played = false;
  /** The WebRTC picture that is playing (set only while it is live): what a following view may take over. */
  private live: { stream: MediaStream; label: string; transcode: boolean } | null = null;

  constructor(
    private video: HTMLVideoElement,
    private cameraId: string,
    private quality: string,
    private onChange: (info: PlayerInfo) => void,
    /** Recorded playback from the device's storage, starting at this time (ISO with UTC offset), instead of live. */
    private playbackStart?: string,
    /** A camera the user opened on purpose (full screen, playback) starts at once instead of waiting behind the wall. */
    private urgent = false,
  ) {}

  start() { void this.connect(); }

  stop() {
    this.stopped = true;
    this.park();
    this.teardown();
  }

  /** Keeps a connected live picture for a moment (see PARK_MS) instead of closing it. */
  private park() {
    const pc = this.pc, live = this.live;
    if (!pc || !live || this.playbackStart || pc.connectionState !== 'connected') return;
    dropParked(this.cameraId);
    pc.onconnectionstatechange = () => { if (['failed', 'disconnected', 'closed'].includes(pc.connectionState)) dropParked(this.cameraId); };
    parked.set(this.cameraId, { pc, ...live, timer: window.setTimeout(() => dropParked(this.cameraId), PARK_MS) });
    this.pc = null;   // teardown must not close it
  }

  /** Takes over the picture of a tile that has just closed, when it is the same stream this view asks for. */
  private adopt(): boolean {
    const p = parked.get(this.cameraId);
    if (!p || this.playbackStart) return false;
    const wanted = this.quality === 'high' || this.quality === 'main' ? 'main' : 'sub';   // as pick_stream() on the server
    if (p.label !== wanted || ['failed', 'disconnected', 'closed'].includes(p.pc.connectionState)) return false;
    window.clearTimeout(p.timer);
    parked.delete(this.cameraId);
    this.pc = p.pc;
    this.watchConnection(p.pc);
    this.live = { stream: p.stream, label: p.label, transcode: p.transcode };
    this.video.srcObject = p.stream;
    this.attempt = 0;
    this.played = true;
    this.video.play().catch(() => { /* autoplay is muted; ignore */ });
    this.onChange({ state: 'live', mode: 'webrtc', quality: p.label, transcode: p.transcode });
    this.watch();
    return true;
  }

  private watchConnection(pc: RTCPeerConnection) {
    pc.onconnectionstatechange = () => {
      if (this.pc === pc && ['failed', 'disconnected', 'closed'].includes(pc.connectionState)) this.retry('Connection lost');
    };
  }

  private teardown() {
    this.live = null;
    window.clearTimeout(this.retryTimer);
    window.clearInterval(this.renewTimer);
    window.clearInterval(this.watchTimer);
    if (this.pc) { this.pc.onconnectionstatechange = null; this.pc.close(); this.pc = null; }
    if (this.hls) { this.hls.destroy(); this.hls = null; }
    this.video.srcObject = null;
    this.video.removeAttribute('src');
  }

  private session(): Promise<MediaSession> {
    if (this.playbackStart) return api<MediaSession>('POST', '/media/playback', { camera_id: this.cameraId, start: this.playbackStart });
    return liveSession(this.cameraId, this.quality);
  }

  private async connect() {
    if (this.stopped) return;
    if (this.urgent) return this.open();
    const done = await enterStartQueue();
    const slot = window.setTimeout(done, START_SLOT_MS);   // a camera that is slow to start must not hold up the others
    try { await this.open(); } finally { window.clearTimeout(slot); done(); }
  }

  private async open() {
    if (this.stopped) return;
    this.teardown();
    if (!this.attempt && this.adopt()) return;   // a tile of this camera has just closed: its picture is already flowing
    this.onChange({ state: this.attempt ? 'reconnecting' : 'connecting' });

    // The WebRTC offer does not depend on the session, so it is prepared while the session is requested.
    const offer = this.prepareOffer();
    offer.catch(() => { /* reported by playWhep */ });

    let s: MediaSession;
    try {
      s = await this.session();
    } catch (e) {
      const err = e as ApiError;
      // Permission problems will not fix themselves; everything else (budget, gateway, network) may.
      if (err.status === 401 || err.status === 403 || err.status === 404) {
        this.teardown();   // closes the prepared offer
        if (!this.stopped) this.onChange({ state: 'error', message: err.message });
        return;
      }
      return this.retry(err.message || 'Could not start the stream');
    }
    if (this.stopped) return;
    this.token = s.token;

    let mode: 'webrtc' | 'hls' = 'webrtc';
    try {
      await this.playWhep(s.whep_url, offer);
    } catch (e) {
      if (this.stopped) return;
      // The recorder had nothing to play: HLS would only wait for the same answer again.
      if (this.playbackStart && (e as Error).message === 'WHEP 404') return this.retry('No recording was found at this time');
      if (this.pc) { this.pc.onconnectionstatechange = null; this.pc.close(); this.pc = null; }
      this.video.srcObject = null;
      mode = 'hls';
      try {
        await this.playHls(s.hls_url);
      } catch {
        return this.retry('The stream could not be started (camera offline or media gateway unreachable)');
      }
    }
    if (this.stopped) { this.teardown(); return; }
    this.attempt = 0;
    this.played = true;
    const stream = this.video.srcObject;
    if (mode === 'webrtc' && stream instanceof MediaStream) this.live = { stream, label: s.quality, transcode: s.needs_transcode };
    this.video.play().catch(() => { /* autoplay is muted; ignore */ });
    this.onChange({ state: 'live', mode, quality: s.quality, transcode: s.needs_transcode });
    if (!this.playbackStart) this.watch();
  }

  /** Live pictures only: restarts a frozen stream and pulls a late HLS stream back to the live edge. */
  private watch() {
    let last = -1, still = 0;
    this.watchTimer = window.setInterval(() => {
      const v = this.video;
      if (this.stopped || v.paused || document.hidden) { still = 0; return; }   // a hidden tab may pause its pictures: not a fault
      if (this.hls && this.hls.latency > MAX_HLS_LATENCY_S && this.hls.liveSyncPosition) v.currentTime = this.hls.liveSyncPosition;
      still = v.currentTime === last ? still + 1 : 0;
      last = v.currentTime;
      if (still >= STALL_CHECKS) this.retry('The picture stopped, reconnecting');
    }, WATCH_MS);
  }

  private retry(message: string) {
    if (this.stopped) return;
    this.teardown();
    if (this.playbackStart) {   // a recording is not retried: reconnecting would start it from the beginning again
      this.onChange({ state: 'error', message: this.played ? 'Playback stopped (end of the recording). Pick another time to continue.' : message });
      return;
    }
    this.attempt += 1;
    const delay = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** (this.attempt - 1)) + Math.random() * 500;
    this.onChange({ state: 'reconnecting', message });
    this.retryTimer = window.setTimeout(() => void this.connect(), delay);
  }

  private async prepareOffer(): Promise<RTCPeerConnection> {
    const pc = new RTCPeerConnection({ iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] });
    this.pc = pc;
    pc.addTransceiver('video', { direction: 'recvonly' });
    pc.addTransceiver('audio', { direction: 'recvonly' });
    pc.ontrack = (e) => {
      if (!this.playbackStart) {
        const rx = e.receiver as RTCRtpReceiver & { jitterBufferTarget?: number | null; playoutDelayHint?: number };
        try { if ('jitterBufferTarget' in rx) rx.jitterBufferTarget = LIVE_JITTER_MS; } catch { /* not supported by this browser */ }
        try { if ('playoutDelayHint' in rx) rx.playoutDelayHint = LIVE_JITTER_MS / 1000; } catch { /* not supported by this browser */ }
      }
      if (e.streams[0]) this.video.srcObject = e.streams[0];
    };
    await pc.setLocalDescription(await pc.createOffer());
    await iceGatheringDone(pc, ICE_GATHER_MS);
    return pc;
  }

  private async playWhep(url: string, offer: Promise<RTCPeerConnection>) {
    const pc = await offer;
    const r = await fetch(new URL(url, window.location.href), {
      method: 'POST', headers: { 'Content-Type': 'application/sdp' }, body: pc.localDescription!.sdp,
      signal: AbortSignal.timeout(20_000),   // an on-demand source can take a while to start
    });
    if (!r.ok) throw new Error(`WHEP ${r.status}`);
    await pc.setRemoteDescription({ type: 'answer', sdp: await r.text() });

    await new Promise<void>((resolve, reject) => {
      const timer = window.setTimeout(() => reject(new Error('ICE timeout')), 8000);
      const check = () => {
        if (pc.connectionState === 'connected') { window.clearTimeout(timer); resolve(); }
        else if (pc.connectionState === 'failed' || pc.connectionState === 'closed') { window.clearTimeout(timer); reject(new Error('ICE failed')); }
      };
      pc.onconnectionstatechange = check;
      check();
    });
    this.watchConnection(pc);
  }

  private async playHls(url: string) {
    const absolute = new URL(url, window.location.href).toString();
    if (Hls.isSupported()) {
      const hls = new Hls({
        lowLatencyMode: true,
        // Stay close to live: start about two segments behind, speed up a little to recover from a late start,
        // and keep little old video around.
        liveSyncDurationCount: 2,
        liveMaxLatencyDurationCount: 5,
        maxLiveSyncPlaybackRate: 1.5,
        backBufferLength: 10,
        // Every playlist/segment request carries the current (renewed) token.
        xhrSetup: (xhr, reqUrl) => {
          const u = new URL(reqUrl, window.location.href);
          u.searchParams.set('token', this.token);
          xhr.open('GET', u.toString(), true);
        },
      });
      this.hls = hls;
      await new Promise<void>((resolve, reject) => {
        const timer = window.setTimeout(() => reject(new Error('HLS timeout')), 25_000);
        hls.on(Hls.Events.MANIFEST_PARSED, () => { window.clearTimeout(timer); resolve(); });
        hls.on(Hls.Events.ERROR, (_e, data) => { if (data.fatal) { window.clearTimeout(timer); reject(new Error(data.details)); } });
        hls.loadSource(absolute);
        hls.attachMedia(this.video);
      });
      hls.on(Hls.Events.ERROR, (_e, data) => { if (data.fatal && this.hls === hls) this.retry('Stream interrupted'); });
      // Playback tokens are short-lived; renew while HLS keeps requesting segments.
      this.renewTimer = window.setInterval(async () => {
        try { this.token = (await this.session()).token; } catch { /* next segment request will fail and trigger retry */ }
      }, TOKEN_RENEW_MS);
    } else if (this.video.canPlayType('application/vnd.apple.mpegurl')) {
      this.video.src = absolute;   // Safari: native HLS
    } else {
      throw new Error('HLS not supported');
    }
  }
}

function iceGatheringDone(pc: RTCPeerConnection, timeoutMs: number): Promise<void> {
  if (pc.iceGatheringState === 'complete') return Promise.resolve();
  return new Promise((resolve) => {
    const timer = window.setTimeout(resolve, timeoutMs);
    pc.addEventListener('icegatheringstatechange', () => {
      if (pc.iceGatheringState === 'complete') { window.clearTimeout(timer); resolve(); }
    });
  });
}
