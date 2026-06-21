import { useEffect, useState, useCallback } from 'react';
import {
  IconGrid, IconCalendar, IconActivity, IconCamera, IconPlay, IconDownload,
  IconBack, IconChevL, IconChevR, IconFilm, IconDatabase, IconClock,
  IconRefresh, IconHardDrive, IconShield,
} from './icons';

interface Clip {
  filename: string;
  path: string;
  date: string;
  camera_name: string;
  recorded_at: string;
  recorded_at_et: string;
  file_size: number;
  event_type?: string;
  is_real_clip: boolean;
  is_favorite: boolean;
  thumbnail_url?: string;
}

interface DayResponse {
  clips: Clip[];
  current_date: string;
  total_clips: number;
  available_dates: string[];
  has_next_day: boolean;
  has_prev_day: boolean;
  next_date?: string;
  prev_date?: string;
}

interface ArchiveStats {
  total_clips: number;
  real_clips: number;
  total_size_gb: number;
  date_range: { earliest: string | null; latest: string | null };
  cameras: { name: string; clip_count: number; total_size_mb: number }[];
}

interface CalDay { date: string; clip_count: number; camera_count: number; has_clips: boolean; }
interface CalResponse { year: number; month: number; days: Record<string, CalDay>; }

type View = 'gallery' | 'calendar' | 'logs';

const PER_PAGE = 24;
const fmtBytes = (b: number) => (b / 1048576).toFixed(1) + ' MB';
const niceDate = (d: string) =>
  d ? new Date(d + 'T00:00:00').toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }) : '';

function evtClass(e?: string) {
  if (!e) return '';
  const s = e.toLowerCase();
  if (s.includes('motion')) return 'motion';
  if (s.includes('door') || s.includes('bell')) return 'doorbell';
  return '';
}

export default function App() {
  const [view, setView] = useState<View>('gallery');
  const [day, setDay] = useState<DayResponse | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Clip | null>(null);
  const [stats, setStats] = useState<ArchiveStats | null>(null);
  const [authOk, setAuthOk] = useState<boolean | null>(null);

  // ---- data loaders ----
  const loadDay = useCallback((date?: string, p = 1) => {
    setLoading(true); setError(null);
    const params = new URLSearchParams({ page: String(p), per_page: String(PER_PAGE) });
    if (date) params.append('date', date);
    fetch(`/api/clips/by-day?${params}`)
      .then(r => r.json())
      .then((d: DayResponse) => { setDay(d); setPage(p); setLoading(false); })
      .catch(() => { setError('Could not reach the clip vault.'); setLoading(false); });
  }, []);

  useEffect(() => { loadDay(undefined, 1); }, [loadDay]);
  useEffect(() => {
    fetch('/api/archive-stats').then(r => r.json()).then(setStats).catch(() => {});
    fetch('/api/auth/status').then(r => r.json()).then(d => setAuthOk(!!d.authenticated)).catch(() => setAuthOk(null));
  }, []);

  const toggleFav = async (clip: Clip, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const r = await fetch(`/api/clips/${clip.filename}/favorite`, { method: 'POST' });
      if (!r.ok) return;
      const res = await r.json();
      setDay(prev => prev ? { ...prev, clips: prev.clips.map(c => c.filename === clip.filename ? { ...c, is_favorite: res.is_favorite } : c) } : prev);
      if (selected?.filename === clip.filename) setSelected({ ...selected, is_favorite: res.is_favorite });
    } catch { /* noop */ }
  };

  const download = (clip: Clip) => {
    const a = document.createElement('a');
    a.href = `/clips/${clip.date}/${clip.filename}/download`;
    a.download = clip.filename; document.body.appendChild(a); a.click(); a.remove();
  };

  const totalPages = day ? Math.max(1, Math.ceil(day.total_clips / PER_PAGE)) : 1;

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <img src="/shield.svg" className="brand-logo" alt="" />
            <div>
              <div className="brand-name">Simpli<b>Bak</b></div>
              <div className="brand-sub">SimpliSafe clip vault</div>
            </div>
          </div>
          <div className="live-chip">
            <span className={'live-dot ' + (authOk === false ? 'off' : authOk === null ? 'warn' : '')} />
            {authOk === false ? 'Auth needed' : authOk === null ? 'Checking' : 'Capturing'}
          </div>
          <div className="spacer" />
          <nav className="tabs">
            <button className={'tab' + (view === 'gallery' ? ' active' : '')} onClick={() => { setView('gallery'); setSelected(null); }}><IconGrid /> Clips</button>
            <button className={'tab' + (view === 'calendar' ? ' active' : '')} onClick={() => { setView('calendar'); setSelected(null); }}><IconCalendar /> Calendar</button>
            <button className={'tab' + (view === 'logs' ? ' active' : '')} onClick={() => { setView('logs'); setSelected(null); }}><IconActivity /> Activity</button>
          </nav>
        </div>
      </header>

      <main className="shell">
        <StatsStrip stats={stats} dayCount={day?.available_dates.length ?? 0} />

        {selected ? (
          <Player clip={selected} onBack={() => setSelected(null)} onFav={toggleFav} onDownload={download} />
        ) : view === 'gallery' ? (
          <Gallery
            day={day} loading={loading} error={error} page={page} totalPages={totalPages}
            onOpen={setSelected} onFav={toggleFav} onReload={loadDay}
          />
        ) : view === 'calendar' ? (
          <CalendarView onPick={(d) => { setView('gallery'); loadDay(d, 1); }} />
        ) : (
          <Logs />
        )}
      </main>
    </>
  );
}

