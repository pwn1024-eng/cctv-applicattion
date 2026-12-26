// Small shared UI primitives: icons, loaders, status colour codes, toasts.
import { ReactNode, useEffect, useId, useRef, useState } from 'react';

const PATHS: Record<string, string> = {
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  building: 'M4 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16M16 9h2a2 2 0 0 1 2 2v10M2 21h20M8 7h4M8 11h4M8 15h4',
  camera: 'M15 10l5-3v10l-5-3zM3 7a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  server: 'M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01',
  plus: 'M12 5v14M5 12h14',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-4.3-4.3',
  logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',
  expand: 'M8 3H3v5M16 3h5v5M8 21H3v-5M16 21h5v-5',
  star: 'M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z',
  snap: 'M4 8h3l2-3h6l2 3h3v11H4zM12 17a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z',
  play: 'M6 4l14 8-14 8z',
  pause: 'M7 4v16M17 4v16',
  left: 'M15 6l-6 6 6 6',
  right: 'M9 6l6 6-6 6',
  up: 'M6 15l6-6 6 6',
  down: 'M6 9l6 6 6-6',
  minus: 'M5 12h14',
  volume: 'M4 9v6h4l5 4V5L8 9zM16.5 9a4 4 0 0 1 0 6M19 6.500a8 8 0 0 1 0 11',
  mute: 'M4 9v6h4l5 4V5L8 9zM17 9.500l5 5M22 9.500l-5 5',
  x: 'M6 6l12 12M18 6L6 18',
  bell: 'M6 9a6 6 0 1 1 12 0c0 6 2 7 2 7H4s2-1 2-7zM10 20a2 2 0 0 0 4 0',
  menu: 'M4 6h16M4 12h16M4 18h16',
  check: 'M5 12l5 5 9-10',
  alert: 'M12 3l10 18H2zM12 10v5M12 18h.01',
  trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13',
  edit: 'M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4',
  refresh: 'M20 11a8 8 0 0 0-14.9-3M4 4v4h4M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4',
  lock: 'M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  sun: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  moon: 'M20 14.500A8 8 0 0 1 9.500 4a8 8 0 1 0 10.500 10.500z',
  settings: 'M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M14 4v4M8 10v4M16 16v4',
  folder: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  pin:'M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.800 7 11 7 11zM12 12.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z',
};

export function Icon({ name, size = 18, fill = false }: { name: string; size?: number; fill?: boolean }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill={fill ? 'currentColor' : 'none'}
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name] || ''} />
    </svg>
  );
}

/** A form section's label column: icon, title and one line of help. */
export function SectionHead({ icon, title, desc }: { icon: string; title: string; desc: string }) {
  return (
    <header className="section-head">
      <span className="section-icon"><Icon name={icon} size={15} /></span>
      <div><h4 className="section-title">{title}</h4><p className="section-desc">{desc}</p></div>
    </header>
  );
}

/** Brand mark: a wall-mounted CCTV camera with a recording light and a pulsing signal. */
export function Logo({ size = 20 }: { size?: number }) {
  return (
    <svg className="icon logo" width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3 14.500v6.500M3 17.500h3.200L8.300 11" />
      <g transform="rotate(18 11 8)">
        <rect x="4" y="4.500" width="14" height="7" rx="2" />
        <circle className="logo-rec" cx="14.500" cy="8" r="1.400" />
        <path className="logo-wave" d="M20 6a3.200 3.200 0 0 1 0 4" />
        <path className="logo-wave" d="M22 4.500a5.500 5.500 0 0 1 0 7" />
      </g>
    </svg>
  );
}

/** Page title row shared by every page: title and one-line description on the left, actions on the right. */
export function PageHead({ title, sub, children }: { title: string; sub?: string; children?: ReactNode }) {
  return (
    <div className="page-head">
      <div className="page-title"><h1>{title}</h1>{sub && <p className="muted">{sub}</p>}</div>
      {children && <div className="page-actions">{children}</div>}
    </div>
  );
}

