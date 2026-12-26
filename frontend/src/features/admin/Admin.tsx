import { FormEvent, useCallback, useEffect, useState } from 'react';
import { api, AuditRow, isAdmin, isSingleUser, Site, StorageKind, StorageProfile, User } from '../../api/client';
import { Icon, PageHead, SectionHead, Tabs, toast } from '../../ui';

const ROLES = ['viewer', 'operator', 'admin', 'auditor', 'super_admin'];
type Tab = 'users' | 'storage' | 'audit';

export function Admin({ user }: { user: User }) {
  const admin = isAdmin(user);
  const multiUser = admin && !isSingleUser();   // single-user installations have no user management
  const [tab, setTab] = useState<Tab>(multiUser ? 'users' : 'audit');
  return (
    <div className="page">
      <PageHead title="Settings" sub={multiUser ? 'Users, recording storage and the audit trail' : admin ? 'Recording storage and the audit trail' : 'Audit trail'} />
      <Tabs value={tab} onChange={setTab} items={[
        ...(multiUser ? [{ id: 'users' as Tab, label: 'Users', icon: 'user' }] : []),
        ...(admin ? [{ id: 'storage' as Tab, label: 'Recording storage', icon: 'folder' }] : []),
        { id: 'audit' as Tab, label: 'Audit log', icon: 'lock' },
      ]} />
      {admin && !multiUser && <p className="muted small"><Icon name="lock" size={13} /> Single-admin installation: {user.email} is the only account.</p>}
      {tab === 'users' && multiUser && <Users me={user} />}
      {tab === 'storage' && admin && <Storage />}
      {tab === 'audit' && <Audit />}
    </div>
  );
}

const KIND_LABEL: Record<StorageKind, string> = { local: 'Local folder', s3: 'S3-compatible', azure: 'Azure Blob', gcs: 'Google Cloud Storage' };
type StorageForm = { name: string; kind: StorageKind; f: Record<string, string>; path_style: boolean; absolute: boolean };
const emptyStorage = (): StorageForm => ({ name: '', kind: 'local', f: {}, path_style: false, absolute: false });

