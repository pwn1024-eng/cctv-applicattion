import { FormEvent, useEffect, useState } from 'react';
import { api, ApiError, ConnectionReport, Site } from '../../api/client';
import { AdapterTag, Combo, ComboOption, Icon, PageHead, SectionHead, Spinner } from '../../ui';

type Kind = 'camera' | 'recorder';

// Connection methods and brands come from the server (GET /connection-methods): the methods from the
// adapter registry, the brands from the URL-pattern profiles. Each method lists its own inputs in `fields`.
type FieldKey = 'host' | 'port' | 'rtsp_port' | 'username' | 'password' | 'vendor_hint' | 'rtsp_path' | 'url';
interface Field { key: FieldKey; label: string; type: 'text' | 'number' | 'password' | 'brand' | 'select'; placeholder: string;
  required: boolean; options: { value: string; label: string }[]; camera_only: boolean }
const f = (key: FieldKey, label: string, type: Field['type'] = 'text', placeholder = '', camera_only = false): Field =>
  ({ key, label, type, placeholder, required: false, options: [], camera_only });
interface Method { id: string; label: string; description: string; fields: Field[]; available: boolean; test?: boolean; protocols?: string[] }
/** A push camera's stream key and gateway path. The server shows the key once, right after creating it. */
interface PushInfo { path: string; key: string; whip_url: string }
interface Brand { id: string; label: string; custom: boolean }
// Used until the catalogue arrives, and if it cannot be loaded: the form then works as plain auto-detect.
const AUTO: Method = { id: 'auto', label: 'Auto-detect', description: '', available: true,
  fields: [f('host', 'IP address or hostname', 'text', '192.168.1.50'), f('port', 'Port (optional)', 'number'), f('username', 'Username'),
    f('password', 'Password', 'password'), f('vendor_hint', 'Brand (optional)', 'brand'),
    f('rtsp_path', 'RTSP path or full RTSP URL (optional)', 'text', '/stream1  or  rtsp://host:554/path', true)] };
const localZone = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'; } catch { return 'UTC'; } };
const BRAND_METHOD = 'vendor_http_profiles';   // the method a brand typed by hand can be added to
const AUTO_STEPS = ['Checking network policy', 'Scanning device ports', 'Trying ONVIF', 'Trying RTSP and brand patterns', 'Reading stream details'];

const EMPTY = { name: '', site_id: '', host: '', port: '', rtsp_port: '', username: '', password: '', vendor_hint: '', rtsp_path: '',
  max_concurrent_streams: '4', url: '', brand_main: '', brand_sub: '' };

/** A saved device opened for editing. Credentials and stream paths are never read back, so those start blank. */
export interface EditTarget { kind: Kind; id: string; name: string; site_id: string; host: string; port?: number | null; max_concurrent_streams?: number; adapter?: string | null }

/** Add Camera / Add Recorder wizard: enter -> Test (Connection Report) -> choose -> Save.
 *  The server re-validates on save; credentials are sent once and never read back.
 *  With `edit` the same form changes a saved device: blank credentials keep the stored ones. */