/* ---------------- Stats strip ---------------- */
function StatsStrip({ stats, dayCount }: { stats: ArchiveStats | null; dayCount: number }) {
  const cams = stats?.cameras.length ?? 0;
  return (
    <div className="stats-strip">
      <div className="stat" style={{ ['--glow' as string]: 'rgba(34,211,238,0.13)' }}>
        <IconFilm className="stat-ico" />
        <div className="stat-label">Clips archived</div>
        <div className="stat-value">{stats ? stats.total_clips.toLocaleString() : '—'}</div>
        <div className="stat-meta">{dayCount} days on record</div>
      </div>
      <div className="stat" style={{ ['--glow' as string]: 'rgba(99,102,241,0.16)' }}>
        <IconHardDrive className="stat-ico" />
        <div className="stat-label">Storage used</div>
        <div className="stat-value">{stats ? stats.total_size_gb : '—'}<small>GB</small></div>
        <div className="stat-meta">never auto-deleted</div>
      </div>
      <div className="stat" style={{ ['--glow' as string]: 'rgba(52,211,153,0.13)' }}>
        <IconCamera className="stat-ico" />
        <div className="stat-label">Cameras</div>
        <div className="stat-value">{cams || '—'}</div>
        <div className="stat-meta">{stats?.cameras.map(c => c.name).slice(0, 2).join(', ') || 'syncing'}</div>
      </div>
      <div className="stat" style={{ ['--glow' as string]: 'rgba(251,191,36,0.13)' }}>
        <IconDatabase className="stat-ico" />
        <div className="stat-label">Latest capture</div>
        <div className="stat-value" style={{ fontSize: 19, marginTop: 10 }}>
          {stats?.date_range.latest ? new Date(stats.date_range.latest).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : '—'}
        </div>
        <div className="stat-meta">{stats?.date_range.latest ? new Date(stats.date_range.latest).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }) : ''}</div>
      </div>
    </div>
  );
}