const fmtBytes = (n: number) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.round(n / 1e3)} KB`);
const where = (p: StorageProfile) => {
  const c = p.config as Record<string, string>;
  const pre = c.prefix ? `/${c.prefix}` : '';
  return p.kind === 'local' ? (p.folder || c.path) : p.kind === 'azure' ? `${c.account_name}/${c.container}${pre}` : `${c.bucket}${pre}`;
};

/** Where recordings go: a folder on the server or a cloud bucket. Keys are write-only and are never shown again. */
function Storage() {
  const [items, setItems] = useState<StorageProfile[]>([]);
  const [form, setForm] = useState<StorageForm | null>(null);
  const [editId, setEditId] = useState<string | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(() => api<StorageProfile[]>('GET', '/recording/storage').then(setItems).catch((e) => setError(e.message)), []);
  useEffect(() => { void load(); }, [load]);

  const set = (key: string, value: string) => form && setForm({ ...form, f: { ...form.f, [key]: value } });
  const field = (key: string, label: string, opts: { placeholder?: string; secret?: boolean; required?: boolean; hint?: string } = {}) => (
    <label>{label}
      <input value={form?.f[key] ?? ''} onChange={(e) => set(key, e.target.value)} placeholder={opts.placeholder} required={opts.required && !(opts.secret && editId)}
        type={opts.secret ? 'password' : 'text'} autoComplete={opts.secret ? 'new-password' : 'off'} />
      {(opts.hint || (opts.secret && editId)) && <span className="hint">{opts.secret && editId ? 'Leave blank to keep the saved value.' : opts.hint}</span>}
    </label>
  );

  function open(p?: StorageProfile) {
    setError('');
    setEditId(p?.id ?? null);
    if (!p) return setForm(emptyStorage());
    const c = p.config as Record<string, string>;
    setForm({ name: p.name, kind: p.kind, path_style: !!p.config.path_style, absolute: !!p.config.absolute,
      f: { path: c.path ?? '', bucket: c.bucket ?? '', region: c.region ?? '', prefix: c.prefix ?? '', endpoint: c.endpoint ?? '',
        account_name: c.account_name ?? '', container: c.container ?? '', quota_gb: p.config.quota_gb ? String(p.config.quota_gb) : '' } });
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!form) return;
    const f = form.f;
    const keys = { local: ['path'], s3: ['bucket', 'region', 'prefix', 'endpoint'], azure: ['account_name', 'container', 'prefix', 'endpoint'], gcs: ['bucket', 'prefix'] }[form.kind];
    const secrets = { local: [], s3: ['access_key_id', 'secret_access_key'], azure: ['account_key', 'sas_token'], gcs: ['service_account_json'] }[form.kind];
    const body: Record<string, unknown> = { name: form.name.trim(), kind: form.kind,
      config: { ...Object.fromEntries(keys.map((k) => [k, (f[k] ?? '').trim()])), ...(form.kind === 's3' ? { path_style: form.path_style } : {}),
        ...(form.kind === 'local' && form.absolute ? { absolute: true } : {}),
        quota_gb: (f.quota_gb ?? '').trim() } };
    for (const k of secrets) if ((f[k] ?? '').trim()) body[k] = f[k]!.trim();
    try {
      await (editId ? api('PUT', `/recording/storage/${editId}`, body) : api('POST', '/recording/storage', body));
      toast('ok', editId ? 'Storage updated' : 'Storage added. Use Test to check it works.');
      setForm(null); setEditId(null); setError(''); await load();
    } catch (err) { setError((err as Error).message); }
  }

  async function test(p: StorageProfile) {
    setBusy(p.id);
    try {
      const r = await api<{ ok: boolean; message: string }>('POST', `/recording/storage/${p.id}/test`);
      toast(r.ok ? 'ok' : 'bad', `${p.name}: ${r.message}`);
      await load();
    } catch (err) { toast('bad', (err as Error).message); }
    finally { setBusy(''); }
  }

  async function remove(p: StorageProfile) {
    if (!window.confirm(`Delete the storage "${p.name}"? Recordings already stored there are not deleted.`)) return;
    try { await api('DELETE', `/recording/storage/${p.id}`); setError(''); await load(); } catch (err) { setError((err as Error).message); }
  }

  return (
    <div>
      <p className="muted">
        Recordings of the NVR / DVR cameras in a device group are written to the storage chosen for that group (Devices &gt; Device Groups).
        Cloud keys are stored encrypted and are never shown again.
      </p>
      {error && <div className="error">{error}</div>}
      <div className="toolbar">
        <span className="muted">{items.length ? `${items.length} storage${items.length === 1 ? '' : 's'}` : 'No storage yet'}</span>
        <span className="spacer" />
        {!form && <button className="primary" onClick={() => open()}><Icon name="plus" size={15} /> Add storage</button>}
      </div>

      {form && (
        <form className="card device-form" onSubmit={save}>
          <section className="form-section">
            <SectionHead icon="folder" title={editId ? 'Edit storage' : 'New storage'} desc="A name, and whether recordings stay on this computer or go to a cloud." />
            <div className="form-grid">
              <label>Name<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required maxLength={120} placeholder="Head office archive" /></label>
              <label>Type
                <select value={form.kind} disabled={!!editId} onChange={(e) => setForm({ ...emptyStorage(), name: form.name, kind: e.target.value as StorageKind })}>
                  {(Object.keys(KIND_LABEL) as StorageKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
                </select>
              </label>
            </div>
          </section>

          {form.kind === 'local' ? (
            <section className="form-section">
              <SectionHead icon="server" title="Folder" desc="Where on the server's computer the recordings are saved." />
              <div className="form-grid">
                <label>Save to
                  <select value={form.absolute ? 'any' : 'inside'} disabled={!!editId && !!items.find((p) => p.id === editId)?.segments}
                    onChange={(e) => setForm({ ...form, absolute: e.target.value === 'any', f: { ...form.f, path: '' } })}>
                    <option value="inside">The server's recordings folder</option>
                    <option value="any">A folder I choose (any drive)</option>
                  </select>
                </label>
                {form.absolute
                  ? field('path', 'Full folder path', { required: true, placeholder: 'D:\\CCTV\\Recordings', hint: 'Created if it does not exist. Not a drive root or a system folder.' })
                  : field('path', 'Folder name', { required: true, placeholder: 'head-office', hint: "A sub-folder of the server's recordings folder." })}
              </div>
            </section>
          ) : (
            <>
              <section className="form-section">
                <SectionHead icon="pin" title="Location" desc="The bucket or container the recordings are uploaded to." />
                <div className="form-grid">
                  {form.kind === 's3' && <>
                    {field('bucket', 'Bucket', { required: true, placeholder: 'my-cctv-recordings' })}
                    {field('region', 'Region', { placeholder: 'eu-west-1' })}
                    {field('prefix', 'Folder prefix (optional)', { placeholder: 'cctv' })}
                    {field('endpoint', 'Custom endpoint (optional)', { placeholder: 'https://minio.example.com:9000', hint: 'For MinIO, Wasabi, Cloudflare R2, Backblaze B2 ...' })}
                    <label className="inline"><input type="checkbox" checked={form.path_style} onChange={(e) => setForm({ ...form, path_style: e.target.checked })} /> Path-style addressing (MinIO and some others)</label>
                  </>}
                  {form.kind === 'azure' && <>
                    {field('account_name', 'Storage account', { required: true, placeholder: 'mycctvaccount' })}
                    {field('container', 'Container', { required: true, placeholder: 'recordings' })}
                    {field('prefix', 'Folder prefix (optional)', { placeholder: 'cctv' })}
                    {field('endpoint', 'Custom endpoint (optional)')}
                  </>}
                  {form.kind === 'gcs' && <>
                    {field('bucket', 'Bucket', { required: true, placeholder: 'my-cctv-recordings' })}
                    {field('prefix', 'Folder prefix (optional)', { placeholder: 'cctv' })}
                  </>}
                </div>
              </section>
              <section className="form-section">
                <SectionHead icon="lock" title="Access" desc="Stored encrypted and never shown again." />
                <div className="form-grid">
                  {form.kind === 's3' && <>
                    {field('access_key_id', 'Access key ID', { secret: true, hint: 'Leave both keys empty to use the server\'s own role.' })}
                    {field('secret_access_key', 'Secret access key', { secret: true })}
                  </>}
                  {form.kind === 'azure' && <>
                    {field('account_key', 'Account key', { secret: true, required: true, hint: 'Or a SAS token instead.' })}
                    {field('sas_token', 'SAS token (instead of the key)', { secret: true })}
                  </>}
                  {form.kind === 'gcs' && field('service_account_json', 'Service account key (JSON)', { secret: true, required: true, hint: 'Paste the content of the JSON key file.' })}
                </div>
              </section>
            </>
          )}

          <section className="form-section">
            <SectionHead icon="settings" title="Size limit" desc="Optional. Past the limit the oldest recordings are removed first." />
            <div className="form-grid">
              <label>Size limit in GB
                <input value={form.f.quota_gb ?? ''} onChange={(e) => set('quota_gb', e.target.value)} inputMode="decimal" placeholder="No limit" />
              </label>
            </div>
          </section>
          <div className="form-actions">
            <button type="button" onClick={() => { setForm(null); setEditId(null); setError(''); }}>Cancel</button>
            <button className="primary">{editId ? 'Save changes' : 'Add storage'}</button>
          </div>
        </form>
      )}

      {items.length > 0 && (
        <div className="card table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Type</th><th>Location</th><th>Recordings</th><th>Used by</th><th>Status</th><th /></tr></thead>
            <tbody>
              {items.map((p) => (
                <tr key={p.id}>
                  <td><b>{p.name}</b></td>
                  <td><span className="tag">{KIND_LABEL[p.kind]}</span></td>
                  <td className="mono">{where(p)}</td>
                  <td>{p.segments ? `${p.segments} · ${fmtBytes(p.size_bytes)}` : <span className="muted">None yet</span>}
                    {p.config.quota_gb ? <small className="muted"> of {p.config.quota_gb} GB</small> : null}</td>
                  <td>{p.groups ? `${p.groups} group${p.groups === 1 ? '' : 's'}` : <span className="muted">Unused</span>}</td>
                  <td>{p.last_error
                    ? <span className="pill pill-offline" title={p.last_error}>Problem</span>
                    : <span className="pill pill-online">OK</span>}
                    {p.last_error && <small className="muted"> {p.last_error.split(':')[0]}</small>}</td>
                  <td className="actions">
                    <button disabled={busy === p.id} onClick={() => test(p)}><Icon name="check" size={14} /> {busy === p.id ? 'Testing...' : 'Test'}</button>
                    <button className="icon-btn" title="Edit storage" onClick={() => open(p)}><Icon name="edit" size={16} /></button>
                    <button className="icon-btn danger" title="Delete storage" onClick={() => void remove(p)}><Icon name="trash" size={16} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Users({ me }: { me: User }) {
  const [users, setUsers] = useState<User[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [form, setForm] = useState({ email: '', password: '', role: 'viewer' });
  const [access, setAccess] = useState<User | null>(null);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [error, setError] = useState('');
  const roles = ROLES.filter((r) => r !== 'super_admin' || me.role === 'super_admin');

  const load = useCallback(async () => {
    try {
      const [u, s] = await Promise.all([api<User[]>('GET', '/users'), api<Site[]>('GET', '/sites')]);
      setUsers(u); setSites(s);
    } catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function run(fn: () => Promise<unknown>) {
    try { await fn(); setError(''); await load(); } catch (e) { setError((e as Error).message); }
  }

  function create(e: FormEvent) {
    e.preventDefault();
    void run(async () => { await api('POST', '/users', form); setForm({ email: '', password: '', role: 'viewer' }); });
  }

  return (
    <div>
      {error && <div className="error">{error}</div>}
      <form className="card form-grid" onSubmit={create}>
        <label>Email<input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required /></label>
        <label>Password (min. 10 characters)<input type="password" value={form.password} minLength={10} autoComplete="new-password" onChange={(e) => setForm({ ...form, password: e.target.value })} required /></label>
        <label>Role<select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>{roles.map((r) => <option key={r}>{r}</option>)}</select></label>
        <div className="form-actions"><button className="primary">Create user</button></div>
      </form>
      <div className="card table-wrap">
        <table>
          <thead><tr><th>Email</th><th>Role</th><th>Site access</th><th>Active</th></tr></thead>
          <tbody>
            {users.map((u) => {
              const locked = u.id === me.id || (u.role === 'super_admin' && me.role !== 'super_admin');
              return (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td><select value={u.role} disabled={locked} onChange={(e) => run(() => api('PATCH', `/users/${u.id}`, { role: e.target.value }))}>
                    {ROLES.map((r) => <option key={r} disabled={!roles.includes(r)}>{r}</option>)}
                  </select></td>
                  <td>{isAdmin(u) ? 'All sites' : u.role === 'auditor' ? '—' : (
                    <button onClick={() => { setAccess(u); setPicked(Object.fromEntries((u.site_ids || []).map((id) => [id, true]))); }}>
                      {(u.site_ids || []).length} site(s) · edit
                    </button>)}
                  </td>
                  <td><input type="checkbox" checked={u.is_active} disabled={locked} title="Disabling signs the user out and stops their streams"
                    onChange={(e) => run(() => api('PATCH', `/users/${u.id}`, { is_active: e.target.checked }))} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {access && (
        <div className="card">
          <h3>Site access for {access.email}</h3>
          <p className="muted">Saving signs this user out so the change applies immediately.</p>
          {sites.map((s) => (
            <label className="inline" key={s.id}>
              <input type="checkbox" checked={!!picked[s.id]} onChange={(e) => setPicked({ ...picked, [s.id]: e.target.checked })} /> {s.name}
            </label>
          ))}
          <div className="form-actions">
            <button onClick={() => setAccess(null)}>Cancel</button>
            <button className="primary" onClick={() => run(async () => {
              await api('PUT', `/users/${access.id}/site-access`, { site_ids: sites.filter((s) => picked[s.id]).map((s) => s.id) });
              setAccess(null);
            })}>Save access</button>
          </div>
        </div>
      )}
    </div>
  );
}

function Audit() {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [action, setAction] = useState('');
  const [chain, setChain] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(() => {
    api<AuditRow[]>('GET', `/audit?limit=200${action ? `&action=${encodeURIComponent(action)}` : ''}`).then(setRows).catch((e) => setError(e.message));
  }, [action]);
  useEffect(() => { load(); }, [load]);

  async function verify() {
    try {
      const r = await api<{ ok: boolean; rows: number; first_bad_id: number | null }>('GET', '/audit/verify');
      setChain(r.ok ? `Hash chain intact (${r.rows} entries).` : `Tampering detected at entry #${r.first_bad_id}.`);
    } catch (e) { setError((e as Error).message); }
  }

  return (
    <div>
      {error && <div className="error">{error}</div>}
      <div className="toolbar">
        <div className="input-icon"><Icon name="search" size={16} /><input placeholder="Filter by action prefix, e.g. device." value={action} onChange={(e) => setAction(e.target.value)} /></div>
        <button onClick={load}><Icon name="refresh" size={15} /> Refresh</button>
        <button onClick={verify}><Icon name="shield" size={15} /> Verify integrity</button>
        {chain && <span className={chain.startsWith('Hash') ? 'ok' : 'bad'}>{chain}</span>}
      </div>
      <div className="card table-wrap">
        <table>
          <thead><tr><th>#</th><th>Time</th><th>Action</th><th>Outcome</th><th>Actor</th><th>IP</th><th>Target</th><th>Detail</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td><td>{new Date(r.at).toLocaleString()}</td><td>{r.action}</td>
                <td><span className={`pill pill-${r.outcome === 'success' ? 'online' : r.outcome === 'denied' ? 'degraded' : 'offline'}`}>{r.outcome}</span></td>
                <td title={r.actor_id || ''}>{r.actor_id ? r.actor_id.slice(0, 8) : '—'}</td><td>{r.actor_ip || '—'}</td>
                <td>{r.target_type ? `${r.target_type} ${r.target_id ? r.target_id.slice(0, 8) : ''}` : '—'}</td>
                <td className="detail">{JSON.stringify(r.detail)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
