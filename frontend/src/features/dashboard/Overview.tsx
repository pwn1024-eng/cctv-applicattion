import { CSSProperties, useCallback, useEffect, useMemo, useState } from 'react';
import { api, Camera, DeviceGroup, FleetStatus, loadGroups, Recorder } from '../../api/client';
import type { Alert } from '../../App';
import { AdapterTag, Icon, PageHead, Skeleton, StatusPill } from '../../ui';

const STATES = ['online', 'degraded', 'offline', 'unknown'] as const;
const LABEL: Record<string, string> = { online: 'Online', degraded: 'Unstable', offline: 'Offline', unknown: 'Not checked' };
const COLOR: Record<string, string> = { online: 'var(--ok)', degraded: 'var(--warn)', offline: 'var(--bad)', unknown: 'var(--idle)' };

/** "5 min ago" for a server timestamp (which may come without a time-zone marker). */
function ago(stamp?: string | null): string {
  if (!stamp) return '—';
  const t = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(stamp) ? stamp : `${stamp}Z`).getTime();
  if (Number.isNaN(t)) return '—';
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

/** Ring chart of the camera states: one arc per state, the centre shows the share that is online. */
function Donut({ counts, total }: { counts: Record<string, number>; total: number }) {
  const R = 52, C = 2 * Math.PI * R;
  let offset = 0;
  const online = total ? Math.round((counts.online! / total) * 100) : 0;
  return (
    <svg className="donut" viewBox="0 0 140 140" role="img" aria-label={`${online}% of cameras online`}>
      <circle cx="70" cy="70" r={R} fill="none" stroke="var(--line)" strokeWidth="16" />
      {total > 0 && STATES.map((st) => {
        const len = (counts[st]! / total) * C;
        if (!len) return null;
        const arc = <circle key={st} cx="70" cy="70" r={R} fill="none" stroke={COLOR[st]} strokeWidth="16" strokeDasharray={`${len} ${C - len}`}
          strokeDashoffset={-offset} transform="rotate(-90 70 70)"><title>{LABEL[st]}: {counts[st]}</title></circle>;
        offset += len;
        return arc;
      })}
      <text x="70" y="68" textAnchor="middle" className="donut-num">{online}%</text>
      <text x="70" y="86" textAnchor="middle" className="donut-cap">online</text>
    </svg>
  );
}

