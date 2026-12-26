import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, Camera, canAudit, canOperate, canView, FleetStatus, isAdmin, login, logout, refreshSession, setOnSessionLost, User } from './api/client';
import { Admin } from './features/admin/Admin';
import { Dashboard } from './features/dashboard/Dashboard';
import { Overview } from './features/dashboard/Overview';
import { Devices, DevicesTab } from './features/devices/Devices';
import { AddDevice } from './features/onboarding/AddDevice';
import { Icon, Logo, Spinner, toast, Toaster } from './ui';

type View = 'dashboard' | 'live' | 'devices' | 'add' | 'settings';
export interface Alert { id: number; cameraId: string; name: string; from: string; to: string; at: Date }

const STATUS_POLL_MS = 10_000;
type Theme = 'light' | 'dark';

function savedTheme(): Theme {
  try { return localStorage.getItem('theme') === 'dark' ? 'dark' : 'light'; } catch { return 'light'; }
}

// The address bar follows the page (#/dashboard, #/live, #/devices/groups, #/devices/list, #/devices/new,
// #/settings), so every page can be bookmarked and the browser's back button works.
const HASH = { dashboard: '#/dashboard', live: '#/live', groups: '#/devices/groups', devices: '#/devices/list', add: '#/devices/new', settings: '#/settings' };
interface Route { view: View | null; tab: DevicesTab }
function readRoute(): Route {
  switch (window.location.hash.replace(/^#\/?/, '')) {
    case 'dashboard': return { view: 'dashboard', tab: 'groups' };
    case 'live': return { view: 'live', tab: 'groups' };
    case 'devices': case 'devices/groups': return { view: 'devices', tab: 'groups' };
    case 'devices/list': return { view: 'devices', tab: 'devices' };
    case 'devices/new': return { view: 'add', tab: 'devices' };
    case 'settings': return { view: 'settings', tab: 'groups' };
    default: return { view: null, tab: 'groups' };
  }
}

/** The page to show: the one in the address bar when this role may open it, otherwise the role's home page. */
function pageFor(route: Route, user: User | null): View {
  if (!user) return 'dashboard';
  const home: View = canView(user) ? 'dashboard' : 'settings';   // an auditor only sees the audit log
  const view = route.view ?? home;
  if (view === 'settings') return canAudit(user) ? view : home;
  if (!canView(user)) return home;
  if (view === 'add') return isAdmin(user) ? view : 'devices';
  return view;
}

export function App() {
  const [theme, setTheme] = useState<Theme>(savedTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('theme', theme); } catch { /* private window: the choice lasts for this visit */ }
  }, [theme]);

  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [route, setRoute] = useState<Route>(readRoute);
  const [liveGroup, setLiveGroup] = useState('');
  const [focusId, setFocusId] = useState<string | null>(null);
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [fleetLoading, setFleetLoading] = useState(true);
  const [fleetError, setFleetError] = useState('');
  const [status, setStatus] = useState<FleetStatus | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [unseen, setUnseen] = useState(0);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [palette, setPalette] = useState(false);
  const lastStatus = useRef<Record<string, string> | null>(null);
  const cameraNames = useRef<Record<string, string>>({});

  const view = pageFor(route, user);

  useEffect(() => {
    const onHash = () => setRoute(readRoute());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  // A page this role may not open (an old bookmark, a typed address) shows the role's home page; the address follows.
  useEffect(() => {
    if (user && route.view && route.view !== view) window.location.replace(view === 'devices' ? HASH.groups : HASH[view]);
  }, [user, route.view, view]);

  useEffect(() => {
    setOnSessionLost(() => setUser(null));
    refreshSession().then((u) => {   // restore the session from the HttpOnly refresh cookie
      setUser(u);
      setLoading(false);
    });
  }, []);

  const viewer = !!user && canView(user);

  const loadFleet = useCallback(async () => {
    try {
      const c = await api<Camera[]>('GET', '/cameras');
      setCameras(c);
      cameraNames.current = Object.fromEntries(c.map((x) => [x.id, x.name]));
      setFleetError('');
    } catch (e) { setFleetError((e as Error).message); }
    finally { setFleetLoading(false); }
  }, []);

  // Devices can change on the other pages, so the fleet is re-read whenever the dashboard or live view opens.
  useEffect(() => { if (viewer && (view === 'dashboard' || view === 'live')) void loadFleet(); }, [viewer, view, loadFleet]);

  // One status poll for the whole app: feeds the dashboard, the wall and the alert feed.
  useEffect(() => {
    if (!viewer) return;
    lastStatus.current = null;
    const load = () => api<FleetStatus>('GET', '/status').then((s) => {
      const prev = lastStatus.current;
      if (prev) {
        const changed: Alert[] = [];
        for (const [id, to] of Object.entries(s.cameras)) {
          const from = prev[id];
          if (from && from !== to) changed.push({ id: Date.now() + changed.length, cameraId: id, name: cameraNames.current[id] || 'Camera', from, to, at: new Date() });
        }
        if (changed.length) {
          setAlerts((list) => [...changed.reverse(), ...list].slice(0, 50));
          setUnseen((n) => n + changed.length);
          for (const a of changed.slice(0, 3)) {
            if (a.to === 'offline') toast('bad', `${a.name} went offline`);
            else if (a.to === 'online') toast('ok', `${a.name} is back online`);
            else if (a.to === 'degraded') toast('warn', `${a.name} is unstable`);
          }
        }
      }
      lastStatus.current = s.cameras;
      setStatus(s);
    }).catch(() => {});
    load();
    const timer = window.setInterval(load, STATUS_POLL_MS);
    return () => window.clearInterval(timer);
  }, [viewer]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette((p) => !p); }
      else if (e.key === 'Escape') { setAlertsOpen(false); setProfileOpen(false); }
    };
    // A click anywhere outside the bell or profile menus closes them.
    const onDown = (e: MouseEvent) => {
      if (!(e.target as HTMLElement).closest('.alerts, .profile')) { setAlertsOpen(false); setProfileOpen(false); }
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('mousedown', onDown);
    return () => { window.removeEventListener('keydown', onKey); window.removeEventListener('mousedown', onDown); };
  }, []);

  if (loading) return <div className="center"><div className="boot"><Spinner size={34} /><span className="muted">Starting control room…</span></div></div>;
  if (!user) return <><Login onLogin={(u) => { setUser(u); setFocusId(null); setLiveGroup(''); }} /><Toaster /></>;

  function go(next: 'dashboard' | 'live' | 'devices' | 'add' | 'settings', opts: { tab?: DevicesTab; camera?: string | null; group?: string } = {}) {
    setFocusId(opts.camera ?? null);
    if (opts.group !== undefined) setLiveGroup(opts.group);
    setPalette(false); setAlertsOpen(false); setProfileOpen(false);
    const hash = next === 'devices' ? (opts.tab === 'devices' ? HASH.devices : HASH.groups) : HASH[next];
    if (window.location.hash === hash) setRoute(readRoute()); else window.location.hash = hash;
  }

  const nav: { id: View; label: string; icon: string; show: boolean }[] = [
    { id: 'dashboard', label: 'Dashboard', icon: 'grid', show: canView(user) },
    { id: 'live', label: 'Live View', icon: 'camera', show: canView(user) },
    { id: 'devices', label: 'Devices', icon: 'server', show: canView(user) },
    { id: 'settings', label: 'Settings', icon: 'settings', show: canAudit(user) },
  ];

  return (
    <div className="app">
      <header className="topbar">
        <a className="brand" href={canView(user) ? HASH.dashboard : HASH.settings} aria-label="Lentera CCTV Control Room"
          onClick={(e) => { e.preventDefault(); go(canView(user) ? 'dashboard' : 'settings'); }}>
          <span className="brand-mark"><Logo size={22} /></span><span className="brand-name">Lentera<small>CCTV Control Room</small></span>
        </a>
        <nav className="topnav" aria-label="Main">
          {nav.filter((n) => n.show).map((n) => (
            <button key={n.id} className={n.id === view || (n.id === 'devices' && view === 'add') ? 'nav-item active' : 'nav-item'}
              aria-current={n.id === view ? 'page' : undefined} onClick={() => go(n.id)}><Icon name={n.icon} size={17} /><span>{n.label}</span></button>
          ))}
        </nav>
        <span className="spacer" />
        {viewer && (
          <button className="search-btn" onClick={() => setPalette(true)} title="Jump to a camera" aria-label="Search cameras">
            <Icon name="search" size={16} /><span>Search camera</span><kbd>Ctrl K</kbd>
          </button>
        )}
        {viewer && (
          <div className="alerts">
            <button className="icon-btn" title="Status alerts" aria-label="Status alerts" onClick={() => { setAlertsOpen(!alertsOpen); setProfileOpen(false); setUnseen(0); }}>
              <Icon name="bell" />{unseen > 0 && <span className="count">{unseen > 9 ? '9+' : unseen}</span>}
            </button>
            {alertsOpen && (
              <div className="popover">
                <h3>Status changes</h3>
                {alerts.length === 0 && <p className="muted">No status changes since you signed in. Changes appear here as cameras go offline or recover.</p>}
                {alerts.map((a) => (
                  <button key={a.id} className="alert-row" onClick={() => go('live', { camera: a.cameraId })}>
                    <span className={`dot dot-${a.to}`} />
                    <span className="alert-text"><b>{a.name}</b><small>{a.from} to {a.to}</small></span>
                    <time>{a.at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        <div className="profile">
          <button className="profile-btn" aria-haspopup="menu" aria-expanded={profileOpen} title={user.email}
            onClick={() => { setProfileOpen(!profileOpen); setAlertsOpen(false); }}>
            <span className="avatar">{user.email[0]?.toUpperCase()}</span>
            <span className="profile-name">{user.email}</span><Icon name="down" size={14} />
          </button>
          {profileOpen && (
            <div className="popover profile-menu" role="menu">
              <div className="profile-card">
                <span className="avatar big">{user.email[0]?.toUpperCase()}</span>
                <div><b title={user.email}>{user.email}</b><small className="muted">{user.role.replace('_', ' ')}</small></div>
              </div>
              <button className="menu-item" role="menuitem" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
                <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={16} />{theme === 'dark' ? 'Light theme' : 'Dark theme'}
              </button>
              <button className="menu-item" role="menuitem" onClick={async () => { setProfileOpen(false); await logout(); setUser(null); }}>
                <Icon name="logout" size={16} />Sign out
              </button>
            </div>
          )}
        </div>
      </header>

      <main key={view}>
        {view === 'dashboard' && canView(user) && (
          <Overview cameras={cameras} status={status} loading={fleetLoading} error={fleetError} alerts={alerts} onRefresh={() => void loadFleet()}
            onLive={(camera) => go('live', { camera: camera ?? null, group: '' })} onGroup={(g) => go('live', { group: g })} onDevices={() => go('devices', { tab: 'devices' })} />
        )}
        {view === 'live' && canView(user) && (
          <Dashboard cameras={cameras} status={status} loading={fleetLoading} error={fleetError} admin={isAdmin(user)} operator={canOperate(user)}
            groupId={liveGroup} onGroup={setLiveGroup} focusId={focusId} onFocus={setFocusId} onAddDevice={() => go('add')} />
        )}
        {view === 'devices' && canView(user) && (
          <Devices user={user} tab={route.tab} onTab={(tab) => go('devices', { tab })} onAdd={() => go('add')}
            onView={(camera) => go('live', { camera, group: '' })} onViewGroup={(group) => go('live', { group })} />
        )}
        {view === 'add' && isAdmin(user) && (
          <AddDevice onSaved={() => go('devices', { tab: 'devices' })} onCancel={() => go('devices', { tab: 'devices' })} />
        )}
        {view === 'settings' && canAudit(user) && <Admin user={user} />}
      </main>

      {palette && <Palette cameras={cameras} onClose={() => setPalette(false)} onCamera={(c) => go('live', { camera: c.id })} />}
      <Toaster />
    </div>
  );
}

/** Ctrl+K quick jump to any camera. */
function Palette({ cameras, onClose, onCamera }: { cameras: Camera[]; onClose: () => void; onCamera: (c: Camera) => void }) {
  const [q, setQ] = useState('');
  const [index, setIndex] = useState(0);
  const results = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return cameras.filter((x) => x.enabled && (!needle || x.name.toLowerCase().includes(needle))).slice(0, 12)
      .map((x) => ({ key: `c${x.id}`, icon: 'camera', label: x.name, hint: x.host || 'Camera', run: () => onCamera(x) }));
  }, [q, cameras, onCamera]);
  const active = Math.min(index, Math.max(0, results.length - 1));

  function onKey(e: React.KeyboardEvent) {
    if (e.key === 'Escape') onClose();
    else if (e.key === 'ArrowDown') { e.preventDefault(); setIndex(Math.min(active + 1, results.length - 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setIndex(Math.max(active - 1, 0)); }
    else if (e.key === 'Enter') results[active]?.run();
  }

  return (
    <div className="overlay" onMouseDown={onClose}>
      <div className="palette" onMouseDown={(e) => e.stopPropagation()}>
        <div className="palette-input"><Icon name="search" /><input autoFocus placeholder="Type a camera name…" value={q}
          onChange={(e) => { setQ(e.target.value); setIndex(0); }} onKeyDown={onKey} /></div>
        <div className="palette-list">
          {results.length === 0 && <p className="muted">Nothing matches “{q}”.</p>}
          {results.map((r, i) => (
            <button key={r.key} className={i === active ? 'palette-row active' : 'palette-row'} onMouseEnter={() => setIndex(i)} onClick={r.run}>
              <Icon name={r.icon} size={16} /><span>{r.label}</span><small>{r.hint}</small>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

// Line-art scenes for the decorative camera wall on the sign-in page (viewBox 160x90).
const SCENES = [
  'M0 90L60 50H100L160 90M60 50V20M100 50V20M0 0L60 20H100L160 0M72 50V32H88V50',
  'M0 40H160M10 90L40 40M50 90L70 40M90 90L100 40M130 90V40M160 80L150 40',
  'M0 70H160M40 70V20H120V70M80 20V70M40 45H120',
  'M0 75H160M15 75V15M55 75V15M15 30H55M15 45H55M15 60H55M105 75V15M145 75V15M105 30H145M105 45H145M105 60H145',
  'M0 55H160M60 90L75 55M100 90L85 55M80 90V80M80 72V66M80 61V57M10 55V40M30 55V40M130 55V40M150 55V40M0 44H40M120 44H160',
  'M0 65H160M30 65V45H90V65M110 65V25H140V65M0 20H160',
];

/** Decorative monitoring wall behind the sign-in copy. It shows no real camera data. */
function HeroWall() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const stamp = `${now.toLocaleDateString('en-CA')} ${now.toLocaleTimeString('en-GB')}`;
  return (
    <div className="hero-wall">
      {Array.from({ length: 9 }, (_, i) => {
        const state = i === 3 ? 'lost' : i === 2 ? 'weak' : 'live';
        return (
          <div key={i} className={`feed feed-${state}`}>
            {state !== 'lost' && <svg viewBox="0 0 160 90" preserveAspectRatio="xMidYMid slice"><path d={SCENES[i % SCENES.length]} /></svg>}
            <b>CAM {String(i + 1).padStart(2, '0')}</b>
            {state === 'lost' ? <em>SIGNAL LOST</em> : <><i>{state === 'weak' ? 'WEAK' : 'REC'}</i><time>{stamp}</time></>}
          </div>
        );
      })}
    </div>
  );
}

function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try { onLogin(await login(email, password)); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  }

  return (
    <div className="login-page">
      <section className="login-hero" aria-hidden="true">
        <HeroWall />
        <div className="hero-copy">
          <span className="brand-mark big"><Logo size={30} /></span>
          <h1>Centralised video monitoring for every camera and recorder</h1>
          <p>One control room for cameras and recorders from any vendor.</p>
          <ul className="hero-points">
            <li><Icon name="check" size={16} /> ONVIF, RTSP and brand stream patterns</li>
            <li><Icon name="check" size={16} /> Encrypted device credentials</li>
            <li><Icon name="check" size={16} /> Tamper-evident audit trail</li>
          </ul>
        </div>
      </section>
      <section className="login-side">
        <form className="card login" onSubmit={submit}>
          <div className="brand"><span className="brand-mark"><Logo size={22} /></span><span>Lentera<small>CCTV Control Room</small></span></div>
          <h2>Sign in</h2>
          <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" placeholder="admin@lentera.in" required autoFocus /></label>
          <label>Password
            <span className="input-wrap">
              <input type={show ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
              <button type="button" className="icon-btn" onClick={() => setShow(!show)} title={show ? 'Hide password' : 'Show password'}><Icon name={show ? 'lock' : 'eye'} size={16} /></button>
            </span>
          </label>
          {error && <div className="error shake">{error}</div>}
          <button className="primary big" disabled={busy}>{busy ? <><Spinner size={16} /> Signing in…</> : 'Sign in'}</button>
          <p className="muted small"><Icon name="shield" size={14} /> Sessions are short-lived and every sign-in is audited.</p>
        </form>
      </section>
    </div>
  );
}
