import { useCallback, useEffect, useState } from 'react';
import { api, Camera, canOperate, DeviceGroup, groupsFromLayout, GroupRecording, isAdmin, Recorder, RecordingGroupRow, RecordingSettings, saveLayout, StorageProfile, User } from '../../api/client';
import { AdapterTag, Icon, PageHead, SectionHead, Skeleton, Spinner, StatusPill, Tabs, toast } from '../../ui';
import { AddDevice, EditTarget } from '../onboarding/AddDevice';

export type DevicesTab = 'groups' | 'devices';

/** Devices page: its Device Groups and Devices tabs, plus the Add Device button that opens the creation page. */
export function Devices({ user, tab, onTab, onAdd, onView, onViewGroup }: {
  user: User; tab: DevicesTab; onTab: (t: DevicesTab) => void; onAdd: () => void; onView: (cameraId: string) => void; onViewGroup: (groupId: string) => void;
}) {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [recorders, setRecorders] = useState<Recorder[]>([]);
  const [groups, setGroups] = useState<DeviceGroup[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState<EditTarget | null>(null);
  const admin = isAdmin(user);
  const manage = canOperate(user);   // may create and change device groups

  const load = useCallback(async () => {
    try {
      const [c, r, d] = await Promise.all([api<Camera[]>('GET', '/cameras'), api<Recorder[]>('GET', '/recorders'),
        api<{ layout?: unknown }>('GET', '/dashboards')]);
      setCameras(c);
      setRecorders(r);
      setGroups(groupsFromLayout(d.layout));
      setError('');
    } catch (e) { setError((e as Error).message); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function act(fn: () => Promise<unknown>, done?: string) {
    try { await fn(); await load(); if (done) toast('ok', done); } catch (e) { setError((e as Error).message); }
  }

  const recorderName = Object.fromEntries(recorders.map((r) => [r.id, r.name]));
  const needle = search.trim().toLowerCase();
  const match = (d: { name: string; host: string }) => !needle || d.name.toLowerCase().includes(needle) || d.host.toLowerCase().includes(needle);
  const shownRecorders = recorders.filter(match);
  const shownCameras = cameras.filter(match);

  // A recorder channel shares the recorder's connection, so only its name is edited here.
  function renameChannel(c: Camera) {
    const name = window.prompt('Camera name', c.name)?.trim();
    if (name && name !== c.name) void act(() => api('PATCH', `/cameras/${c.id}`, { name }), `Camera renamed to "${name}"`);
  }

  if (editing && admin) {
    return <AddDevice key={editing.id} edit={editing} onCancel={() => setEditing(null)}
      onSaved={() => { setEditing(null); setLoading(true); void load(); toast('ok', 'Device updated'); }} />;
  }

  return (
    <div className="page">
      <PageHead title="Devices" sub="Group cameras together, and manage the recorders and cameras the server connects to" />
      <Tabs items={[{ id: 'groups' as DevicesTab, label: 'Device Groups', icon: 'folder', count: groups.length },
        { id: 'devices' as DevicesTab, label: 'Devices', icon: 'server', count: recorders.length + cameras.length }]} value={tab} onChange={onTab} />
      {error && <div className="error">{error}</div>}
      {tab === 'groups' ? (
        <DeviceGroups groups={groups} cameras={cameras} recorderName={recorderName} loading={loading} manage={manage} admin={admin}
          onChanged={() => void load()} onFail={setError} onViewGroup={onViewGroup} />
      ) : (<>
      <div className="toolbar">
        <div className="input-icon"><Icon name="search" size={16} /><input placeholder="Search name or address" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
        <span className="spacer" />
        <button onClick={() => { setLoading(true); void load(); }}><Icon name="refresh" size={15} /> Refresh</button>
        {admin && <button className="primary" onClick={onAdd}><Icon name="plus" size={15} /> Add device</button>}
      </div>

      <h3><Icon name="server" /> Recorders <span className="count-chip">{shownRecorders.length}</span></h3>
      <div className="card table-wrap">
        {loading ? <Skeleton rows={3} /> : (
          <table>
            <thead><tr><th>Name</th><th>Host</th><th>Method</th><th>Channels</th><th>Stream limit</th><th>Status</th>{admin && <th />}</tr></thead>
            <tbody>
              {shownRecorders.length === 0 && <tr><td colSpan={8} className="muted">No recorders{recorders.length ? ' match the filter' : ' yet'}.</td></tr>}
              {shownRecorders.map((r) => (
                <tr key={r.id}>
                  <td><b>{r.name}</b>{r.vendor && <small className="muted"> ({r.vendor})</small>}</td><td className="mono">{r.host}</td>
                  <td><AdapterTag adapter={r.adapter} /></td><td>{r.channel_count}</td>
                  <td>{r.max_concurrent_streams}</td><td><StatusPill status={r.status} /></td>
                  {admin && <td className="actions"><button className="icon-btn" title="Edit recorder" onClick={() => setEditing({ kind: 'recorder', id: r.id, name: r.name,
                    site_id: r.site_id, host: r.host, port: r.port, max_concurrent_streams: r.max_concurrent_streams })}><Icon name="edit" size={16} /></button><button className="icon-btn danger" title="Delete recorder" onClick={() => {
                    if (window.confirm(`Delete recorder "${r.name}" and its ${r.channel_count} channels?`)) void act(() => api('DELETE', `/recorders/${r.id}`), `Recorder "${r.name}" deleted`);
                  }}><Icon name="trash" size={16} /></button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <h3><Icon name="camera" /> Cameras <span className="count-chip">{shownCameras.length}</span></h3>
      <div className="card table-wrap">
        {loading ? <Skeleton rows={5} /> : (
          <table>
            <thead><tr><th>Name</th><th>Groups</th><th>Source</th><th>Method</th><th>Streams</th><th>Status</th><th>Enabled</th><th /></tr></thead>
            <tbody>
              {shownCameras.length === 0 && <tr><td colSpan={8} className="muted">No cameras{cameras.length ? ' match the filter' : ' yet'}.</td></tr>}
              {shownCameras.map((c) => (
                <tr key={c.id}>
                  <td><b>{c.name}</b>{!c.verified && <span className="tag warn">unverified</span>}</td>
                  <td>{groups.filter((g) => g.camera_ids.includes(c.id)).map((g) => <span className="tag tag-group" key={g.id}>{g.name}</span>)}
                    {!groups.some((g) => g.camera_ids.includes(c.id)) && <span className="muted">None</span>}</td>
                  <td>{c.recorder_id ? `${recorderName[c.recorder_id] || 'Recorder'}, ch ${c.channel_no}` : <span className="mono">{c.host || 'N/A'}</span>}</td>
                  <td><AdapterTag adapter={c.adapter} /></td>
                  <td>{c.streams.map((s) => `${s.label}: ${s.codec || '?'}${s.needs_transcode ? ' (transcode)' : ''}`).join(', ')}</td>
                  <td><StatusPill status={c.status} /></td>
                  <td>{admin
                    ? <label className="switch"><input type="checkbox" checked={c.enabled} onChange={(e) => void act(() => api('PATCH', `/cameras/${c.id}`, { enabled: e.target.checked }))} /><span /></label>
                    : (c.enabled ? 'Yes' : 'No')}</td>
                  <td className="actions"><button className="icon-btn" title="View live" disabled={!c.enabled} onClick={() => onView(c.id)}><Icon name="eye" size={16} /></button>{admin && <><button className="icon-btn" title={c.recorder_id ? 'Rename camera' : 'Edit camera'} onClick={() => (c.recorder_id
                    ? renameChannel(c) : setEditing({ kind: 'camera', id: c.id, name: c.name, site_id: c.site_id, host: c.host, port: c.port, adapter: c.adapter }))}><Icon name="edit" size={16} /></button>{!c.recorder_id && <button className="icon-btn danger" title="Delete camera" onClick={() => {
                    if (window.confirm(`Delete camera "${c.name}"?`)) void act(() => api('DELETE', `/cameras/${c.id}`), `Camera "${c.name}" deleted`);
                  }}><Icon name="trash" size={16} /></button>}</>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      </>)}
    </div>
  );
}

const REC_SKIP: Record<string, string> = {
  NOT_RECORDER_CHANNEL: 'not an NVR / DVR channel', CAMERA_DISABLED: 'disabled', NO_PULLABLE_STREAM: 'without a pullable stream', IN_OTHER_GROUP: 'recorded by another group',
};

const newId = () => (typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `g${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`);

/** Device Groups tab: named sets of cameras. A group can hold any cameras, including recorder channels. */
function DeviceGroups({ groups, cameras, recorderName, loading, manage, admin, onChanged, onFail, onViewGroup }: {
  groups: DeviceGroup[]; cameras: Camera[]; recorderName: Record<string, string>; loading: boolean; manage: boolean; admin: boolean;
  onChanged: () => void; onFail: (message: string) => void; onViewGroup: (groupId: string) => void;
}) {
  const [editing, setEditing] = useState<DeviceGroup | 'new' | null>(null);
  const [recording, setRecording] = useState<Record<string, GroupRecording | null>>({});   // recording settings by group id
  const [storages, setStorages] = useState<StorageProfile[]>([]);
  const [recLoading, setRecLoading] = useState(admin);   // recording settings still on their way from the server
  const [saving, setSaving] = useState(false);
  const byId = Object.fromEntries(cameras.map((c) => [c.id, c]));

  // Recording settings live on the server (administrators only); the groups themselves stay in the saved layout.
  useEffect(() => {
    if (!admin) return;
    // Only the first load holds the dialog back; reloads after a save run in the background so an open form keeps its edits.
    Promise.all([api<RecordingGroupRow[]>('GET', '/recording/groups'), api<StorageProfile[]>('GET', '/recording/storage')])
      .then(([rows, profiles]) => { setRecording(Object.fromEntries(rows.map((r) => [r.group_id, r.recording]))); setStorages(profiles); })
      .catch(() => { /* the groups still work without recording information */ })
      .finally(() => setRecLoading(false));
  }, [admin, groups]);

  /** `settings`: undefined = leave the group's recording alone, null = stop recording it, else save these settings. */
  async function persist(next: DeviceGroup[], done: string, recordingOf?: { id: string; settings: RecordingSettings | null }) {
    setSaving(true);
    try {
      await saveLayout({ groups: next });   // first: the server reads the group's cameras from the saved layout
      if (admin && recordingOf) {
        if (recordingOf.settings) await api('PUT', `/recording/groups/${recordingOf.id}`, recordingOf.settings);
        else if (recording[recordingOf.id]) await api('DELETE', `/recording/groups/${recordingOf.id}`);
      }
      onFail(''); setEditing(null); onChanged(); toast('ok', done);
    } catch (e) { onFail((e as Error).message); onChanged(); }
    finally { setSaving(false); }
  }

  return (
    <>
      <div className="toolbar">
        <span className="muted">{groups.length ? `${groups.length} group${groups.length === 1 ? '' : 's'}` : 'No groups yet'}</span>
        <span className="spacer" />
        {manage && <button className="primary" onClick={() => setEditing('new')}><Icon name="plus" size={15} /> New group</button>}
      </div>

      {loading ? <div className="card"><Skeleton rows={3} /></div> : groups.length === 0 ? (
        <div className="card empty"><Icon name="folder" size={34} /><h3>No device groups yet</h3>
          <p className="muted">A group collects cameras, for example one floor or one building, so you can watch them together in Live View.</p>
          {manage ? <button className="primary" onClick={() => setEditing('new')}><Icon name="plus" size={16} /> Create the first group</button>
            : <p className="muted small">Groups are created by operators and administrators.</p>}
        </div>
      ) : (
        <div className="group-cards">
          {groups.map((g) => {
            const members = g.camera_ids.map((id) => byId[id]).filter((c): c is Camera => !!c);
            const n: Record<string, number> = { online: 0, degraded: 0, offline: 0, unknown: 0 };
            for (const c of members) n[c.enabled && c.status in n ? c.status : 'unknown']! += 1;
            return (
              <div className="card group-card" key={g.id}>
                <div className="group-card-head">
                  <span className="stat-icon"><Icon name="folder" size={18} /></span>
                  <div className="group-card-title"><b title={g.name}>{g.name}</b><small className="muted">{members.length} device{members.length === 1 ? '' : 's'}</small></div>
                </div>
                {g.description && <p className="muted small">{g.description}</p>}
                {recording[g.id]?.enabled && (
                  <p className="small ok" title="NVR / DVR cameras of this group are recorded automatically">
                    <Icon name="camera" size={13} /> Recording {recording[g.id]!.recorded_cameras} camera{recording[g.id]!.recorded_cameras === 1 ? '' : 's'}
                    {' '}to {storages.find((x) => x.id === recording[g.id]!.storage_profile_id)?.name || 'storage'}
                    {recording[g.id]!.retention_days ? `, kept ${recording[g.id]!.retention_days} days` : ', kept until deleted'}
                  </p>
                )}
                <div className="health-bar" title={`${n.online} online, ${n.degraded} unstable, ${n.offline} offline`}>
                  {members.length > 0 && ['online', 'degraded', 'offline', 'unknown'].map((st) => n[st]! > 0 && <span key={st} className={`seg seg-${st}`} style={{ flexGrow: n[st] }} />)}
                </div>
                <div className="group-members">
                  {members.slice(0, 4).map((c) => <span className="tag" key={c.id}>{c.name}</span>)}
                  {members.length > 4 && <span className="muted small">+{members.length - 4} more</span>}
                  {members.length === 0 && <span className="muted small">No devices in this group.</span>}
                </div>
                <div className="group-card-foot">
                  <span className={n.offline ? 'bad small' : n.degraded ? 'warn-text small' : 'ok small'}>{n.online}/{members.length} online</span>
                  <span className="spacer" />
                  <button className="icon-btn" title="View in Live View" disabled={members.length === 0} onClick={() => onViewGroup(g.id)}><Icon name="eye" size={16} /></button>
                  {manage && <>
                    <button className="icon-btn" title="Edit group" onClick={() => setEditing(g)}><Icon name="edit" size={16} /></button>
                    <button className="icon-btn danger" title="Delete group" onClick={() => {
                      if (window.confirm(`Delete the group "${g.name}"? The devices in it are not deleted.`)) void persist(groups.filter((x) => x.id !== g.id), `Group "${g.name}" deleted`, { id: g.id, settings: null });
                    }}><Icon name="trash" size={16} /></button>
                  </>}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {editing && manage && recLoading && (
        // The form reads the recording settings once when it opens, so it waits until they have loaded.
        <div className="overlay" onMouseDown={() => setEditing(null)}>
          <div className="modal group-loading" onMouseDown={(e) => e.stopPropagation()}>
            <Spinner size={22} /><span className="muted">Loading group settings…</span>
          </div>
        </div>
      )}
      {editing && manage && !recLoading && (
        <GroupEditor group={editing === 'new' ? null : editing} cameras={cameras} recorderName={recorderName} groups={groups}
          recording={editing === 'new' ? null : recording[editing.id] ?? null} storages={admin ? storages : null} saving={saving}
          onClose={() => setEditing(null)}
          onSave={(g, settings) => void persist(editing === 'new' ? [...groups, g] : groups.map((x) => (x.id === g.id ? g : x)),
            editing === 'new' ? `Group "${g.name}" created` : `Group "${g.name}" updated`, settings === undefined ? undefined : { id: g.id, settings })} />
      )}
    </>
  );
}

/** Create / edit dialog: a name, a description and the cameras that belong to the group. */
function GroupEditor({ group, cameras, groups, recorderName, recording, storages, saving, onClose, onSave }: {
  group: DeviceGroup | null; cameras: Camera[]; groups: DeviceGroup[]; recorderName: Record<string, string>;
  recording: GroupRecording | null; storages: StorageProfile[] | null;   // storages is null when the user may not set up recording
  saving: boolean;
  onClose: () => void; onSave: (g: DeviceGroup, recording?: RecordingSettings | null) => void;
}) {
  const [name, setName] = useState(group?.name || '');
  const [description, setDescription] = useState(group?.description || '');
  const [picked, setPicked] = useState<Set<string>>(new Set(group?.camera_ids || []));
  const [search, setSearch] = useState('');
  const [recOn, setRecOn] = useState(!!recording?.enabled);
  const [storageId, setStorageId] = useState(recording?.storage_profile_id || storages?.[0]?.id || '');
  const [stream, setStream] = useState<'main' | 'sub'>(recording?.stream || 'main');
  const [days, setDays] = useState(String(recording?.retention_days ?? 30));
  const [backupId, setBackupId] = useState(recording?.backup_storage_profile_id || '');
  const [format, setFormat] = useState<'mp4' | 'ts'>(recording?.record_format || 'mp4');
  const [minutes, setMinutes] = useState(recording?.segment_minutes ? String(recording.segment_minutes) : '');
  const [speed, setSpeed] = useState<1 | 2 | 4 | 8>(recording?.timelapse_speed || 1);
  const storageLabel = (x: StorageProfile) => `${x.name} (${x.kind === 'local' ? 'server' : 'cloud'})`;
  const needle = search.trim().toLowerCase();
  // Only cameras that are in no other group can be picked; the cameras already in this group stay listed so they can be removed.
  const taken = new Set(groups.filter((g) => g.id !== group?.id).flatMap((g) => g.camera_ids));
  const available = cameras.filter((c) => !taken.has(c.id) || group?.camera_ids.includes(c.id));
  const shown = available.filter((c) => !needle || c.name.toLowerCase().includes(needle) || c.host.toLowerCase().includes(needle));
  const duplicate = groups.some((g) => g.id !== group?.id && g.name.trim().toLowerCase() === name.trim().toLowerCase());

  function toggle(ids: string[], on: boolean) {
    const next = new Set(picked);
    for (const id of ids) { if (on) next.add(id); else next.delete(id); }
    setPicked(next);
  }
  const allShown = shown.length > 0 && shown.every((c) => picked.has(c.id));

  return (
    <div className="overlay" onMouseDown={onClose}>
      <form className="modal modal-wide group-form" onMouseDown={(e) => e.stopPropagation()} onSubmit={(e) => {
        e.preventDefault();
        const saved = { id: group?.id || newId(), name: name.trim(), description: description.trim(), camera_ids: cameras.filter((c) => picked.has(c.id)).map((c) => c.id) };
        const settings: RecordingSettings = { storage_profile_id: storageId, enabled: recOn, stream, retention_days: Math.max(0, Math.min(3650, Math.floor(Number(days) || 0))),
          backup_storage_profile_id: backupId && backupId !== storageId ? backupId : null, segment_minutes: minutes ? Number(minutes) : null,
          record_format: format, timelapse_speed: speed };
        // Only administrators see the recording section; for everyone else the group's recording is left as it is.
        onSave(saved, storages === null ? undefined : recOn || recording ? settings : null);
      }}>
        <div className="modal-head">
          <Icon name="folder" /><h2>{group ? 'Edit device group' : 'New device group'}</h2>
          <button type="button" className="icon-btn" onClick={onClose} title="Close"><Icon name="x" /></button>
        </div>
        <div className="modal-body">
          <section className="form-section">
            <SectionHead icon="folder" title="Details" desc="A name the operators will recognise." />
            <div className="form-grid">
              <label>Group name
                <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} autoFocus placeholder="Ground floor" />
                {duplicate && <span className="hint bad">A group with this name already exists.</span>}
              </label>
              <label>Description (optional)
                <input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={160} placeholder="Entrances and reception" />
              </label>
            </div>
          </section>
          {storages !== null && (
            <section className="form-section">
            <SectionHead icon="play" title="Recording" desc="Where recordings are stored and how long they are kept." />
            <div className="section-body">
              <label className="inline"><input type="checkbox" checked={recOn} disabled={storages.length === 0} onChange={(e) => setRecOn(e.target.checked)} />
                Record the NVR / DVR cameras of this group automatically</label>
              {storages.length === 0 && <p className="hint">Add a storage first: Settings &gt; Recording storage.</p>}
              {recOn && storages.length > 0 && (
                <div className="form-grid rec-grid">
                  <label>Store recordings in
                    <select value={storageId} onChange={(e) => setStorageId(e.target.value)} required>
                      {storages.map((x) => <option key={x.id} value={x.id}>{storageLabel(x)}</option>)}
                    </select>
                  </label>
                  <label>Also copy to
                    <select value={backupId === storageId ? '' : backupId} onChange={(e) => setBackupId(e.target.value)}>
                      <option value="">No copy</option>
                      {storages.filter((x) => x.id !== storageId).map((x) => <option key={x.id} value={x.id}>{storageLabel(x)}</option>)}
                    </select>
                  </label>
                  <label>Stream
                    <select value={stream} onChange={(e) => setStream(e.target.value as 'main' | 'sub')}>
                      <option value="main">Main (full quality)</option><option value="sub">Sub (smaller files)</option>
                    </select>
                  </label>
                  <label>Keep for (days)
                    <input type="number" min={0} max={3650} value={days} onChange={(e) => setDays(e.target.value)} />
                    <span className="hint" title="0 keeps recordings until they are deleted by hand.">0 = until deleted by hand</span>
                  </label>
                  <label>File format
                    <select value={format} onChange={(e) => setFormat(e.target.value as 'mp4' | 'ts')}>
                      <option value="mp4">MP4</option><option value="ts">TS (MPEG-TS)</option>
                    </select>
                  </label>
                  <label>File length
                    <select value={minutes} onChange={(e) => setMinutes(e.target.value)}>
                      <option value="">Server default</option>
                      {[5, 10, 15, 20, 30, 60].map((m) => <option key={m} value={m}>{m} minutes</option>)}
                    </select>
                  </label>
                  <label>Save as
                    <select value={speed} onChange={(e) => setSpeed(Number(e.target.value) as 1 | 2 | 4 | 8)}>
                      <option value={1}>Real time</option>
                      {[2, 4, 8].map((x) => <option key={x} value={x}>Time-lapse {x}x</option>)}
                    </select>
                    {speed > 1 && <span className="hint" title="Every finished file is sped up on the server (no sound). Uses extra CPU; without FFmpeg files are kept in real time.">Sped up, no sound</span>}
                  </label>
                </div>
              )}
              {recOn && recording && Object.keys(recording.not_recorded).length > 0 && (
                <p className="hint">Not recorded: {Object.entries(recording.not_recorded).map(([why, n]) => `${n} ${REC_SKIP[why] || why}`).join(', ')}.</p>
              )}
            </div>
            </section>
          )}
          <section className="form-section">
          <SectionHead icon="camera" title="Devices" desc="Pick the cameras that belong to this group." />
          <div className="picker">
            <div className="picker-bar">
              <div className="input-icon"><Icon name="search" size={16} /><input placeholder="Search devices" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
              <span className="spacer" />
              <label className="inline"><input type="checkbox" checked={allShown} disabled={shown.length === 0} onChange={(e) => toggle(shown.map((c) => c.id), e.target.checked)} /> Select all shown</label>
            </div>
            <div className="picker-list">
              {shown.length === 0 && <p className="muted">{!cameras.length ? 'No cameras have been added yet.' : !available.length ? 'All cameras are already in other groups.' : 'No device matches the search.'}</p>}
              {shown.map((c) => (
                <label className="inline pick-row" key={c.id}>
                  <input type="checkbox" checked={picked.has(c.id)} onChange={(e) => toggle([c.id], e.target.checked)} />
                  <span className="pick-name"><b>{c.name}</b><small className="muted">{c.recorder_id ? `${recorderName[c.recorder_id] || 'Recorder'}, ch ${c.channel_no}` : c.host || 'N/A'}</small></span>
                  <StatusPill status={c.enabled ? c.status : 'unknown'} />
                </label>
              ))}
            </div>
            <small className="muted">{picked.size} device{picked.size === 1 ? '' : 's'} selected</small>
          </div>
          </section>
        </div>
        <div className="modal-foot">
          <button type="button" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={saving || !name.trim() || duplicate || (recOn && !storageId)}>
            {saving && <Spinner size={14} />}{saving ? 'Saving…' : group ? 'Save group' : 'Create group'}</button>
        </div>
      </form>
    </div>
  );
}