/** The landing page: fleet health at a glance, what needs attention, recorders and device groups. */
export function Overview({ cameras: allCameras, status, loading, error, alerts, onRefresh, onLive, onGroup, onDevices }: {
  cameras: Camera[]; status: FleetStatus | null; loading: boolean; error: string; alerts: Alert[];
  onRefresh: () => void; onLive: (cameraId?: string) => void; onGroup: (groupId: string) => void; onDevices: () => void;
}) {
  const [recorders, setRecorders] = useState<Recorder[]>([]);
  const [groups, setGroups] = useState<DeviceGroup[]>([]);
  const [extraLoading, setExtraLoading] = useState(true);

  const loadExtra = useCallback(async () => {
    const [r, g] = await Promise.all([api<Recorder[]>('GET', '/recorders').catch(() => [] as Recorder[]), loadGroups().catch(() => [] as DeviceGroup[])]);
    setRecorders(r); setGroups(g); setExtraLoading(false);
  }, []);
  useEffect(() => { void loadExtra(); }, [loadExtra]);

  const cameras = useMemo(() => allCameras.filter((c) => c.enabled), [allCameras]);
  const health = (c: Camera) => { const s = status?.cameras[c.id] || c.status; return (STATES as readonly string[]).includes(s) ? s : 'unknown'; };
  const counts = useMemo(() => {
    const n: Record<string, number> = { online: 0, degraded: 0, offline: 0, unknown: 0 };
    for (const c of cameras) n[health(c)]! += 1;
    return n;
  }, [cameras, status]);   // eslint-disable-line react-hooks/exhaustive-deps
  const total = cameras.length;
  const online = total ? Math.round((counts.online! / total) * 100) : 0;
  const attention = cameras.filter((c) => health(c) === 'offline' || health(c) === 'degraded')
    .sort((a, b) => (health(a) === 'offline' ? 0 : 1) - (health(b) === 'offline' ? 0 : 1)).slice(0, 8);
  const recorderName = Object.fromEntries(recorders.map((r) => [r.id, r.name]));
  const channels = recorders.reduce((n, r) => n + r.channel_count, 0);

  // Cameras per connection method, most used first.
  const methods = useMemo(() => {
    const by: Record<string, number> = {};
    for (const c of cameras) { const k = c.adapter || ''; by[k] = (by[k] || 0) + 1; }
    return Object.entries(by).sort((a, b) => b[1] - a[1]);
  }, [cameras]);

  if (error) return <div className="error">{error}</div>;
  if (loading) {
    return (
      <div className="page">
        <PageHead title="Dashboard" sub="Monitoring overview" />
        <div className="stats">{[0, 1, 2, 3, 4, 5].map((i) => <div className="stat" key={i}><Skeleton rows={2} /></div>)}</div>
      </div>
    );
  }

  const stats: { key: string; icon: string; label: string; value: number | string; sub: string; tone?: string }[] = [
    { key: 'cameras', icon: 'camera', label: 'Cameras', value: total, sub: allCameras.length > total ? `${allCameras.length - total} disabled` : 'all enabled' },
    { key: 'online', icon: 'check', label: 'Online', value: counts.online!, sub: `${online}% of cameras`, tone: 'ok' },
    { key: 'degraded', icon: 'alert', label: 'Unstable', value: counts.degraded!, sub: 'intermittent signal', tone: counts.degraded ? 'warn' : '' },
    { key: 'offline', icon: 'x', label: 'Offline', value: counts.offline!, sub: 'no signal', tone: counts.offline ? 'bad' : '' },
    { key: 'recorders', icon: 'server', label: 'Recorders', value: recorders.length, sub: `${channels} channel${channels === 1 ? '' : 's'}` },
    { key: 'groups', icon: 'folder', label: 'Device groups', value: groups.length, sub: groups.length ? 'saved' : 'none yet' },
  ];

  return (
    <div className="page">
      <PageHead title="Dashboard" sub="Live health of your cameras, recorders and device groups">
        <button onClick={() => { onRefresh(); void loadExtra(); }}><Icon name="refresh" size={15} /> Refresh</button>
        <button className="primary" onClick={() => onLive()}><Icon name="camera" size={15} /> Open Live View</button>
      </PageHead>

      <div className="stats">
        {stats.map((s) => (
          <div key={s.key} className={`stat ${s.tone ? `stat-${s.tone}` : ''}`}>
            <span className="stat-icon"><Icon name={s.icon} size={18} /></span>
            <div><span className="stat-label">{s.label}</span><b>{s.value}</b><small className="muted">{s.sub}</small></div>
          </div>
        ))}
      </div>

      {total === 0 && (
        <div className="card empty"><Icon name="camera" size={34} /><h3>No cameras yet</h3>
          <p className="muted">Add a camera or a DVR / NVR from the Devices page and its health will show up here.</p>
          <button className="primary" onClick={onDevices}><Icon name="server" size={16} /> Go to Devices</button>
        </div>
      )}

      <div className="dash-grid">
        <section className="card">
          <h3>Camera health</h3>
          <div className="health">
            <Donut counts={counts} total={total} />
            <ul className="legend-list">
              {STATES.map((st) => (
                <li key={st}><span className="swatch" style={{ background: COLOR[st] }} />{LABEL[st]}<b>{counts[st]}</b>
                  <small className="muted">{total ? Math.round((counts[st]! / total) * 100) : 0}%</small></li>
              ))}
            </ul>
          </div>
        </section>

        <section className="card">
          <h3>Connection methods</h3>
          {methods.length === 0 ? <p className="muted">No cameras yet.</p> : (
            <ul className="bars">
              {methods.map(([adapter, n]) => (
                <li key={adapter || 'none'}>
                  <span className="bar-label">{adapter ? <AdapterTag adapter={adapter} /> : <span className="muted">Not set</span>}</span>
                  <span className="bar-track"><span style={{ width: `${(n / total) * 100}%` }} /></span>
                  <b>{n}</b>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card">
          <h3><Icon name="folder" /> Device groups <span className="count-chip">{groups.length}</span></h3>
          {extraLoading ? <Skeleton rows={3} /> : groups.length === 0 ? (
            <p className="muted">Group cameras together on the Devices page to watch them as one set.</p>
          ) : (
            <ul className="group-list">
              {groups.slice(0, 6).map((g) => {
                const members = cameras.filter((c) => g.camera_ids.includes(c.id));
                const n: Record<string, number> = { online: 0, degraded: 0, offline: 0, unknown: 0 };
                for (const c of members) n[health(c)]! += 1;
                return (
                  <li key={g.id}>
                    <button className="group-row" onClick={() => onGroup(g.id)} title={`Watch ${g.name} in Live View`}>
                      <span className="group-name"><b>{g.name}</b><small className="muted">{members.length} camera{members.length === 1 ? '' : 's'}</small></span>
                      <span className="health-bar">
                        {STATES.map((st) => n[st]! > 0 && <span key={st} className={`seg seg-${st}`} style={{ flexGrow: n[st] } as CSSProperties} />)}
                      </span>
                      <small className={n.offline ? 'bad' : n.degraded ? 'warn-text' : 'ok'}>{n.online}/{members.length}</small>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <div className="dash-grid wide">
        <section className="card">
          <h3><Icon name="alert" /> Needs attention <span className="count-chip">{counts.offline! + counts.degraded!}</span></h3>
          {counts.offline! + counts.degraded! === 0 ? (
            <p className="muted ok-line"><Icon name="check" size={16} /> Every enabled camera is online{total === 0 ? ' (there are none yet)' : ''}.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Camera</th><th>Source</th><th>Status</th><th>Last seen</th><th /></tr></thead>
                <tbody>
                  {attention.map((c) => (
                    <tr key={c.id}>
                      <td><b>{c.name}</b></td>
                      <td>{c.recorder_id ? `${recorderName[c.recorder_id] || 'Recorder'}, ch ${c.channel_no}` : <span className="mono">{c.host || 'N/A'}</span>}</td>
                      <td><StatusPill status={health(c)} /></td>
                      <td className="muted">{ago(c.last_seen_at)}</td>
                      <td className="actions"><button className="icon-btn" title="Open in Live View" onClick={() => onLive(c.id)}><Icon name="eye" size={16} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {counts.offline! + counts.degraded! > attention.length && <p className="muted small more">Showing {attention.length} of {counts.offline! + counts.degraded!}. See all on the Devices page.</p>}
            </div>
          )}
        </section>

        <section className="card">
          <h3>Recent status changes</h3>
          {alerts.length === 0 ? <p className="muted">No changes since you signed in. Cameras going offline or recovering will be listed here.</p> : (
            <ul className="feed-list">
              {alerts.slice(0, 6).map((a) => (
                <li key={a.id}>
                  <button className="alert-row" onClick={() => onLive(a.cameraId)}>
                    <span className={`dot dot-${a.to}`} />
                    <span className="alert-text"><b>{a.name}</b><small>{a.from} to {a.to}</small></span>
                    <time>{a.at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

        <section className="card">
          <h3><Icon name="server" /> Recorders <span className="count-chip">{recorders.length}</span></h3>
          {extraLoading ? <Skeleton rows={3} /> : recorders.length === 0 ? <p className="muted">No recorders added.</p> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Name</th><th>Host</th><th>Channels</th><th>Status</th></tr></thead>
                <tbody>
                  {recorders.slice(0, 6).map((r) => (
                    <tr key={r.id}><td><b>{r.name}</b></td><td className="mono">{r.host}</td><td>{r.channel_count}</td><td><StatusPill status={r.status} /></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
    </div>
  );
}
