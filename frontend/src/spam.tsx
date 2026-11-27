import React, { useEffect, useId, useRef, useState } from 'react';
import { RotateCw, X } from 'lucide-react';

type Item = Record<string, any>;
type Call = (path: string, method?: string, body?: unknown) => Promise<any>;

function SpamDialog({
  children,
  busy,
  onClose,
  title = 'Kiểm duyệt spam',
}: {
  children: React.ReactNode;
  busy: boolean;
  onClose: () => void;
  title?: string;
}) {
  const panel = useRef<HTMLElement>(null);
  const latest = useRef({ busy, onClose });
  latest.current = { busy, onClose };
  const titleId = useId();
  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    panel.current?.focus();
    function keydown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        if (!latest.current.busy) latest.current.onClose();
      }
      if (event.key === 'Tab') {
        const items = Array.from(
          panel.current?.querySelectorAll<HTMLElement>(
            'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]',
          ) || [],
        ).filter((item) => item.tabIndex >= 0 && item.getClientRects().length);
        const first = items[0];
        const last = items.at(-1);
        if (!first) {
          event.preventDefault();
          return;
        }
        if (
          event.shiftKey &&
          (document.activeElement === first || document.activeElement === panel.current)
        ) {
          event.preventDefault();
          last?.focus();
        } else if (
          !event.shiftKey &&
          (document.activeElement === last || document.activeElement === panel.current)
        ) {
          event.preventDefault();
          first.focus();
        }
      }
    }
    document.addEventListener('keydown', keydown, true);
    return () => {
      document.removeEventListener('keydown', keydown, true);
      document.body.style.overflow = overflow;
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, []);
  return (
    <div className="threads-modal-overlay spam-overlay" onClick={() => !busy && onClose()}>
      <section
        className="spam-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={panel}
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
      >
        <header className="spam-dialog-header">
          <h2 id={titleId}>{title}</h2>
          <button
            className="icon-btn"
            aria-label={'Đóng ' + title.toLowerCase()}
            disabled={busy}
            onClick={onClose}
          >
            <X size={20} />
          </button>
        </header>
        <div className="spam-dialog-content">{children}</div>
      </section>
    </div>
  );
}

