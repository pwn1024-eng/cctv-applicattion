import { CSSProperties, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api, Camera, DeviceGroup, FleetStatus, groupsFromLayout, saveLayout } from '../../api/client';
import { Player } from '../../player/Player';
import { AdapterTag, Icon, Skeleton, snapshot, StatusPill, toast } from '../../ui';

const GRIDS = [1, 4, 9, 16, 25, 36];
const AUTO = 0;            // grid choice "Auto": tiles are sized to fill the screen
const AUTO_PAGE = 36;      // most tiles (camera connections) one Auto page may hold
const GAP = 8;             // px between tiles and between device group panels (matches the CSS)
const HIGH_TILE = 480;     // tiles at least this wide play the main stream (sharp); smaller ones the lighter sub stream
const MIN_TILE = 150;      // tiles are never drawn narrower than this: the wall scrolls instead
const GROUP_W = 14;        // a group panel's side padding + border
const GROUP_H = 42;        // a group panel's header + padding + border
const tileHeight = (w: number) => Math.ceil((w * 9) / 16) + 2;

// `cols` and `breaks` are by position on the wall; `order` lists the group shown at each position.
interface Fit { w: number; cols: number[]; breaks: number[]; order?: number[] }

/**
 * Sizes the wall to the free screen area: the widest 16:9 tile (px) and the columns per group at
 * which everything fits a W x H box. When that would make tiles narrower than MIN_TILE the wall
 * keeps readable tiles and scrolls instead.
 * `framed` groups are device group panels laid out in rows; `breaks` lists the groups that start a new
 * row. Panels may change places when that packs the rows tighter (bigger tiles). An unframed wall is one plain grid (`fixed` columns and rows when a tiles-per-page size is chosen).
 */
function fitWall(counts: number[], W: number, H: number, framed: boolean, fixed = 0): Fit {
  if (!framed) {
    const n = counts[0] || 1;
    let best: Fit = { w: 0, cols: [fixed || 1], breaks: [] };
    for (let c = fixed || 1; c <= (fixed || n); c++) {
      const r = fixed || Math.ceil(n / c);
      const w = Math.floor(Math.min((W - (c - 1) * GAP) / c, ((H - (r - 1) * GAP) / r - 2) * 16 / 9));
      if (w > best.w) best = { w, cols: [c], breaks: [] };
    }
    if (best.w >= MIN_TILE) return best;
    const c = Math.max(1, Math.min(fixed || n, Math.floor((W + GAP) / (MIN_TILE + GAP))));
    return { w: Math.max(60, Math.floor((W - (c - 1) * GAP) / c)), cols: [c], breaks: [] };
  }

  // Best arrangement for one tile width: consecutive groups share a row of panels; in a row that is
  // r tiles tall a group of n cameras takes ceil(n / r) columns. Picks the row split of least height.
  const pack = (counts: number[], w: number) => {
    const m = counts.length, th = tileHeight(w);
    const best = new Array<number>(m + 1).fill(Infinity);
    const cut = new Array<number>(m).fill(m), tall = new Array<number>(m).fill(1);
    best[m] = 0;
    for (let i = m - 1; i >= 0; i--) {
      let maxN = 0;
      for (let j = i; j < m; j++) {
        maxN = Math.max(maxN, counts[j]!);
        let r = 1, ok = false;
        for (; r <= maxN; r++) {
          let sum = (j - i) * GAP;
          for (let k = i; k <= j; k++) { const c = Math.ceil(counts[k]! / r); sum += c * w + (c - 1) * GAP + GROUP_W; }
          if (sum <= W) { ok = true; break; }
        }
        if (!ok) break;   // these groups do not fit one row even stacked single-file; neither will more
        const cost = r * th + (r - 1) * GAP + GROUP_H + (j + 1 < m ? GAP + best[j + 1]! : 0);
        if (cost <= best[i]!) { best[i] = cost; cut[i] = j + 1; tall[i] = r; }   // on a tie, fill the earlier row
      }
    }
    const cols: number[] = [], breaks: number[] = [];
    if (best[0]! < Infinity) {
      for (let i = 0; i < m; i = cut[i]!) {
        for (let k = i; k < cut[i]!; k++) cols.push(Math.ceil(counts[k]! / tall[i]!));
        if (cut[i]! < m) breaks.push(cut[i]!);
      }
    }
    return { height: best[0]!, cols, breaks };
  };
  // The groups in their own order, or largest first with each put in the first row that still has
  // room for it (so small groups fill the ends of the rows), whichever makes the shorter wall.
  const layout = (w: number) => {
    const same = counts.map((_, i) => i);
    const kept = { ...pack(counts, w), order: same };
    const rows: { used: number; items: number[] }[] = [];
    for (const i of [...same].sort((a, b) => counts[b]! - counts[a]! || a - b)) {
      const g = counts[i]! * w + (counts[i]! - 1) * GAP + GROUP_W;
      const row = rows.find((r) => r.used + GAP + g <= W);
      if (row) { row.used += GAP + g; row.items.push(i); } else rows.push({ used: g, items: [i] });
    }
    const order = rows.flatMap((r) => r.items);
    if (order.every((g, i) => g === i)) return kept;
    const moved = pack(order.map((i) => counts[i]!), w);
    return moved.height < kept.height ? { ...moved, order } : kept;
  };
  const at = (w: number): Fit => { const l = layout(w); return { w, cols: l.cols, breaks: l.breaks, order: l.order }; };

  if (!counts.length) return { w: MIN_TILE, cols: [], breaks: [] };
  const floor = Math.max(60, Math.min(MIN_TILE, W - GROUP_W));
  if (layout(floor).height <= H) {
    let lo = floor, hi = Math.max(floor + 1, W);
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (layout(mid).height <= H) lo = mid; else hi = mid; }
    return at(lo);
  }
  // Does not fit even at the smallest size (a phone, or a page of many cameras): scroll instead, with
  // as many columns of readable tiles as the width holds, widened so that they use all of it.
  const c = Math.max(1, Math.floor((W + GAP) / (MIN_TILE + GAP + GROUP_W)));
  return at(Math.max(floor, Math.floor((W - (c - 1) * GAP - c * GROUP_W) / c)));
}
/** A small still of the camera's tile as it looks right now (undefined when the tile shows no picture). */
function grabFrame(id: string): string | undefined {
  const video = document.querySelector<HTMLVideoElement>(`.tile[data-cam="${CSS.escape(id)}"] video`);
  if (!video || !video.videoWidth) return undefined;
  try {
    const canvas = document.createElement('canvas');
    canvas.width = Math.min(640, video.videoWidth);
    canvas.height = Math.round((canvas.width * video.videoHeight) / video.videoWidth);
    canvas.getContext('2d')!.drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', 0.6);
  } catch { return undefined; }   // the browser does not let a cross-origin stream be read
}
const PATROL_SECONDS = [10, 20, 30, 60];
const STATUSES = ['online', 'degraded', 'offline', 'unknown'];
type Filter = 'all' | 'online' | 'offline' | 'fav';