/* ---------------- Gallery ---------------- */
function Gallery({ day, loading, error, page, totalPages, onOpen, onFav, onReload }: {
  day: DayResponse | null; loading: boolean; error: string | null;
  page: number; totalPages: number;
  onOpen: (c: Clip) => void; onFav: (c: Clip, e: React.MouseEvent) => void;
  onReload: (date?: string, p?: number) => void;
}) {
  if (error) return <div className="errbox"><IconShield /><h3>{error}</h3><button className="btn btn-primary" onClick={() => onReload(undefined, 1)} style={{ marginTop: 16 }}><IconRefresh /> Retry</button></div>;
  if (loading && !day) return <SkeletonGrid />;
  if (!day || day.clips.length === 0) return (
    <div className="empty"><IconFilm /><h3>No clips yet</h3><p>Once SimpliSafe captures motion, clips land here automatically.</p></div>
  );

  return (
    <>
      <div className="toolbar">
        <button className="btn" disabled={!day.has_prev_day} onClick={() => day.prev_date && onReload(day.prev_date, 1)}><IconChevL /> Earlier day</button>
        <div className="date-field">
          <label>Jump to</label>
          <input type="date" value={day.current_date} max={day.available_dates[0]} min={day.available_dates[day.available_dates.length - 1]}
            onChange={(e) => e.target.value && onReload(e.target.value, 1)} />
        </div>
        <button className="btn" disabled={!day.has_next_day} onClick={() => day.next_date && onReload(day.next_date, 1)}>Later day <IconChevR /></button>
        <div style={{ flex: 1 }} />
        <button className="btn btn-ghost" onClick={() => onReload(day.available_dates[0], 1)}><IconRefresh /> Latest</button>
      </div>

      <div className="day-head">
        <span className="day-title">{niceDate(day.current_date)}</span>
        <span className="day-count">{day.total_clips} clip{day.total_clips !== 1 ? 's' : ''}</span>
      </div>

      <div className="grid">
        {day.clips.map(clip => (
          <article key={clip.filename} className="card" onClick={() => onOpen(clip)}>
            <div className="card-thumb">
              {clip.thumbnail_url
                ? <img src={clip.thumbnail_url} alt="" loading="lazy" />
                : <div className="card-thumb-empty"><IconFilm /></div>}
              <div className="cam-tag"><IconCamera /> {clip.camera_name}</div>
              {clip.file_size > 0 && <div className="size-tag">{fmtBytes(clip.file_size)}</div>}
              <button className={'fav-btn' + (clip.is_favorite ? ' on' : '')} onClick={(e) => onFav(clip, e)} title="Favorite">
                {clip.is_favorite ? '★' : '☆'}
              </button>
              <div className="card-play"><span><IconPlay /></span></div>
            </div>
            <div className="card-body">
              <div className="card-time">{clip.recorded_at_et || 'Unknown time'}</div>
              <div className="card-row">
                <span className="card-fn mono">{clip.filename}</span>
                {clip.event_type && <span className={'evt ' + evtClass(clip.event_type)}>{clip.event_type.replace(/_/g, ' ')}</span>}
              </div>
            </div>
          </article>
        ))}
      </div>

      {totalPages > 1 && (
        <div className="pager">
          <button className="btn" disabled={page <= 1} onClick={() => onReload(day.current_date, page - 1)}><IconChevL /> Prev</button>
          <span className="pager-info">Page {page} of {totalPages}</span>
          <button className="btn" disabled={page >= totalPages} onClick={() => onReload(day.current_date, page + 1)}>Next <IconChevR /></button>
        </div>
      )}
    </>
  );
}

function SkeletonGrid() {
  return <div className="grid">{Array.from({ length: 12 }).map((_, i) => <div key={i} className="skel" />)}</div>;
}