const when = (value: number) => new Date(value * 1000).toLocaleString('vi-VN');
const contentStatus: Record<string, string> = {
  PUBLISHED: 'Đã đăng',
  HELD: 'Chờ kiểm duyệt',
  UNDER_REVIEW: 'Đang xem xét',
  NEEDS_MORE_REVIEW: 'Cần xem xét thêm',
  UNANALYZED: 'Chờ kiểm tra',
  PENDING_ANALYSIS: 'Đang phân tích',
  SPAM_HELD: 'Chờ phân tích lại',
  APPEALED: 'Đang khiếu nại',
  HIDDEN: 'Đã ẩn',
  DELETED: 'Đã xóa',
};
const actionNames: Record<string, string> = {
  DISMISS: 'Đóng cảnh báo: không phải spam',
  WARN: 'Cảnh cáo',
  BAN: 'Cấm đăng nội dung',
  LIFT: 'Gỡ cấm sớm',
  APPEAL_UPHELD: 'Giữ quyết định sau khiếu nại',
  APPEAL_OVERTURNED: 'Hủy quyết định sau khiếu nại',
  APPROVE: 'Duyệt đăng',
  HIDE: 'Ẩn nội dung',
  UPHELD: 'Giữ quyết định ẩn',
  OVERTURNED: 'Hủy quyết định ẩn',
  REQUEST_MORE_REVIEW: 'Cần xem xét thêm',
};
const reasons = [
  [
    'harassment',
    'Quấy rối hoặc công kích',
    'Sau khi xem nội dung và ngữ cảnh, moderator xác nhận hành vi quấy rối hoặc công kích người khác vi phạm quy tắc cộng đồng. Tài khoản bị hạn chế đăng bài và phản hồi trong thời hạn được thông báo. Bạn có thể gửi khiếu nại nếu quyết định chưa xét đúng ngữ cảnh.',
  ],
  [
    'threat',
    'Đe dọa hoặc cổ vũ bạo lực',
    'Moderator đã xem xét nội dung đe dọa hoặc cổ vũ bạo lực và quyết định hạn chế tài khoản theo quy tắc cộng đồng. Vui lòng dừng hành vi này. Bạn có thể gửi khiếu nại cùng ngữ cảnh bổ sung từ mục Hoạt động.',
  ],
  [
    'duplicate',
    'Gửi nội dung lặp',
    'Bạn đã gửi nhiều nội dung giống hoặc gần giống nhau trong thời gian ngắn. Hành vi này làm gián đoạn thảo luận và tạo nhiều lượt xử lý trùng. Vui lòng không gửi lại liên tục; hãy chờ nội dung trước được xử lý.',
  ],
  [
    'toxic',
    'Liên tục gửi nội dung vi phạm',
    'Sau khi kiểm tra các bình luận được liên kết và ngữ cảnh, moderator xác nhận bạn đã nhiều lần gửi nội dung công kích hoặc vi phạm quy tắc cộng đồng. Vui lòng dừng hành vi này và đọc lại quy tắc trước khi tiếp tục tham gia.',
  ],
  [
    'burst',
    'Gửi dồn gây gián đoạn',
    'Bạn đã gửi nhiều nội dung liên tiếp trong một khoảng thời gian ngắn, gây gián đoạn cuộc thảo luận. Vui lòng giãn thời gian gửi và gộp các ý liên quan vào một nội dung thay vì đăng dồn.',
  ],
  [
    'mistake',
    'Cảnh báo hoặc quyết định chưa chính xác',
    'Sau khi xem lại nội dung, ngữ cảnh và lịch sử xử lý, moderator nhận thấy bằng chứng chưa đủ để xác nhận hành vi spam hoặc duy trì hạn chế này. Cảnh báo hoặc quyết định liên quan được đóng hoặc hủy; nội dung được xem xét riêng theo quy tắc cộng đồng.',
  ],
];

function HistoryEntry({ item }: { item: Item }) {
  return (
    <article className="spam-history-entry">
      <strong>{actionNames[item.action] || item.action}</strong>
      <small>
        {when(item.created)} · {item.actor}
      </small>
      <p>{item.reason}</p>
      {item.expires && <p>Thời hạn ban đầu: {when(item.expires)}</p>}
      {item.ended_at && <p>Kết thúc sớm: {when(item.ended_at)}</p>}
      {item.overturned && <b>Đã hủy quyết định — không tính là vi phạm còn hiệu lực.</b>}
      {item.appeal && (
        <div className="spam-context">
          <strong>
            Khiếu nại:{' '}
            {item.appeal.outcome === 'UPHELD'
              ? 'Giữ quyết định'
              : item.appeal.outcome === 'OVERTURNED'
                ? 'Đã hủy quyết định'
                : 'Đang chờ xử lý'}
          </strong>
          <p>{item.appeal.reason}</p>
          {item.appeal.resolution_reason && <p>Phản hồi: {item.appeal.resolution_reason}</p>}
        </div>
      )}
    </article>
  );
}

function Paging({
  offset,
  more,
  busy,
  change,
}: {
  offset: number;
  more: boolean;
  busy: boolean;
  change: (value: number) => void;
}) {
  return (
    <div className="spam-toolbar">
      <button
        className="threads-secondary-pill"
        disabled={busy || offset === 0}
        onClick={() => change(Math.max(0, offset - 20))}
      >
        Trang trước
      </button>
      <span>Trang {offset / 20 + 1}</span>
      <button
        className="threads-secondary-pill"
        disabled={busy || !more}
        onClick={() => change(offset + 20)}
      >
        Trang sau
      </button>
    </div>
  );
}