/** Underlined tab strip used for the sections inside a page. */
export function Tabs<T extends string>({ items, value, onChange }: { items: { id: T; label: string; icon?: string; count?: number }[]; value: T; onChange: (id: T) => void }) {
  return (
    <div className="tabs" role="tablist">
      {items.map((t) => (
        <button key={t.id} role="tab" aria-selected={t.id === value} className={t.id === value ? 'tab-item active' : 'tab-item'} onClick={() => onChange(t.id)}>
          {t.icon && <Icon name={t.icon} size={16} />}{t.label}{t.count !== undefined && <span className="count-chip">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export const Spinner =({ size = 18 }: { size?: number }) => (
  <span className="spinner" style={{ width: size, height: size }} role="status" aria-label="Loading" />
);

/** Shimmering placeholder rows shown while a list loads. */
export function Skeleton({ rows = 3, height = 18 }: { rows?: number; height?: number }) {
  return (
    <div className="skeleton-stack" aria-busy="true">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" style={{ height, width: `${92 - (i % 3) * 14}%` }} />)}
    </div>
  );
}

export interface ComboOption { value: string; label: string; hint?: string; disabled?: boolean }

/** Searchable dropdown with suggestions: type to narrow the list, arrow keys + Enter or a click to pick.
 *  `text` is what the box shows. With `onText` the box also accepts text that is not in the list (a new value). */
export function Combo({ text, selected, options, onPick, onText, placeholder, required, ariaLabel }: {
  text: string; selected: string; options: ComboOption[]; onPick: (value: string) => void; onText?: (text: string) => void;
  placeholder?: string; required?: boolean; ariaLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState<string | null>(null);   // text typed since the box was focused; null = show the whole list
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const needle = (query ?? '').trim().toLowerCase();
  const shown = needle ? options.filter((o) => o.label.toLowerCase().includes(needle) || (o.hint || '').toLowerCase().includes(needle)) : options;

  const close = () => { setOpen(false); setQuery(null); };
  function pick(o: ComboOption) { if (o.disabled) return; onPick(o.value); close(); }
  function onKey(e: React.KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!open) { setOpen(true); return; }
      let i = active;
      for (let n = 0; n < shown.length; n++) { i = (i + (e.key === 'ArrowDown' ? 1 : -1) + shown.length) % shown.length; if (!shown[i]!.disabled) break; }
      setActive(i);
    } else if (e.key === 'Enter' && open && shown[active] && !shown[active]!.disabled) { e.preventDefault(); pick(shown[active]!); }
    else if (e.key === 'Escape' && open) { e.preventDefault(); e.stopPropagation(); close(); }
  }

  return (
    <div className="combo" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) close(); }}>
      <input ref={input} role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" aria-label={ariaLabel}
        autoComplete="off" placeholder={placeholder} required={required} value={query ?? text}
        onFocus={() => setOpen(true)} onClick={() => setOpen(true)} onKeyDown={onKey}
        onChange={(e) => { setQuery(e.target.value); setOpen(true); setActive(0); onText?.(e.target.value); }} />
      <button type="button" className="combo-toggle" tabIndex={-1} aria-label="Show suggestions"
        onMouseDown={(e) => e.preventDefault()} onClick={() => { if (open) close(); else { setOpen(true); input.current?.focus(); } }}><Icon name="down" size={14} /></button>
      {open && (
        <div className="combo-list palette-list" id={listId} role="listbox" onMouseDown={(e) => e.preventDefault()}>
          {shown.length === 0 && <p className="muted small">{onText ? 'No match. The text you typed will be used as a new value.' : 'No match'}</p>}
          {shown.map((o, i) => (
            <button type="button" key={o.value} role="option" aria-selected={o.value === selected} disabled={o.disabled} title={o.hint}
              className={i === active ? 'palette-row active' : 'palette-row'} onMouseEnter={() => setActive(i)} onClick={() => pick(o)}>
              <span>{o.label}</span>
              {o.hint && <small>{o.hint}</small>}
              {o.value === selected && <Icon name="check" size={14} />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// Colour code used everywhere: online = green, degraded = amber, offline = red, unknown = grey.
export function StatusPill({ status }: { status: string }) {
  return <span className={`pill pill-${status}`}><span className={`dot dot-${status}`} />{status}</span>;
}

const ADAPTER_LABEL: Record<string, string> = { onvif: 'ONVIF', rtsp_generic: 'RTSP', vendor_http_profiles: 'RTSP pattern', hik_partner: 'Hik-Partner cloud' };
const PLUGIN_LABEL: Record<string, string> = { vendor_api: 'Vendor API', stream_url: 'Stream URL', push: 'Push', accuvision: 'Accuvision' };
export function AdapterTag({ adapter }: { adapter: string | null }) {
  if (!adapter) return <span className="muted">None</span>;
  return <span className={`tag tag-${adapter in ADAPTER_LABEL ? adapter : 'plugin'}`}>{ADAPTER_LABEL[adapter] || PLUGIN_LABEL[adapter] || adapter}</span>;
}

// ---- toasts ----
export type ToastKind = 'ok' | 'bad' | 'warn' | 'info';
interface ToastItem { id: number; kind: ToastKind; text: string }
let pushToast: (t: ToastItem) => void = () => {};
let nextToastId = 1;

export function toast(kind: ToastKind, text: string) { pushToast({ id: nextToastId++, kind, text }); }

export function Toaster() {
  const [items, setItems] = useState<ToastItem[]>([]);
  useEffect(() => {
    pushToast = (t) => {
      setItems((list) => [...list.slice(-3), t]);
      window.setTimeout(() => setItems((list) => list.filter((x) => x.id !== t.id)), 5000);
    };
    return () => { pushToast = () => {}; };
  }, []);
  return (
    <div className="toaster" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast toast-${t.kind}`}>
          <Icon name={t.kind === 'ok' ? 'check' : t.kind === 'info' ? 'bell' : 'alert'} size={16} />
          <span>{t.text}</span>
        </div>
      ))}
    </div>
  );
}

/** Saves the current video frame as a PNG with the camera name and time stamped on it. */
export function snapshot(root: Element | null, name: string) {
  const video = root?.querySelector('video');
  if (!video || !video.videoWidth) { toast('warn', 'No live picture to capture yet'); return; }
  try {
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d')!;
    ctx.drawImage(video, 0, 0);
    const size = Math.max(14, Math.round(canvas.height / 36));
    const label = `${name}  ·  ${new Date().toLocaleString()}`;
    ctx.font = `600 ${size}px system-ui, sans-serif`;
    ctx.fillStyle = 'rgba(0,0,0,.55)';
    ctx.fillRect(0, canvas.height - size * 2, ctx.measureText(label).width + size * 1.6, size * 2);
    ctx.fillStyle = '#fff';
    ctx.fillText(label, size * 0.8, canvas.height - size * 0.7);
    canvas.toBlob((blob) => {
      if (!blob) return;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `${name.replace(/[^\w.-]+/g, '_')}_${new Date().toISOString().replace(/[:.]/g, '-')}.png`;
      a.click();
      window.setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      toast('ok', `Snapshot saved: ${name}`);
    }, 'image/png');
  } catch {
    toast('bad', 'The browser blocked the snapshot for this stream');
  }
}