interface Props {
  cameras: Camera[]; status: FleetStatus | null; loading: boolean; error: string; admin: boolean;
  operator?: boolean;   // may move PTZ cameras
  groupId: string; onGroup: (id: string) => void;   // device group shown on the wall; '' = every camera
  focusId: string | null; onFocus: (id: string | null) => void; onAddDevice: () => void;
}

const count = (list: Camera[], health: (c: Camera) => string) => {
  const n: Record<string, number> = { online: 0, degraded: 0, offline: 0, unknown: 0 };
  for (const c of list) n[health(c)] = (n[health(c)] || 0) + 1;
  return n;
};

/** Live View: the camera wall, one panel per device group (or a single group) -> a single camera. */
export function Dashboard({ cameras: allCameras, status, loading, error, admin, operator = false, groupId, onGroup, focusId, onFocus, onAddDevice }: Props) {
  const cameras = useMemo(() => allCameras.filter((c) => c.enabled), [allCameras]);
  const [grid, setGrid] = useState(AUTO);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const fitRef = useRef<HTMLDivElement>(null);
  const [favorites, setFavorites] = useState<string[]>([]);
  const [page, setPage] = useState(0);
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [quality, setQuality] = useState<Record<string, string>>({});
  const [patrol, setPatrol] = useState(false);
  const [patrolSecs, setPatrolSecs] = useState(20);
  const [groups, setGroups] = useState<DeviceGroup[]>([]);
  const wallRef = useRef<HTMLDivElement>(null);

  // The wall is built from the saved groups and grid, so it waits for them: started without them, every tile began
  // its stream ungrouped and began it again once the groups arrived (or stayed ungrouped when the request failed).
  const [layoutReady, setLayoutReady] = useState(false);
  useEffect(() => {
    let current = true, timer = 0;
    const load = (attempt: number) => api<any>('GET', '/dashboards').then((d) => {
      if (!current) return;
      const saved = (d.grid_cols || 2) * (d.grid_rows || 2);
      if (d.layout?.auto === false && GRIDS.includes(saved)) setGrid(saved);
      if (Array.isArray(d.layout?.favorites)) setFavorites(d.layout.favorites);
      setGroups(groupsFromLayout(d.layout));
      setLayoutReady(true);
    }).catch(() => {
      if (!current) return;
      if (attempt < 3) timer = window.setTimeout(() => load(attempt + 1), 400 * 2 ** attempt);
      else setLayoutReady(true);   // still failing: show the cameras ungrouped instead of nothing
    });
    load(0);
    return () => { current = false; window.clearTimeout(timer); };
  }, []);

  useEffect(() => { setPage(0); setSearch(''); setFilter('all'); setPatrol(false); }, [groupId]);

  const health = (c: Camera) => { const s = status?.cameras[c.id] || c.status; return STATUSES.includes(s) ? s : 'unknown'; };

  function save(nextGrid: number, nextFavorites: string[]) {
    const side = Math.sqrt(nextGrid || 4);
    // Merged into the stored layout, so the device groups saved next to these settings are kept.
    saveLayout({ favorites: nextFavorites, auto: nextGrid === AUTO }, { cols: side, rows: side }).catch(() => { /* viewers cannot save layouts */ });
  }
  function changeGrid(n: number) { setGrid(n); setPage(0); save(n, favorites); }
  function toggleFavorite(id: string) {
    const next = favorites.includes(id) ? favorites.filter((f) => f !== id) : [...favorites, id];
    setFavorites(next);
    save(grid, next);
  }

  const group = groups.find((g) => g.id === groupId) || null;
  // A camera sits on the wall once: in the first group that lists it, or in "Ungrouped".
  const groupOf = useMemo(() => {
    const m: Record<string, string> = {};
    for (const g of groups) for (const id of g.camera_ids) if (!(id in m)) m[id] = g.id;
    return m;
  }, [groups]);
  const framed = !group && groups.length > 0;   // every group is drawn as its own panel
  const scoped = useMemo(() => {
    if (group) { const members = new Set(group.camera_ids); return cameras.filter((c) => members.has(c.id)); }
    if (!groups.length) return cameras;
    // Keep each group's cameras together so the wall can frame them.
    const order: Record<string, number> = Object.fromEntries(groups.map((g, i) => [g.id, i]));
    const rank = (c: Camera) => order[groupOf[c.id] ?? ''] ?? groups.length;
    return [...cameras].sort((a, b) => rank(a) - rank(b));
  }, [cameras, group, groups, groupOf]);
  const filtered = scoped.filter((c) => (!search || c.name.toLowerCase().includes(search.toLowerCase()))
    && (filter === 'all' || (filter === 'fav' ? favorites.includes(c.id) : filter === 'online' ? health(c) === 'online' : health(c) === 'offline')));
  const perPage = grid || AUTO_PAGE;
  const pages = Math.max(1, Math.ceil(filtered.length / perPage));
  const current = Math.min(page, pages - 1);
  // Only the tiles on the current page are mounted, so only they hold camera connections.
  const visible = filtered.slice(current * perPage, current * perPage + perPage);
  const full = focusId ? cameras.find((c) => c.id === focusId) || null : null;

  // The page's tiles, one panel per device group; a single group (or no groups at all) is one plain grid.
  const panels: { key: string; cams: Camera[] }[] = [];
  if (framed) {
    for (const c of visible) {
      const key = groupOf[c.id] ?? '';
      const last = panels[panels.length - 1];
      if (last && last.key === key) last.cams.push(c); else panels.push({ key, cams: [c] });
    }
  } else if (visible.length) panels.push({ key: group?.id || 'all', cams: visible });
  const shape = panels.map((p) => p.cams.length).join(',');
  const fit = useMemo(() => fitWall(shape ? shape.split(',').map(Number) : [], box.w, box.h, framed, framed ? 0 : Math.sqrt(grid)),
    [shape, box.w, box.h, framed, grid]);

  // Measure the free area below the toolbar after every render; the state only changes when the area does.
  useLayoutEffect(() => {
    const el = fitRef.current, wall = wallRef.current;
    if (!el || !wall) return;
    const fs = document.fullscreenElement === wall;
    const host = fs ? wall : wall.closest('main') || wall;
    const top = el.getBoundingClientRect().top + (fs ? wall.scrollTop : window.scrollY);
    const w = Math.floor(el.clientWidth);
    const pad = parseFloat(getComputedStyle(host).paddingBottom) || 0;
    const free = window.innerHeight - top - pad;
    // On a short screen (a phone held sideways) the bars leave only a strip: size the wall to a whole
    // screen instead, so it shows full size once the bars are scrolled away.
    const h = Math.max(160, Math.floor(free < window.innerHeight / 2 ? window.innerHeight - 2 * pad : free));
    if (w !== box.w || h !== box.h) setBox({ w, h });
  });

  // Opening a camera from the wall keeps the last picture of its tile: the opened camera shows it
  // (blurred) until its own stream starts, instead of a black screen.
  const poster = useRef<{ id: string; url?: string }>({ id: '' });
  function openCamera(id: string) { poster.current = { id, url: grabFrame(id) }; onFocus(id); }

  // Patrol: cycle through the pages automatically, like a guard walking the rounds.
  useEffect(() => {
    if (!patrol || pages < 2 || full) return;
    const timer = window.setInterval(() => setPage((p) => (p + 1) % pages), patrolSecs * 1000);
    return () => window.clearInterval(timer);
  }, [patrol, patrolSecs, pages, full]);

  // With a single page there is no next page: patrol opens each camera full screen in turn instead.
  const patrolCams = patrol && pages < 2 && filtered.length > 1;
  const nextCamRef = useRef(() => {});
  nextCamRef.current = () => {
    const i = full ? filtered.findIndex((c) => c.id === full.id) : -1;
    openCamera(filtered[(i + 1) % filtered.length]!.id);
  };
  // Timed per camera, so stepping by hand gives the camera stepped to its full time too.
  const fullId = full?.id;
  useEffect(() => {
    if (!patrolCams) return;
    if (!fullId) { nextCamRef.current(); return; }
    const timer = window.setTimeout(() => nextCamRef.current(), patrolSecs * 1000);
    return () => window.clearTimeout(timer);
  }, [patrolCams, patrolSecs, fullId]);
  // Closing the camera ends a camera patrol (it would only reopen the next one).
  function closeFocus() { if (patrolCams) setPatrol(false); onFocus(null); }

  function step(delta: number) {
    if (full) {
      const list = filtered.some((c) => c.id === full.id) ? filtered : scoped.some((c) => c.id === full.id) ? scoped : cameras;
      const i = list.findIndex((c) => c.id === full.id);
      openCamera(list[(i + delta + list.length) % list.length]!.id);
    } else setPage(Math.max(0, Math.min(pages - 1, current + delta)));
  }
  const stepRef = useRef(step);
  stepRef.current = step;
  // Esc closes the open camera first, then steps back from one group to every group.
  const escRef = useRef(() => {});
  escRef.current = () => { if (full) closeFocus(); else if (group) onGroup(''); };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest('input, select, textarea, .palette')) return;
      if (e.key === 'Escape') escRef.current();
      else if (e.key === 'ArrowRight') stepRef.current(1);
      else if (e.key === 'ArrowLeft') stepRef.current(-1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onFocus]);

  // Rendered at the top of the document so it covers the sidebar and top bar; when the wall itself is
  // in browser full-screen mode it has to live inside the wall, the only element then displayed.
  const [, rerender] = useState(0);
  useEffect(() => {
    const onChange = () => rerender((n) => n + 1);
    document.addEventListener('fullscreenchange', onChange);
    window.addEventListener('resize', onChange);   // the wall re-fits its tiles to the new window size
    return () => { document.removeEventListener('fullscreenchange', onChange); window.removeEventListener('resize', onChange); };
  }, []);
  const wallIsFullscreen = !!wallRef.current && document.fullscreenElement === wallRef.current;
  const focusView = full && createPortal(
    <Focus camera={full} groupName={groups.find((g) => g.id === groupOf[full.id])?.name || ''} health={health(full)} favorite={favorites.includes(full.id)}
      onFavorite={() => toggleFavorite(full.id)} onStep={step} onClose={closeFocus} patrolSecs={patrolCams ? patrolSecs : 0}
      poster={poster.current.id === full.id ? poster.current.url : undefined} operator={operator} />,
    wallIsFullscreen ? wallRef.current! : document.body,
  );

  if (error) return <div className="error">{error}</div>;
  if (loading || !layoutReady) return <div className="dash-grid">{[0, 1, 2].map((i) => <div className="card" key={i}><Skeleton rows={4} /></div>)}</div>;

  // ---------- camera wall (every camera, or one device group) ----------
  const n = count(scoped, health);
  return (
    <div className="page wall" ref={wallRef}>
      <div className="crumbs">
        <h1>Live View</h1>
        {group && <button className="link" onClick={() => onGroup('')} title="Show every group (Esc)"><Icon name="left" size={14} /> All groups</button>}
        {group && <b className="crumb-name">{group.name}</b>}
        <span className="pill pill-online"><span className="dot dot-online" />{n.online}</span>
        {n.degraded! > 0 && <span className="pill pill-degraded"><span className="dot dot-degraded" />{n.degraded}</span>}
        <span className="pill pill-offline"><span className="dot dot-offline" />{n.offline}</span>
      </div>

      {/* Left: what to show (search, device group, status). Right: how to show it (grid size, page, patrol, full screen). */}
      <div className="toolbar wall-bar">
        <div className="bar-group">
          <div className="input-icon"><Icon name="search" size={16} /><input placeholder="Search camera" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} /></div>
          {groups.length > 0 && (
            <select value={group ? group.id : ''} onChange={(e) => onGroup(e.target.value)} title="Show one device group" aria-label="Device group">
              <option value="">All devices</option>
              {groups.map((g) => <option key={g.id} value={g.id}>{g.name} ({g.camera_ids.length})</option>)}
            </select>
          )}
          <div className="seg-group" title="Show cameras by status">
            {(['all', 'online', 'offline', 'fav'] as Filter[]).map((f) => (
              <button key={f} className={f === filter ? 'active' : ''} onClick={() => { setFilter(f); setPage(0); }}>
                {f === 'fav' ? <><Icon name="star" size={13} fill /> Favourites</> : f[0]!.toUpperCase() + f.slice(1)}
              </button>
            ))}
          </div>
        </div>
        <span className="spacer" />
        <div className="bar-group">
          <span className="bar-label"><Icon name="grid" size={14} /> Grid</span>
          <div className="seg-group" title="Tiles per page">
            <button className={grid === AUTO ? 'active' : ''} onClick={() => changeGrid(AUTO)} title="Fit the cameras to the screen">Auto</button>
            {GRIDS.map((g) => <button key={g} className={g === grid ? 'active' : ''} onClick={() => changeGrid(g)}>{g}</button>)}
          </div>
          <div className="pager">
            <button className="icon-btn" disabled={current === 0} onClick={() => setPage(current - 1)} title="Previous page (left arrow key)"><Icon name="left" /></button>
            <span className="muted">{current + 1} / {pages}</span>
            <button className="icon-btn" disabled={current >= pages - 1} onClick={() => setPage(current + 1)} title="Next page (right arrow key)"><Icon name="right" /></button>
          </div>
          <button className={patrol ? 'active' : ''} disabled={pages < 2 && filtered.length < 2} onClick={() => setPatrol(!patrol)}
            title={pages < 2 ? 'Patrol: show each camera full screen in turn' : 'Patrol: switch to the next page automatically'}><Icon name={patrol ? 'pause' : 'play'} size={14} /> Patrol</button>
          {patrol && <select value={patrolSecs} onChange={(e) => setPatrolSecs(Number(e.target.value))} title="Seconds per page">
            {PATROL_SECONDS.map((s) => <option key={s} value={s}>{s}s</option>)}
          </select>}
          <button className="icon-btn" title="Full-screen video wall" onClick={() => {
            if (document.fullscreenElement) void document.exitFullscreen(); else void wallRef.current?.requestFullscreen?.();
          }}><Icon name="expand" /></button>
        </div>
      </div>
      {patrol && pages > 1 && !full && <div className="patrol-bar"><span key={`${current}-${patrolSecs}`} style={{ animationDuration: `${patrolSecs}s` }} /></div>}

      {filtered.length === 0 && (
        <div className="card empty"><Icon name="camera" size={34} /><h3>No cameras to show</h3>
          <p className="muted">{scoped.length ? 'Nothing matches the current search or filter.' : group ? 'This device group has no enabled cameras.' : 'No cameras have been added yet.'}</p>
          {admin && !scoped.length && <button className="primary" onClick={onAddDevice}><Icon name="plus" size={16} /> Add device</button>}
        </div>
      )}

      {/* One panel per device group. Clicking a panel zooms the wall into that group (its tiles stay
          mounted, so their streams keep playing); clicking a camera opens it full screen. */}
      <div className="wall-fit" ref={fitRef}>
        {panels.flatMap((g, gi) => {
          const meta = groups.find((x) => x.id === g.key);
          const name = framed ? (meta?.name || 'Ungrouped') : '';
          const all = framed ? count(cameras.filter((c) => (groupOf[c.id] ?? '') === g.key), health) : null;
          const at = fit.order ? fit.order.indexOf(gi) : gi;
          const pos = at < 0 ? gi : at;   // where this panel sits on the wall
          const c = fit.cols[pos] || 1;
          // The panel is exactly as wide as its tiles, so a long group name is cut short instead of stretching it.
          const width = c * fit.w + (c - 1) * GAP + (framed ? GROUP_W : 0);
          const openable = framed && !!meta;
          return [
            // Placed with CSS `order`, not by moving the element, so a re-fit never restarts a playing stream.
            fit.breaks.includes(pos) && <i key={`row-${gi}`} className="wall-break" style={{ order: pos * 2 }} />,
            <section key={g.key} className={framed ? (openable ? 'group openable' : 'group') : 'group solo'} style={{ width, order: pos * 2 + 1 } as CSSProperties}
              {...(openable ? { role: 'button', tabIndex: 0, title: `Open ${name}`, onClick: () => onGroup(g.key),
                onKeyDown: (e: React.KeyboardEvent) => { if (e.key === 'Enter' && e.target === e.currentTarget) onGroup(g.key); } } : {})}>
              {all && (
                <header className="group-head">
                  <span className="group-icon"><Icon name="folder" size={13} /></span>
                  <b title={name}>{name}</b>
                  <span className="spacer" />
                  <small className={all.offline ? 'bad' : 'ok'}>{all.online}/{all.online! + all.degraded! + all.offline! + all.unknown!}</small>
                  {openable && <Icon name="expand" size={14} />}
                </header>
              )}
              <div className={`grid cols-${c}`} style={{ gridTemplateColumns: `repeat(${c}, ${fit.w}px)` }}>
                {g.cams.map((cam, i) => {
                  // A big tile gets the sharp main stream. A camera with a single stream plays the same picture either way,
                  // so its choice stays put: changing it would only restart the stream when the wall is re-fitted (a group opened).
                  const q = quality[cam.id] || (fit.w >= HIGH_TILE && cam.streams.length > 1 ? 'high' : 'auto');
                  const state = health(cam);
                  const fav = favorites.includes(cam.id);
                  return (
                    <div className={`tile tile-${state}`} key={cam.id} data-cam={cam.id} style={{ animationDelay: `${Math.min(i, 16) * 25}ms` }}>
                      {/* While a camera is full screen its tile is unmounted, so a recorder serves one stream, not two. */}
                      <div className="tile-video" title="Click to open this camera full screen" onClick={(e) => { e.stopPropagation(); openCamera(cam.id); }}>
                        {full?.id === cam.id ? <div className="player" /> : <Player cameraId={cam.id} quality={q} />}
                      </div>
                      <div className="tile-bar">
                        <span className={`dot dot-${state}`} title={`Device ${state}`} />
                        <span className="tile-name" title={cam.name}>{cam.name}</span>
                        <span className="tile-tools" onClick={(e) => e.stopPropagation()}>
                          <select value={q} onChange={(e) => setQuality({ ...quality, [cam.id]: e.target.value })} title="Quality">
                            <option value="auto">Auto</option><option value="high">High</option><option value="low">Low</option>
                          </select>
                          <button className={fav ? 'icon-btn fav on' : 'icon-btn fav'} onClick={() => toggleFavorite(cam.id)} title={fav ? 'Remove from favourites' : 'Add to favourites'}><Icon name="star" size={15} fill={fav} /></button>
                          <button className="icon-btn" onClick={(e) => snapshot(e.currentTarget.closest('.tile'), cam.name)} title="Save snapshot"><Icon name="snap" size={15} /></button>
                          <button className="icon-btn" onClick={() => openCamera(cam.id)} title="Open camera"><Icon name="expand" size={15} /></button>
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>,
          ];
        })}
      </div>
      {focusView}
    </div>
  );
}

const JUMPS: [string, number][] = [['-10 min', -600], ['-1 min', -60], ['+1 min', 60], ['+10 min', 600]];
const pad = (n: number) => String(n).padStart(2, '0');
/** Local wall-clock time as YYYY-MM-DDTHH:MM:SS (the format of a datetime-local field). */
const localStamp = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
/** The same with the browser's UTC offset, so the server knows both the wall-clock digits and the instant. */
function withOffset(d: Date) {
  const o = -d.getTimezoneOffset();
  return `${localStamp(d)}${o < 0 ? '-' : '+'}${pad(Math.floor(Math.abs(o) / 60))}:${pad(Math.abs(o) % 60)}`;
}

const PTZ_SPEED = 0.5;        // of the camera's full speed
const PTZ_REPEAT_MS = 3000;   // a held button repeats its command before the camera's own 5 s limit ends the move
type PtzSpeed = { pan?: number; tilt?: number; zoom?: number };
const PTZ_BUTTONS: [string, string, string, PtzSpeed][] = [   // grid cell, icon, title, speeds
  ['zoom-out', 'minus', 'Zoom out', { zoom: -PTZ_SPEED }], ['up', 'up', 'Move up', { tilt: PTZ_SPEED }],
  ['zoom-in', 'plus', 'Zoom in', { zoom: PTZ_SPEED }], ['left', 'left', 'Move left', { pan: -PTZ_SPEED }],
  ['right', 'right', 'Move right', { pan: PTZ_SPEED }], ['down', 'down', 'Move down', { tilt: -PTZ_SPEED }],
];

/** Single camera: main stream or recorded playback, sound, PTZ, digital zoom (mouse wheel), snapshot, previous / next. */
function Focus({ camera, groupName, health, favorite, onFavorite, onStep, onClose, patrolSecs = 0, poster, operator = false }: {
  camera: Camera; groupName: string; health: string; favorite: boolean; onFavorite: () => void; onStep: (d: number) => void; onClose: () => void;
  poster?: string;       // the camera's last picture on the wall, shown until the main stream starts
  patrolSecs?: number;   // seconds until a camera patrol moves on; 0 when no patrol is running
  operator?: boolean;    // may move the camera
}) {
  const [zoom, setZoom] = useState({ scale: 1, x: 50, y: 50 });
  const stageRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setZoom({ scale: 1, x: 50, y: 50 }); }, [camera.id]);

  // Sound stays off until asked for: a browser only starts a video by itself while it is silent.
  const [muted, setMuted] = useState(true);
  const hasAudio = camera.streams.some((s) => s.audio_codec);

  // PTZ: the arrows appear when the server says this camera can be moved. A button moves the camera while
  // it is held; the stop is sent after the move it ends, so the two cannot overtake each other.
  const [ptz, setPtz] = useState(false);
  const held = useRef<{ id: string; timer: number; sent: Promise<unknown> } | null>(null);
  function stopMove() {
    const h = held.current;
    if (!h) return;
    held.current = null;
    window.clearInterval(h.timer);
    void h.sent.then(() => api('POST', `/cameras/${h.id}/ptz`, {})).catch(() => {});
  }
  function startMove(speed: PtzSpeed) {
    if (held.current) window.clearInterval(held.current.timer);
    const id = camera.id;
    const send = () => api('POST', `/cameras/${id}/ptz`, speed).catch((e) => {
      if (held.current?.id !== id) return;
      window.clearInterval(held.current.timer);
      held.current = null;
      toast('bad', (e as Error).message || 'The camera did not move');
    });
    const timer = window.setInterval(() => { if (held.current) held.current.sent = send(); }, PTZ_REPEAT_MS);
    held.current = { id, timer, sent: send() };
  }
  useEffect(() => {
    setMuted(true);
    setPtz(false);
    if (!operator) return;
    let current = true;
    api<{ supported: boolean }>('GET', `/cameras/${camera.id}/ptz`).then((r) => { if (current) setPtz(r.supported); }).catch(() => {});
    return () => { current = false; stopMove(); };
  }, [camera.id, operator]);

  // Recorded playback from the recorder's own storage. Times are the recorder's wall clock.
  const [mode, setMode] = useState<'live' | 'playback'>('live');
  const [pick, setPick] = useState('');                     // value of the date/time field
  const [playing, setPlaying] = useState<Date | null>(null); // start of the part being played
  const [elapsed, setElapsed] = useState(0);
  const [run, setRun] = useState(0);                          // pressing Play again restarts the same time
  useEffect(() => { setMode('live'); setPlaying(null); }, [camera.id]);
  // Leaving playback releases the recorder connection held for it.
  useEffect(() => {
    if (mode !== 'playback') return;
    return () => { api('DELETE', `/media/playback/${camera.id}`).catch(() => {}); };
  }, [mode, camera.id]);
  useEffect(() => {
    setElapsed(0);
    if (!playing) return;
    const timer = window.setInterval(() => setElapsed(stageRef.current?.querySelector('video')?.currentTime || 0), 1000);
    return () => window.clearInterval(timer);
  }, [playing, run]);

  function play(at: Date) {
    const t = new Date(Math.min(at.getTime(), Date.now() - 15_000));   // nothing is recorded in the future
    setPick(localStamp(t));
    setPlaying(t);
    setRun((n) => n + 1);
  }
  function openPlayback() { setMode('playback'); play(new Date(Date.now() - 10 * 60_000)); }
  const position = playing ? new Date(playing.getTime() + elapsed * 1000) : null;
  const picked = pick ? new Date(pick) : null;
  const pickedOk = !!picked && !Number.isNaN(picked.getTime());

  function onWheel(e: React.WheelEvent) {
    const box = e.currentTarget.getBoundingClientRect();
    const scale = Math.max(1, Math.min(6, zoom.scale * (e.deltaY < 0 ? 1.2 : 1 / 1.2)));
    setZoom({ scale, x: ((e.clientX - box.left) / box.width) * 100, y: ((e.clientY - box.top) / box.height) * 100 });
  }

  return (
    <div className="fullscreen">
      <div className="focus-bar">
        <button className="icon-btn" onClick={onClose} title="Back (Esc)"><Icon name="left" /></button>
        <div className="focus-title"><b>{camera.name}</b><small className="muted">{groupName || 'Ungrouped'}</small></div>
        <StatusPill status={health} />
        <div className="seg-group">
          <button className={mode === 'live' ? 'active' : ''} onClick={() => { setMode('live'); setPlaying(null); }}>Live</button>
          <button className={mode === 'playback' ? 'active' : ''} disabled={!camera.playback} onClick={() => { if (mode !== 'playback') openPlayback(); }}
            title={camera.playback ? 'Recorded video from the recorder\'s own storage' : 'No playback method is known for this device'}>Playback</button>
        </div>
        <span className="spacer" />
        {zoom.scale > 1 &&<button onClick={() => setZoom({ scale: 1, x: 50, y: 50 })}>{zoom.scale.toFixed(1)}x zoom, reset</button>}
        <button className="icon-btn" onClick={() => onStep(-1)} title="Previous camera (left arrow key)"><Icon name="left" /></button>
        <button className="icon-btn" onClick={() => onStep(1)} title={patrolSecs ? `Next camera (right arrow key). Patrol switches every ${patrolSecs}s` : 'Next camera (right arrow key)'}><Icon name="right" />
          {/* Patrol countdown: the ring closes as the time on this camera runs out. */}
          {patrolSecs > 0 && <svg key={camera.id} className="patrol-ring" viewBox="0 0 32 32" aria-hidden="true">
            <circle cx="16" cy="16" r="14.5" /><circle cx="16" cy="16" r="14.5" pathLength={100} style={{ animationDuration: `${patrolSecs}s` }} />
          </svg>}</button>
        <button className={favorite ? 'icon-btn fav on' : 'icon-btn fav'} onClick={onFavorite} title="Favourite"><Icon name="star" fill={favorite} /></button>
        {hasAudio && <button className="icon-btn" onClick={() => setMuted(!muted)} title={muted ? 'Turn sound on' : 'Turn sound off'}><Icon name={muted ? 'mute' : 'volume'} /></button>}
        <button className="icon-btn" onClick={() => snapshot(stageRef.current, camera.name)} title="Save snapshot"><Icon name="snap" /></button>
        <button className="icon-btn" onClick={() => {
          if (document.fullscreenElement) void document.exitFullscreen(); else void stageRef.current?.requestFullscreen?.();
        }} title="Full screen"><Icon name="expand" /></button>
        <button className="icon-btn" onClick={onClose} title="Close (Esc)"><Icon name="x" /></button>
      </div>
      {mode === 'playback' && (
        <div className="playback-bar">
          <input type="datetime-local" step={1} value={pick} max={localStamp(new Date())} onChange={(e) => setPick(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && pickedOk) play(picked!); }} title="Recorder date and time" />
          <button className="primary" disabled={!pickedOk} onClick={() => play(picked!)}><Icon name="play" size={14} /> Play</button>
          <div className="seg-group" title="Jump from the current position">
            {JUMPS.map(([label, secs]) => (
              <button key={label} disabled={!position} onClick={() => play(new Date(position!.getTime() + secs * 1000))}>{label}</button>
            ))}
          </div>
          {/* The whole day of the chosen date: drag, then release to play from there. */}
          <input className="day-slider" type="range" min={0} max={86399} step={60} disabled={!pickedOk} title="Time of day"
            value={pickedOk ? picked!.getHours() * 3600 + picked!.getMinutes() * 60 : 0}
            onChange={(e) => { const d = new Date(picked!); d.setHours(0, 0, Number(e.target.value), 0); setPick(localStamp(d)); }}
            onPointerUp={() => { if (pickedOk) play(picked!); }} onKeyUp={() => { if (pickedOk) play(picked!); }} />
          <span className="playback-clock mono">{position ? position.toLocaleString() : '—'}</span>
        </div>
      )}
      <div className="focus-body">
        <div className="focus-stage" ref={stageRef} onWheel={onWheel} onDoubleClick={() => setZoom({ scale: 1, x: 50, y: 50 })}>
          <div className="zoomer" style={{ transform: `scale(${zoom.scale})`, transformOrigin: `${zoom.x}% ${zoom.y}%` }}>
            {mode === 'live' ? <Player cameraId={camera.id} quality="high" poster={poster} muted={muted} urgent />
              : playing ? <Player cameraId={camera.id} quality="high" playbackStart={withOffset(playing)} key={run} muted={muted} urgent /> : <div className="player" />}
          </div>
          {ptz && mode === 'live' && (
            <div className="ptz-pad" onDoubleClick={(e) => e.stopPropagation()} onContextMenu={(e) => e.preventDefault()}>
              {PTZ_BUTTONS.map(([cell, icon, title, speed]) => (
                <button key={cell} className={`ptz-${cell}`} title={`${title} (hold)`} onPointerDown={() => startMove(speed)}
                  onPointerUp={stopMove} onPointerLeave={stopMove} onPointerCancel={stopMove}><Icon name={icon} /></button>
              ))}
            </div>
          )}
          <span className="zoom-hint">Scroll to zoom, double-click to reset, arrow keys to switch camera</span>
        </div>
        <aside className="focus-info">
          <h3>Camera</h3>
          <dl>
            <dt>Group</dt><dd>{groupName || 'Ungrouped'}</dd>
            <dt>Status</dt><dd><StatusPill status={health} /></dd>
            <dt>Source</dt><dd>{camera.recorder_id ? `Recorder channel ${camera.channel_no}` : 'Direct camera'}</dd>
            <dt>Address</dt><dd className="mono">{camera.host}</dd>
            <dt>Connection</dt><dd><AdapterTag adapter={camera.adapter} /></dd>
            <dt>Last seen</dt><dd>{camera.last_seen_at ? new Date(/[zZ]|[+-]\d\d:\d\d$/.test(camera.last_seen_at) ? camera.last_seen_at : `${camera.last_seen_at}Z`).toLocaleString() : '—'}</dd>
            <dt>Playback</dt><dd>{camera.playback ? 'From the recorder\'s storage' : 'Not available for this device'}</dd>
          </dl>
          <h3>Streams</h3>
          {camera.streams.map((s) => (
            <div className="stream-row" key={s.label}>
              <b>{s.label}</b>
              <span>{(s.codec || 'unknown').toUpperCase()}{s.width ? `, ${s.width}x${s.height}` : ''}{s.fps ? `, ${s.fps} fps` : ''}</span>
              {s.needs_transcode && <span className="tag warn">transcoded</span>}
            </div>
          ))}
          {!camera.verified && <div className="warning">Saved without a successful connection test.</div>}
        </aside>
      </div>
    </div>
  );
}