export function RestrictionNotice({
  value,
  latest,
  onOpen,
}: {
  value?: Item;
  latest?: Item;
  onOpen: () => void;
}) {
  const recentNotice =
    latest &&
    latest.created > Date.now() / 1000 - 86400 &&
    ['WARN', 'LIFT', 'APPEAL_UPHELD', 'APPEAL_OVERTURNED'].includes(latest.action);
  if (!value?.banned && !recentNotice) return null;
  return (
    <div className="threads-error-banner spam-restriction" role="status">
      <div>
        <strong>
          {value?.banned
            ? 'Tạm ngưng đăng bài và phản hồi đến ' + when(value.until)
            : actionNames[latest!.action]}
        </strong>
        <p>{value?.banned ? value.reason : latest!.reason}</p>
        <button className="threads-subtle-link" onClick={onOpen}>
          Xem quyết định và khiếu nại
        </button>
      </div>
    </div>
  );
}

export function AccountHistory({
  call,
  onChange,
  version,
}: {
  call: Call;
  onChange: () => void;
  version?: number;
}) {
  const [data, setData] = useState<Item | null>(null);
  const [offset, setOffset] = useState(0);
  const [appealing, setAppealing] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    call('/account/moderation?offset=' + offset)
      .then((x) => {
        if (alive) setData(x);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [offset, version]);
  async function appeal(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await call('/account/moderation/' + appealing + '/appeal', 'POST', { reason });
      setAppealing('');
      setReason('');
      setData(await call('/account/moderation?offset=' + offset));
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="threads-card-panel spam-workspace">
      <h3>Lịch sử xử lý tài khoản</h3>
      <p>
        Cảnh cáo, thời hạn cấm và kết quả khiếu nại được lưu tại đây. Hết thời hạn cấm, bạn tự được
        đăng lại.
      </p>
      {error && <p role="alert">{error}</p>}
      {data?.actions.map((item: Item) => (
        <div key={item.id}>
          <HistoryEntry item={item} />
          {['BAN', 'WARN'].includes(item.action) && !item.overturned && !item.appeal && (
            <button
              className="threads-secondary-pill"
              disabled={busy}
              onClick={() => {
                setAppealing(item.id);
                setReason('');
              }}
            >
              Khiếu nại quyết định
            </button>
          )}
          {appealing === item.id && (
            <form onSubmit={appeal} className="spam-form">
              <label>
                Lý do khiếu nại
                <textarea
                  required
                  minLength={5}
                  maxLength={2000}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <button className="threads-primary-pill" disabled={busy || reason.trim().length < 5}>
                Gửi khiếu nại
              </button>
              <button
                type="button"
                className="threads-secondary-pill"
                disabled={busy}
                onClick={() => setAppealing('')}
              >
                Hủy
              </button>
            </form>
          )}
        </div>
      ))}
      {data && !data.actions.length && <p>Chưa có quyết định xử lý tài khoản.</p>}
      <Paging offset={offset} more={data?.actions.length === 20} busy={busy} change={setOffset} />
    </section>
  );
}

export function SpamWorkspace({
  call,
  initialUserId,
  initialAlertId,
  initialAction = 'WARN',
  onClose,
  onReview,
}: {
  call: Call;
  initialUserId?: string;
  initialAlertId?: string;
  initialAction?: 'WARN' | 'BAN';
  onClose?: () => void;
  onReview: (item: Item) => void;
}) {
  const [scope, setScope] = useState('OPEN');
  const [rows, setRows] = useState<Item[]>([]);
  const [offset, setOffset] = useState(0);
  const [profileOffset, setProfileOffset] = useState(0);
  const [userId, setUserId] = useState(initialUserId || '');
  const [alertId, setAlertId] = useState(initialAlertId || '');
  const [view, setView] = useState(initialAction === 'BAN' ? 'action' : 'evidence');
  const [profile, setProfile] = useState<Item | null>(null);
  const [alert, setAlert] = useState<Item | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [action, setAction] = useState<string>(initialAction);
  const [hours, setHours] = useState(1);
  const [reason, setReason] = useState('');
  const [preset, setPreset] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [revision, setRevision] = useState(0);
  const [appealId, setAppealId] = useState('');
  const [outcome, setOutcome] = useState('UPHELD');
  const [appealReason, setAppealReason] = useState('');
  const [parentTexts, setParentTexts] = useState<Record<string, string>>({});
  const tabsId = useId();
  useEffect(() => {
    if (initialUserId) return;
    let alive = true;
    setLoading(true);
    setError('');
    const path =
      scope === 'APPEALS'
        ? '/moderation/account-appeals?'
        : '/moderation/spam-alerts?status=' + scope + '&';
    call(path + 'offset=' + offset)
      .then((x) => {
        if (alive) setRows(x);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [scope, offset, revision]);
  useEffect(() => {
    if (!userId) {
      setProfile(null);
      setAlert(null);
      return;
    }
    let alive = true;
    setLoading(true);
    setProfile(null);
    setAlert(null);
    setError('');
    call('/moderation/users/' + userId + '?offset=' + profileOffset)
      .then(async (p) => {
        const id = alertId || p.active_alert_id;
        const a = id ? await call('/moderation/spam-alerts/' + id) : null;
        return [p, a];
      })
      .then(([p, a]) => {
        if (alive) {
          setProfile(p);
          setAlert(a);
        }
      })
      .catch((e) => {
        if (alive) setError(e.message);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [userId, alertId, profileOffset, revision]);
  useEffect(() => {
    setConfirmed(false);
  }, [action, hours, reason, userId, profile?.restriction.version, alert?.status]);
  useEffect(() => {
    const timer = setInterval(() => {
      if (!userId) setRevision((v) => v + 1);
    }, 15000);
    return () => clearInterval(timer);
  }, [userId]);
  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await work();
      setRevision((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function decide(event: React.FormEvent) {
    event.preventDefault();
    if (!profile || !confirmed) return;
    await run(async () => {
      await call('/moderation/users/' + userId + '/actions', 'POST', {
        action,
        reason,
        expected_version: profile.restriction.version,
        ...(action === 'BAN' ? { hours } : {}),
        ...(alert?.status === 'OPEN' && action !== 'LIFT' ? { alert_id: alert.id } : {}),
      });
      setReason('');
      setPreset('');
      setConfirmed(false);
      setAction('WARN');
    });
  }
  return (
    <section className="spam-workspace">
      {!userId && error && (
        <p className="threads-error-banner" role="alert">
          {error}
        </p>
      )}
      {!userId && loading && <p role="status">Đang tải hồ sơ…</p>}
      {!initialUserId && (
        <>
          <div className="spam-toolbar">
            {(
              [
                ['OPEN', 'Đang chờ'],
                ['CLOSED', 'Đã xử lý'],
                ['APPEALS', 'Khiếu nại tài khoản'],
              ] as const
            ).map(([key, name]) => (
              <button
                className="threads-secondary-pill"
                aria-pressed={scope === key}
                key={key}
                disabled={busy}
                onClick={() => {
                  setScope(key);
                  setOffset(0);
                }}
              >
                {name}
              </button>
            ))}
            <button
              className="threads-secondary-pill"
              disabled={busy || loading}
              onClick={() => setRevision((v) => v + 1)}
            >
              Làm mới
            </button>
          </div>
          <p className="threads-small-muted">
            Chỉ chặn đăng sau khi moderator xác nhận và áp dụng lệnh cấm.
          </p>
          {rows.map((row) => (
            <article className="spam-alert-row" key={row.id}>
              <div>
                <h3>{row.user_name}</h3>
                <p>{row.reason}</p>
                {scope !== 'APPEALS' ? (
                  <small>
                    {row.evidence_count} bằng chứng · {when(row.updated)}
                  </small>
                ) : (
                  <small>
                    Khiếu nại {actionNames[row.decision.action]} · {when(row.created)}
                  </small>
                )}
              </div>
              <button
                className="threads-secondary-pill"
                disabled={busy || loading}
                onClick={() => {
                  setUserId(row.user_id);
                  setAlertId(scope === 'APPEALS' ? row.decision.alert_id || '' : row.id);
                  setAppealId(scope === 'APPEALS' ? row.id : '');
                  setProfileOffset(0);
                  setReason('');
                  setPreset('');
                  setAppealReason('');
                  setView(scope === 'APPEALS' ? 'action' : 'evidence');
                  setAction('WARN');
                  setHours(1);
                }}
              >
                Xem hồ sơ
              </button>
            </article>
          ))}
          {!loading && !rows.length && <p>Không có mục trong danh sách này.</p>}
          <Paging
            offset={offset}
            more={rows.length === 20}
            busy={busy || loading}
            change={setOffset}
          />
        </>
      )}
      {userId && (
        <SpamDialog
          title={initialAction === 'BAN' ? 'Kiểm duyệt tài khoản' : 'Kiểm duyệt spam'}
          busy={busy}
          onClose={() => {
            setUserId('');
            setAlertId('');
            setAppealId('');
            onClose?.();
          }}
        >
          {error && (
            <p className="threads-error-banner" role="alert">
              {error}
            </p>
          )}
          {loading && <p role="status">Đang tải hồ sơ…</p>}
          {profile && (
            <>
              <section className="threads-card-panel spam-profile-summary">
                <div>
                  <h3>Hồ sơ: {profile.user.name}</h3>
                  <p>
                    {profile.restriction.banned
                      ? 'Đang cấm đăng đến ' + when(profile.restriction.until)
                      : 'Hiện được phép đăng nội dung'}
                  </p>
                  {profile.restriction.banned && (
                    <details>
                      <summary>Lý do lệnh cấm</summary>
                      <p>{profile.restriction.reason}</p>
                    </details>
                  )}
                </div>
                <button
                  className="icon-btn"
                  aria-label="Tải lại hồ sơ"
                  disabled={busy || loading}
                  onClick={() => setRevision((v) => v + 1)}
                >
                  <RotateCw size={17} />
                </button>
              </section>
              <div className="spam-tabs" role="tablist" aria-label="Hồ sơ kiểm duyệt spam">
                {[
                  ['evidence', 'Bằng chứng'],
                  ['action', 'Quyết định'],
                  ['history', 'Lịch sử'],
                ].map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    id={`${tabsId}-${key}-tab`}
                    aria-controls={`${tabsId}-${key}-panel`}
                    aria-selected={view === key}
                    tabIndex={view === key ? 0 : -1}
                    onKeyDown={(event) => {
                      const keys = ['evidence', 'action', 'history'];
                      const index = keys.indexOf(key);
                      const next =
                        event.key === 'ArrowRight'
                          ? (index + 1) % 3
                          : event.key === 'ArrowLeft'
                            ? (index + 2) % 3
                            : event.key === 'Home'
                              ? 0
                              : event.key === 'End'
                                ? 2
                                : -1;
                      if (next >= 0) {
                        event.preventDefault();
                        setView(keys[next]);
                        (event.currentTarget.parentElement?.children[next] as HTMLElement)?.focus();
                      }
                    }}
                    onClick={() => setView(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              {view === 'evidence' && !alert && (
                <p
                  className="threads-small-muted"
                  role="tabpanel"
                  id={`${tabsId}-evidence-panel`}
                  aria-labelledby={`${tabsId}-evidence-tab`}
                >
                  Tài khoản chưa có cảnh báo đang mở. Xem các quyết định trước tại tab Lịch sử.
                </p>
              )}
              {view === 'evidence' && alert && (
                <section
                  className="threads-card-panel"
                  role="tabpanel"
                  id={`${tabsId}-evidence-panel`}
                  aria-labelledby={`${tabsId}-evidence-tab`}
                >
                  <h3>{alert.reason}</h3>
                  <p className="threads-small-muted">
                    {alert.evidence_count} mẫu bằng chứng ·{' '}
                    {alert.status === 'OPEN' ? 'Chờ xác nhận' : 'Đã xử lý'}
                  </p>
                  {alert.evidence.map((e: Item) => (
                    <article className="spam-history-entry" key={e.comment.id}>
                      <small>
                        {when(e.comment.created)} · {e.comment.parent_id ? 'Phản hồi' : 'Bài viết'}{' '}
                        · {contentStatus[e.comment.status] || e.comment.status}
                      </small>
                      <p className="spam-evidence-text">{e.comment.text}</p>
                      {e.comment.parent_id && (
                        <button
                          className="threads-subtle-link"
                          disabled={busy}
                          onClick={() =>
                            void run(async () => {
                              const parent = await call(
                                '/moderation/comments/' + e.comment.parent_id,
                              );
                              setParentTexts((previous) => ({
                                ...previous,
                                [e.comment.id]: parent.text,
                              }));
                            })
                          }
                        >
                          Xem nội dung cha
                        </button>
                      )}
                      {parentTexts[e.comment.id] && (
                        <p className="spam-context">Nội dung cha: {parentTexts[e.comment.id]}</p>
                      )}
                      {(e.comment.case_id || e.comment.status === 'SPAM_HELD') &&
                        e.comment.status !== 'DELETED' && (
                          <button
                            className="threads-secondary-pill"
                            disabled={busy}
                            onClick={() =>
                              void run(async () => {
                                const c = await call(
                                  '/moderation/spam-alerts/' +
                                    alert.id +
                                    '/evidence/' +
                                    e.comment.id +
                                    '/review',
                                  'POST',
                                );
                                onReview(c);
                              })
                            }
                          >
                            Mở ca kiểm duyệt
                          </button>
                        )}
                    </article>
                  ))}
                </section>
              )}
              {view === 'action' && (
                <div
                  className="spam-tab-panel"
                  role="tabpanel"
                  id={`${tabsId}-action-panel`}
                  aria-labelledby={`${tabsId}-action-tab`}
                >
                  <form className="threads-card-panel spam-form" onSubmit={decide}>
                    <h3>Quyết định về tài khoản</h3>
                    <label>
                      Hình thức xử lý
                      <select
                        aria-label="Hình thức xử lý"
                        value={action}
                        onChange={(e) => setAction(e.target.value)}
                      >
                        <option value="WARN">Cảnh cáo</option>
                        <option value="BAN" disabled={profile.restriction.banned}>
                          Cấm đăng bài và phản hồi
                        </option>
                        <option value="DISMISS" disabled={alert?.status !== 'OPEN'}>
                          Không phải spam — đóng cảnh báo
                        </option>
                        <option value="LIFT" disabled={!profile.restriction.banned}>
                          Gỡ cấm sớm
                        </option>
                      </select>
                    </label>
                    {action === 'BAN' && (
                      <label>
                        Thời hạn cấm
                        <select
                          aria-label="Thời hạn cấm"
                          value={hours}
                          onChange={(e) => setHours(Number(e.target.value))}
                        >
                          {[1, 3, 6, 24].map((n) => (
                            <option key={n} value={n}>
                              {n} giờ
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    <label>
                      Mẫu lý do
                      <select
                        aria-label="Mẫu lý do"
                        value={preset}
                        onChange={(e) => {
                          setPreset(e.target.value);
                          setReason(reasons.find((r) => r[0] === e.target.value)?.[2] || '');
                        }}
                      >
                        <option value="">Tự viết lý do</option>
                        {reasons.map((r) => (
                          <option key={r[0]} value={r[0]}>
                            {r[1]}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Lý do gửi cho người dùng
                      <textarea
                        required
                        minLength={5}
                        maxLength={2000}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                      />
                    </label>
                    <label className="spam-confirm">
                      <input
                        type="checkbox"
                        checked={confirmed}
                        onChange={(e) => setConfirmed(e.target.checked)}
                      />
                      Tôi đã xem bằng chứng và lịch sử; xác nhận quyết định này.
                    </label>
                    <button
                      className="threads-primary-pill"
                      disabled={busy || !confirmed || reason.trim().length < 5}
                    >
                      Lưu quyết định tài khoản
                    </button>
                  </form>
                  {profile.pending_appeals.map((a: Item) => (
                    <form
                      className="threads-card-panel spam-form"
                      key={a.appeal.id}
                      onSubmit={(e) => {
                        e.preventDefault();
                        void run(async () => {
                          await call(
                            '/moderation/account-appeals/' + a.appeal.id + '/resolve',
                            'POST',
                            {
                              outcome,
                              reason: appealReason,
                              expected_version: profile.restriction.version,
                            },
                          );
                          setAppealReason('');
                          setAppealId('');
                        });
                      }}
                    >
                      <h3>Khiếu nại {appealId === a.appeal.id ? 'đang chọn' : ''}</h3>
                      <HistoryEntry item={a} />
                      <label>
                        Kết quả
                        <select
                          aria-label="Kết quả"
                          value={outcome}
                          onChange={(e) => setOutcome(e.target.value)}
                        >
                          <option value="UPHELD">Giữ quyết định</option>
                          <option value="OVERTURNED">Hủy quyết định</option>
                        </select>
                      </label>
                      <label>
                        Giải thích gửi cho người dùng
                        <textarea
                          required
                          minLength={5}
                          maxLength={2000}
                          value={appealReason}
                          onChange={(e) => setAppealReason(e.target.value)}
                        />
                      </label>
                      <button
                        className="threads-primary-pill"
                        disabled={busy || appealReason.trim().length < 5}
                      >
                        Lưu kết quả khiếu nại
                      </button>
                    </form>
                  ))}
                </div>
              )}
              {view === 'history' && (
                <div
                  className="spam-tab-panel"
                  role="tabpanel"
                  id={`${tabsId}-history-panel`}
                  aria-labelledby={`${tabsId}-history-tab`}
                >
                  <section className="threads-card-panel">
                    <h3>Lịch sử xử lý tài khoản · 20 mục/trang</h3>
                    {profile.actions.map((a: Item) => (
                      <HistoryEntry key={a.id} item={a} />
                    ))}
                    {!profile.actions.length && <p>Chưa có quyết định xử lý tài khoản.</p>}
                  </section>
                  <section className="threads-card-panel">
                    <h3>Lịch sử quyết định nội dung · 20 mục/trang</h3>
                    <p>
                      Các quyết định được hiển thị theo thời gian, gồm cả quyết định hủy sau khiếu
                      nại.
                    </p>
                    {profile.content_decisions.map((d: Item, i: number) => (
                      <article className="spam-history-entry" key={d.case_id + ':' + i}>
                        <strong>{actionNames[d.action] || d.action}</strong>
                        <small>{when(d.created)}</small>
                        <p>{d.comment.text}</p>
                        <p>{d.reason}</p>
                      </article>
                    ))}
                    {!profile.content_decisions.length && <p>Chưa có quyết định về nội dung.</p>}
                  </section>
                  <Paging
                    offset={profileOffset}
                    more={profile.actions.length === 20 || profile.content_decisions.length === 20}
                    busy={busy || loading}
                    change={setProfileOffset}
                  />
                </div>
              )}
            </>
          )}
        </SpamDialog>
      )}
    </section>
  );
}