/* ---------------- Player ---------------- */
function Player({ clip, onBack, onFav, onDownload }: {
  clip: Clip; onBack: () => void; onFav: (c: Clip, e: React.MouseEvent) => void; onDownload: (c: Clip) => void;
}) {
  return (
    <div className="player-wrap">
      <button className="player-back" onClick={onBack}><IconBack /> Back to clips</button>
      <div className="player-card">
        <video controls autoPlay playsInline preload="metadata" src={clip.path} />
        <div className="player-meta">
          <div>
            <div className="player-title">{clip.camera_name}</div>
            <div className="player-sub">
              <span><IconClock /> {clip.recorded_at_et}</span>
              {clip.file_size > 0 && <span><IconHardDrive /> {fmtBytes(clip.file_size)}</span>}
              {clip.event_type && <span><IconActivity /> {clip.event_type.replace(/_/g, ' ')}</span>}
            </div>
          </div>
          <div className="player-actions">
            <button className={'btn' + (clip.is_favorite ? ' btn-primary' : '')} onClick={(e) => onFav(clip, e)}>
              {clip.is_favorite ? '★ Favorited' : '☆ Favorite'}
            </button>
            <button className="btn btn-primary" onClick={() => onDownload(clip)}><IconDownload /> Download</button>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ---------------- Calendar heatmap ---------------- */
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
function CalendarView({ onPick }: { onPick: (d: string) => void }) {
  const now = new Date();
  const [y, setY] = useState(now.getFullYear());
  const [m, setM] = useState(now.getMonth() + 1);
  const [data, setData] = useState<CalResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    fetch(`/api/calendar/${y}/${m}`).then(r => r.json()).then((d: CalResponse) => { setData(d); setLoading(false); }).catch(() => setLoading(false));
  }, [y, m]);

  const first = new Date(y, m - 1, 1).getDay();
  const days = new Date(y, m, 0).getDate();
  const maxClips = data ? Math.max(1, ...Object.values(data.days).map(d => d.clip_count)) : 1;

  const cells: (number | null)[] = [...Array(first).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)];

  const prev = () => { if (m === 1) { setM(12); setY(y - 1); } else setM(m - 1); };
  const next = () => { if (m === 12) { setM(1); setY(y + 1); } else setM(m + 1); };

  return (
    <div className="cal-wrap">
      <div className="cal-head">
        <div className="cal-month">{new Date(y, m - 1).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })}</div>
        <div className="cal-nav">
          <button className="btn" onClick={prev}><IconChevL /></button>
          <button className="btn" onClick={next}><IconChevR /></button>
        </div>
      </div>
      <div className="cal-grid">
        {DOW.map(d => <div key={d} className="cal-dow">{d}</div>)}
        {cells.map((d, i) => {
          if (d === null) return <div key={'e' + i} className="cal-cell empty" />;
          const ds = `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
          const info = data?.days[ds];
          const cnt = info?.clip_count ?? 0;
          const intensity = cnt ? 0.12 + 0.55 * (cnt / maxClips) : 0;
          return (
            <div key={ds} className={'cal-cell' + (cnt ? ' has' : '')}
              style={cnt ? { borderColor: `rgba(34,211,238,${0.25 + intensity * 0.5})`, background: `rgba(34,211,238,${intensity})` } : {}}
              onClick={() => cnt && onPick(ds)}>
              <div className="cal-daynum">{d}</div>
              {cnt > 0 && <div className="cal-clips">{cnt}</div>}
            </div>
          );
        })}
      </div>
      {loading && <div className="loading" style={{ padding: 24 }}><div className="spinner" /></div>}
    </div>
  );
}

/* ---------------- Activity / Logs ---------------- */
function Logs() {
  const [lines, setLines] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    fetch('/api/logs').then(r => r.json()).then((d) => {
      const raw = Array.isArray(d) ? d : (d.logs ?? d.lines ?? []);
      setLines(Array.isArray(raw) ? raw.map(String) : String(raw).split('\n'));
      setLoading(false);
    }).catch(() => { setLines(['Could not load activity log.']); setLoading(false); });
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);

  return (
    <div className="logs-card">
      <div className="logs-head"><IconActivity style={{ width: 15, height: 15 }} /> Capture activity <span style={{ flex: 1 }} />
        <button className="btn btn-ghost" onClick={load}><IconRefresh /> Refresh</button>
      </div>
      <div className="logs-body">
        {loading && lines.length === 0 ? <div className="spinner" /> :
          lines.slice(-400).map((l, i) => {
            const low = l.toLowerCase();
            const cls = low.includes('error') || low.includes('fail') ? ' err' : (low.includes('download') && low.includes('success')) || low.includes('saved') ? ' ok' : '';
            return <div key={i} className={'log-line' + cls}>{l}</div>;
          })}
      </div>
    </div>
  );
}