export function AddDevice({ onSaved, initialSiteId, edit, onCancel }: {
  onSaved: () => void; initialSiteId?: string | null; edit?: EditTarget; onCancel?: () => void;
}) {
  const [kind, setKind] = useState<Kind>(edit?.kind || 'camera');
  const [sites, setSites] = useState<Site[]>([]);
  const [form, setForm] = useState(edit ? { ...EMPTY, name: edit.name, site_id: edit.site_id, host: edit.host,
    port: edit.port ? String(edit.port) : '', max_concurrent_streams: String(edit.max_concurrent_streams || 4) } : EMPTY);
  const [dirty, setDirty] = useState(false);   // edit only: a connection field changed, so a new test is needed
  const [report, setReport] = useState<ConnectionReport | null>(null);
  const [selected, setSelected] = useState<Record<number, boolean>>({});
  const [names, setNames] = useState<Record<number, string>>({});
  const [unverified, setUnverified] = useState(false);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [step, setStep] = useState(0);
  const [methods, setMethods] = useState<Method[]>([AUTO]);
  const [brands, setBrands] = useState<Brand[]>([]);
  const [methodId, setMethodId] = useState('auto');
  const [brandId, setBrandId] = useState('');   // brand chosen in the first step; '' = other / generic (the brand input stays in the form)
  const [push, setPush] = useState<PushInfo | null>(null);
  const method = methods.find((m) => m.id === methodId) || AUTO;
  const pushEdit = edit?.adapter === 'push';   // a saved push camera: only its name and stream key can change
  const noTest = method.test === false;        // push ingest: nothing to test, the camera is saved directly
  const isCloud = (m: Method) => !!m.protocols?.includes('cloud');   // cloud: one channel per camera, no recorders
  // The inputs of the chosen method. A recorder has no single stream path, so camera-only inputs are left out for it.
  // A brand chosen in the first step already supplies the brand hint, so the brand / API-type input is left out.
  const picked = edit ? undefined : brands.find((b) => b.id === brandId);
  const fields = pushEdit ? [] : method.fields.filter((x) => (!x.camera_only || kind === 'camera') && !(picked && x.key === 'vendor_hint'));
  const has = (key: FieldKey) => fields.some((x) => x.key === key);
  const brandField = fields.find((x) => x.type === 'brand');
  const TEST_STEPS = method.id === 'auto' ? AUTO_STEPS
    : ['Checking network policy', 'Scanning device ports', `Trying ${method.label}`, 'Reading stream details'];
  // The brand box holds what the user sees (a display name); the server gets the brand id as the vendor hint.
  const brandText = form.vendor_hint.trim();
  const brand = brandField && brands.find((b) => [b.id, b.label.toLowerCase()].includes(brandText.toLowerCase()));
  const newBrand = method.id === BRAND_METHOD && !!brandText && !brand;
  // The brand box: a brand from the list is picked like before; text that is not in the list becomes the brand
  // typed by hand (only for methods that have a brand input).
  const showBrandCombo = !edit && brands.length > 0;
  const brandTypeable = method.fields.some((x) => x.type === 'brand');
  const brandOptions: ComboOption[] = [{ value: '', label: 'Other / generic', hint: 'Enter a brand yourself or let the server detect it' },
    ...brands.map((b) => ({ value: b.id, label: b.label }))];
  const methodOptions: ComboOption[] = methods.map((m) => {
    const camerasOnly = m.test === false && (kind === 'recorder' || !!edit);   // push: new single cameras only
    const cloudOnRecorder = isCloud(m) && kind === 'recorder';
    return { value: m.id, label: m.label, disabled: !m.available || camerasOnly || cloudOnRecorder,
      hint: !m.available ? 'Not available on this server' : camerasOnly ? 'For a new single camera'
        : cloudOnRecorder ? 'Single camera only: add each channel by its number' : m.description };
  });

  useEffect(() => {
    api<{ methods: Method[]; brands: Brand[] }>('GET', '/connection-methods')
      .then((c) => { setMethods(c.methods); setBrands(c.brands); })
      .catch(() => setError('The connection methods could not be loaded, so only Auto-detect is offered. Restart the backend if it was just updated.'));
  }, []);

  // The server answers once at the end, so the steps only show roughly where a test usually is.
  useEffect(() => {
    if (busy !== 'test') return;
    setStep(0);
    const timer = window.setInterval(() => setStep((s) => Math.min(s + 1, TEST_STEPS.length - 1)), 2500);
    return () => window.clearInterval(timer);
  }, [busy]);

  useEffect(() => {
    // Devices need a location to belong to. A fresh installation gets one default location automatically
    // (with no extra networks: the server's configured allow-list still decides which addresses it may reach).
    api<Site[]>('GET', '/sites')
      .then(async (s) => s.length || edit ? s : [await api<Site>('POST', '/sites', { name: 'Default', address: null, timezone: localZone(), allowed_cidrs: [] })])
      .then((s) => { setSites(s); const preferred = s.find((x) => x.id === initialSiteId) || s[0];
        if (preferred) setForm((f) => ({ ...f, site_id: f.site_id || preferred.id })); })
      .catch((e) => setError(e.message));
  }, []);

  const set = (key: keyof typeof EMPTY) => (e: { target: { value: string } }) => {
    setForm({ ...form, [key]: e.target.value });
    if (key !== 'name') setReport(null);   // connection details changed: the old report no longer applies
    if (key !== 'name' && key !== 'max_concurrent_streams') setDirty(true);
  };

  function pickMethod(id: string) {
    setMethodId(id); setReport(null); setError(''); setDirty(true);
    setForm({ ...form, vendor_hint: '', brand_main: '', brand_sub: '' });   // a brand name is not a valid "API type" and vice versa
  }

  function pickBrand(id: string) {
    setBrandId(id); setReport(null); setError(''); setDirty(true);
    setForm({ ...form, vendor_hint: '', brand_main: '', brand_sub: '' });
  }

  function typeBrand(text: string) {
    const match = brands.find((b) => b.label.toLowerCase() === text.trim().toLowerCase());
    if (match) return pickBrand(match.id);
    setBrandId(''); setReport(null); setError(''); setDirty(true);
    setForm({ ...form, vendor_hint: text });
  }

  function payload() {
    const pathOrUrl = has('rtsp_path') ? form.rtsp_path.trim() : '';
    const isUrl = pathOrUrl.toLowerCase().startsWith('rtsp://');
    return {
      host: isUrl || !has('host') ? null : form.host.trim(),
      port: has('port') && form.port ? Number(form.port) : null,
      rtsp_port: has('rtsp_port') && form.rtsp_port ? Number(form.rtsp_port) : null,
      username: form.username || null,
      password: form.password || null,
      vendor_hint: picked ? picked.id : has('vendor_hint') ? (brand?.id || brandText || null) : null,
      rtsp_url: isUrl ? pathOrUrl : null,
      rtsp_path: !isUrl && pathOrUrl ? pathOrUrl : null,
      stream_url: has('url') ? form.url.trim() || null : null,
      method: method.id === 'auto' ? null : method.id,
      site_id: form.site_id,
    };
  }

  async function addBrand() {
    setBusy('brand'); setError('');
    try {
      const saved = await api<Brand>('POST', '/brands', { name: brandText, main_path: form.brand_main.trim(), sub_path: form.brand_sub.trim() || null });
      setBrands([...brands.filter((b) => b.id !== saved.id), saved].sort((a, b) => a.label.localeCompare(b.label)));
      setForm({ ...form, vendor_hint: saved.label, brand_main: '', brand_sub: '' });
    } catch (err) { setError((err as Error).message); }
    finally { setBusy(''); }
  }

  async function newPushKey() {
    if (!window.confirm('Create a new stream key? The camera stops publishing until the new key is entered on it.')) return;
    setBusy('key'); setError('');
    try { setPush((await api<{ push: PushInfo }>('POST', `/cameras/${edit!.id}/push-key`)).push); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(''); }
  }

  async function test(e: FormEvent) {
    e.preventDefault();
    if (noTest || pushEdit) { if (canSave) void save(); return; }
    setBusy('test'); setError(''); setReport(null); setUnverified(false);
    try {
      const r = await api<ConnectionReport>('POST', edit ? `/${kind}s/${edit.id}/test` : kind === 'camera' ? '/cameras/test' : '/recorders/test', payload());
      setReport(r);
      setSelected(Object.fromEntries(r.channels.map((c) => [c.channel_no, true])));
      setNames(Object.fromEntries(r.channels.map((c) => [c.channel_no, `${form.name || 'Recorder'} - ${c.name}`])));
    } catch (err) { setError((err as Error).message); }
    finally { setBusy(''); }
  }

  async function save() {
    setBusy('save'); setError('');
    try {
      if (edit) {
        await api('PUT', `/${kind}s/${edit.id}`, kind === 'camera'
          ? { ...payload(), name: form.name, save_unverified: unverified }
          : { ...payload(), name: form.name, max_concurrent_streams: Number(form.max_concurrent_streams) || 4 });
      } else if (kind === 'camera') {
        const saved = await api<{ push?: PushInfo }>('POST', '/cameras', { ...payload(), name: form.name, save_unverified: unverified });
        if (saved.push) { setPush(saved.push); return; }   // show the stream key before leaving the wizard
      } else {
        const channels = report!.channels.filter((c) => selected[c.channel_no]).map((c) => ({ channel_no: c.channel_no, name: names[c.channel_no] }));
        await api('POST', '/recorders', { ...payload(), name: form.name, channels, max_concurrent_streams: Number(form.max_concurrent_streams) || 4 });
      }
      onSaved();
    } catch (err) {
      const apiErr = err as ApiError;
      if (apiErr.detail?.report) setReport(apiErr.detail.report);
      setError(apiErr.message);
    } finally { setBusy(''); }
  }

  if (sites.length === 0 && !error) return <div className="card empty"><Spinner size={26} /><p className="muted">Preparing the form…</p></div>;

  const selectedCount = report ? report.channels.filter((c) => selected[c.channel_no]).length : 0;
  const exactSource = (has('rtsp_path') && !!form.rtsp_path.trim()) || (has('url') && !!form.url.trim());
  // Editing: name / stream-limit changes save directly; changed connection details need a passing test first.
  const canSave = !!form.name.trim() && (pushEdit || (noTest && !edit) ? true : edit
    ? (!dirty || report?.ok || (kind === 'camera' && unverified && exactSource))
    : kind === 'camera'
      ? (report?.ok || (unverified && exactSource))
      : (report?.ok && selectedCount > 0));
  const pickChannels = kind === 'recorder' && !edit;   // an edit keeps the recorder's saved channels
  const keep = edit ? ' (leave blank to keep current)' : '';
  const saveButton = (
    <button type="button" className="primary" disabled={!canSave || !!busy} onClick={save}>
      {busy === 'save' ? <><Spinner size={15} /> Saving…</> : edit ? 'Save changes' : kind === 'camera' ? 'Save camera' : `Save recorder with ${selectedCount} channel(s)`}
    </button>
  );

  // The form's inputs in three groups. The brand box replaces the brand input of the method while it is shown.
  const formFields = fields.filter((x) => !(showBrandCombo && x.type === 'brand'));
  const connFields = formFields.filter((x) => ['host', 'port', 'rtsp_port', 'url'].includes(x.key));
  const loginFields = formFields.filter((x) => x.key === 'username' || x.key === 'password');
  const otherFields = formFields.filter((x) => !connFields.includes(x) && !loginFields.includes(x));
  const renderField = (x: Field) => (
    <label key={x.key}>{x.label}{edit && (x.key === 'username' || x.key === 'password') ? keep : ''}
      {x.type === 'select' ? (
        <select value={form[x.key]} onChange={set(x.key)} required={x.required}>
          {x.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      ) : x.type === 'brand' ? (
        <>
          <input value={form[x.key]} onChange={set(x.key)} list="brand-list" autoComplete="off" required={x.required} placeholder={x.placeholder} />
          <datalist id="brand-list">{brands.map((b) => <option key={b.id} value={b.label} />)}</datalist>
        </>
      ) : (
        <input value={form[x.key]} onChange={set(x.key)} placeholder={x.placeholder} required={x.required && !edit}
          type={x.type === 'password' ? 'password' : 'text'} inputMode={x.type === 'number' ? 'numeric' : undefined}
          autoComplete={x.type === 'password' ? 'new-password' : 'off'} />
      )}
    </label>
  );

  if (push) {
    const host = window.location.hostname;
    const rows: [string, string][] = [
      ['RTMP', `rtmp://${host}:1935/${push.path}?key=${push.key}`],
      ['RTSP', `rtsp://push:${push.key}@${host}:8554/${push.path}`],
      ['SRT', `srt://${host}:8890?streamid=publish:${push.path}:push:${push.key}`],
      ['WHIP (WebRTC)', new URL(push.whip_url, window.location.href).href],
    ];
    return (
      <div className="wizard page">
        <div className="card report report-ok">
          <h3 className="ok"><Icon name="check" /> Stream key ready for “{form.name}”</h3>
          <p>Enter one of these addresses in the camera, recorder or encoder (its RTMP / “push stream” / “platform access” settings). The camera shows as online once it is publishing.</p>
          <div className="table-wrap"><table>
            <thead><tr><th>Protocol</th><th>Publish address</th></tr></thead>
            <tbody>{rows.map(([label, url]) => <tr key={label}><td>{label}</td><td className="mono">{url}</td></tr>)}</tbody>
          </table></div>
          <p className="muted">Devices that ask for a server and a stream key separately: server <span className="mono">rtmp://{host}:1935/</span>, key <span className="mono">{push.path}?key={push.key}</span></p>
          <p className="muted">To relay a camera from its own network: <span className="mono">ffmpeg -rtsp_transport tcp -i rtsp://CAMERA -c copy -f rtsp {rows[1][1]}</span></p>
          <div className="warning">Copy the key now. It is not shown again; a new one can be created from the camera’s edit page.</div>
          <div className="form-actions"><button type="button" className="primary" onClick={onSaved}>Done</button></div>
        </div>
      </div>
    );
  }

  return (
    <div className="wizard page">
      <PageHead title={edit ? 'Edit device' : 'Add device'} sub={edit ? undefined : 'Connect a single camera or a DVR / NVR, test the connection, then save'}>
        {!edit && onCancel && <button type="button" onClick={onCancel}><Icon name="left" size={15} /> Back to devices</button>}
      </PageHead>
      <div className="toolbar">
        {edit ? (
          <>
            <button type="button" onClick={onCancel}><Icon name="left" size={15} /> Back to devices</button>
            <span className="muted">Editing {kind === 'camera' ? 'camera' : 'recorder'} “{edit.name}”</span>
          </>
        ) : (
          <div className="seg-group">
            <button className={kind === 'camera' ? 'active' : ''} onClick={() => { setKind('camera'); setReport(null); }}><Icon name="camera" size={15} /> Single camera</button>
            <button className={kind === 'recorder' ? 'active' : ''} onClick={() => { setKind('recorder'); setReport(null); if (noTest || isCloud(method)) setMethodId('auto'); }}><Icon name="server" size={15} /> DVR / NVR (many channels)</button>
          </div>
        )}
      </div>

      {pushEdit && (
        <div className="card">
          <h3>Push camera</h3>
          <p className="muted small">This camera publishes to the server, so it has no address to edit. If its stream key is lost or exposed, create a new one and enter it on the camera.</p>
          <button type="button" disabled={!!busy} onClick={newPushKey}>{busy === 'key' ? <><Spinner size={15} /> Creating…</> : 'New stream key'}</button>
        </div>
      )}

      <form className="card device-form" onSubmit={test}>
        <section className="form-section">
          <SectionHead icon={kind === 'camera' ? 'camera' : 'server'} title="Device" desc="Name it and choose how the server connects to it." />
          <div className="section-body">
          <div className="form-grid">
            <label>Name<input value={form.name} onChange={set('name')} required maxLength={120} placeholder={kind === 'camera' ? 'e.g. Front entrance' : 'e.g. Main office DVR'} /></label>
            {showBrandCombo && (
              <div className="field">Brand
                <Combo ariaLabel="Brand" placeholder="Search or pick a brand" text={picked ? picked.label : brandTypeable ? form.vendor_hint : ''}
                  selected={picked?.id || ''} options={brandOptions} onPick={pickBrand} onText={brandTypeable ? typeBrand : undefined} />
                <small className="hint">{picked ? `Tries ${picked.label}'s stream address pattern first and only asks for what it needs.`
                  : 'Pick the brand, or leave it to be detected automatically.'}</small>
              </div>
            )}
            {!pushEdit && (
              <div className="field">Connection type
                <Combo ariaLabel="Connection type" placeholder="Search or pick a connection type" text={method.label}
                  selected={method.id} options={methodOptions} onPick={pickMethod} />
                <small className="hint" title={method.description || undefined}>{method.description || 'Choose how the server should reach this device.'}</small>
              </div>
            )}
          </div>
          {newBrand && (
            <div className="form-grid brand-new">
              <label>Main stream path for “{brandText}”<input value={form.brand_main} onChange={set('brand_main')} placeholder="/live/ch{ch}/main" /></label>
              <label>Sub stream path (optional)<input value={form.brand_sub} onChange={set('brand_sub')} placeholder="/live/ch{ch}/sub" /></label>
              <div className="form-actions">
                <span className="muted small">“{brandText}” is a new brand. Enter its RTSP path once ({'{ch}'} = channel number) and it joins the list.</span>
                <button type="button" disabled={!!busy || !form.brand_main.trim()} onClick={addBrand}>
                  {busy === 'brand' ? <><Spinner size={15} /> Adding…</> : <><Icon name="plus" size={15} /> Add brand</>}
                </button>
              </div>
            </div>
          )}
          </div>
        </section>

        {(connFields.length > 0 || kind === 'recorder') && (
          <section className="form-section">
            <SectionHead icon="pin" title="Connection" desc="Where the server can reach the device." />
            <div className="form-grid">
              {connFields.map(renderField)}
              {kind === 'recorder' && <label>Max simultaneous streams<input value={form.max_concurrent_streams} onChange={set('max_concurrent_streams')} inputMode="numeric" /></label>}
            </div>
          </section>
        )}

        {loginFields.length > 0 && (
          <section className="form-section">
            <SectionHead icon="lock" title="Sign-in" desc={edit ? 'Leave blank to keep the saved sign-in.' : 'The account set up on the device. It is not shown again after saving.'} />
            <div className="form-grid">{loginFields.map(renderField)}</div>
          </section>
        )}

        {otherFields.length > 0 && (
          <section className="form-section">
            <SectionHead icon="play" title="Stream" desc="Optional. Only needed when the stream is not found automatically." />
            <div className="form-grid">{otherFields.map(renderField)}</div>
          </section>
        )}

        <div className="form-actions">
          {!noTest && !pushEdit && <button className="primary" disabled={!!busy || newBrand}>{busy === 'test' ? <><Spinner size={15} /> Testing…</> : 'Test connection'}</button>}
          {(edit || noTest) && !report && saveButton}
        </div>
      </form>

      {busy === 'test' && (
        <div className="card scan">
          <span className="radar big" />
          <div>
            <h3>Detecting the device…</h3>
            <ol className="steps">
              {TEST_STEPS.map((label, i) => <li key={label} className={i < step ? 'done' : i === step ? 'now' : ''}>{label}</li>)}
            </ol>
            <p className="muted small">Protocol detection can take up to a minute.</p>
          </div>
        </div>
      )}

      {error && <div className="error">{error}</div>}

      {report && (
        <div className={report.ok ? 'card report report-ok' : 'card report report-bad'}>
          <h3 className={report.ok ? 'ok' : 'bad'}><Icon name={report.ok ? 'check' : 'alert'} /> {report.ok ? 'Connection OK' : `Connection failed: ${report.reason_code}`}</h3>
          <p>{report.message}</p>
          {report.remediation && <p className="muted">{report.remediation}</p>}
          {report.selected && <p>Selected method: <AdapterTag adapter={report.selected.adapter} /> <span className="muted">({report.selected.protocol})</span></p>}
          <p className="muted">Open ports: {report.open_ports.join(', ') || 'none'}</p>
          {report.attempts.length > 0 && (
            <div className="table-wrap"><table>
              <thead><tr><th>Method tested</th><th>Result</th><th>Detail</th><th>Time</th></tr></thead>
              <tbody>{report.attempts.map((a) => (
                <tr key={a.adapter}><td>{a.adapter}</td><td className={a.ok ? 'ok' : 'bad'}>{a.reason_code}</td><td>{a.message}</td><td>{a.duration_ms} ms</td></tr>
              ))}</tbody>
            </table></div>
          )}
          {report.warnings.map((w) => <div className="warning" key={w}>{w}</div>)}

          {report.ok && (
            <div className="table-wrap"><table>
              <thead><tr>{pickChannels && <th>Add</th>}<th>Channel</th>{pickChannels && <th>Camera name</th>}<th>Streams</th><th>State</th></tr></thead>
              <tbody>{report.channels.map((c) => (
                <tr key={c.channel_no}>
                  {pickChannels && <td><input type="checkbox" checked={!!selected[c.channel_no]} onChange={(e) => setSelected({ ...selected, [c.channel_no]: e.target.checked })} /></td>}
                  <td>{c.channel_no}</td>
                  {pickChannels && <td><input value={names[c.channel_no] || ''} onChange={(e) => setNames({ ...names, [c.channel_no]: e.target.value })} maxLength={120} /></td>}
                  <td>{c.streams.map((s) => `${s.label}: ${s.codec || '?'}${s.width ? ` ${s.width}x${s.height}` : ''}${s.fps ? ` at ${s.fps} fps` : ''}`).join(', ')}</td>
                  <td>{c.online === false ? 'offline' : 'online'}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}

          {!report.ok && kind === 'camera' && (
            <label className="inline">
              <input type="checkbox" checked={unverified} onChange={(e) => setUnverified(e.target.checked)} />
              Save anyway and mark as unverified (requires the exact RTSP path or URL)
            </label>
          )}
          <div className="form-actions">{saveButton}</div>
        </div>
      )}
    </div>
  );
}
