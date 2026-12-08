import { useEffect, useState } from 'react';
import type { ApiCall, Item } from './api';
import { accountAppealReason } from './moderation';
import type { ReactNode } from 'react';

const when = (value: number) => new Date(value * 1000).toLocaleString('vi-VN');

export function ReasonDetails({
  children,
  label = 'Lý do và chi tiết',
}: {
  children: ReactNode;
  label?: string;
}) {
  return (
    <details className="moderation-reason-details">
      <summary>{label}</summary>
      <div>{children}</div>
    </details>
  );
}

export function remainingTime(seconds: number) {
  const total = Math.max(0, Math.ceil(seconds));
  if (!total) return 'Đã hết hạn';
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  return [hours ? `${hours} giờ` : '', minutes ? `${minutes} phút` : '', `${total % 60} giây`]
    .filter(Boolean)
    .join(' ');
}

export function BannedAccounts({
  call,
  revision,
  onManage,
}: {
  call: ApiCall;
  revision: number;
  onManage: (id: string, lift: boolean) => void;
}) {
  const [data, setData] = useState<Item | null>(null);
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [clock, setClock] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setClock(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError('');
    call('/moderation/bans?offset=' + offset + '&q=' + encodeURIComponent(query))
      .then((value) => {
        if (!alive) return;
        if (offset && !value.items.length) {
          setOffset(Math.max(0, offset - 20));
          return;
        }
        setData({ ...value, received: Date.now() });
        setClock(Date.now());
      })
      .catch((failure) => {
        if (alive) {
          setError(failure.message);
          setData(null);
        }
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [offset, query, revision]);
  const now = data ? data.server_time + (clock - data.received) / 1000 : clock / 1000;
  const rows: Item[] = data?.items.filter((row: Item) => row.restriction.until > now) ?? [];
  return (
    <section className="banned-accounts" aria-label="Danh sách tài khoản đang bị cấm">
      <div className="spam-list-heading">
        <div>
          <h3>Tài khoản đang bị cấm đăng</h3>
          <p className="threads-small-muted">
            Chỉ hiển thị lệnh cấm còn hiệu lực, ưu tiên lệnh sắp hết hạn. Hết hạn tự khôi phục quyền
            đăng; bài viết được xét duyệt riêng.
          </p>
        </div>
        {data && (
          <span className="spam-count">
            {Math.max(0, data.total - (data.items.length - rows.length))} tài khoản
          </span>
        )}
      </div>
      <form
        className="spam-ban-search"
        onSubmit={(event) => {
          event.preventDefault();
          if (search.trim() === query) return;
          setData(null);
          setOffset(0);
          setQuery(search.trim());
        }}
      >
        <input
          aria-label="Tìm tài khoản bị cấm"
          placeholder="Tìm theo tên tài khoản…"
          maxLength={200}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <button className="threads-secondary-pill" disabled={loading}>
          Tìm
        </button>
      </form>
      {error && (
        <p className="threads-error-banner" role="alert">
          {error}
        </p>
      )}
      {loading && !data && <p role="status">Đang tải danh sách…</p>}
      {rows.map((row) => (
        <article key={row.restriction.action_id || row.user.id} className="spam-ban-card">
          <div className="spam-list-heading">
            <div>
              <h3>{row.user.name}</h3>
            </div>
            <span className="spam-ban-remaining">
              Còn {remainingTime(row.restriction.until - now)}
            </span>
          </div>
          <small>Hết hạn: {when(row.restriction.until)}</small>
          <ReasonDetails>
            <p className="spam-ban-reason">{row.restriction.reason}</p>
            <small>
              {row.created ? `Áp dụng ${when(row.created)} · ` : ''}
              {row.actor}
            </small>
          </ReasonDetails>
          <div className="spam-toolbar">
            <button className="threads-secondary-pill" onClick={() => onManage(row.user.id, false)}>
              Xem hồ sơ
            </button>
            <button
              className="threads-primary-pill"
              disabled={!row.can_manage}
              onClick={() => onManage(row.user.id, true)}
            >
              Gỡ cấm
            </button>
            {!row.can_manage && <small>Bạn không có quyền gỡ lệnh cấm này.</small>}
          </div>
        </article>
      ))}
      {data && !rows.length && !error && (
        <p>
          {query
            ? 'Không tìm thấy tài khoản bị cấm phù hợp.'
            : 'Không có tài khoản đang bị cấm đăng.'}
        </p>
      )}
      <div className="spam-toolbar">
        <button
          className="threads-secondary-pill"
          disabled={loading || offset === 0}
          onClick={() => {
            setData(null);
            setOffset(Math.max(0, offset - 20));
          }}
        >
          Trang trước
        </button>
        <span>Trang {offset / 20 + 1}</span>
        <button
          className="threads-secondary-pill"
          disabled={loading || !data || offset + 20 >= data.total}
          onClick={() => {
            setData(null);
            setOffset(offset + 20);
          }}
        >
          Trang sau
        </button>
      </div>
    </section>
  );
}

export function AccountAppealForm({
  item,
  busy,
  version,
  call,
  onSaved,
}: {
  item: Item;
  busy: boolean;
  version: number;
  call: ApiCall;
  onSaved: (work: () => Promise<void>) => Promise<void>;
}) {
  const [outcome, setOutcome] = useState('UPHELD');
  const [preset, setPreset] = useState('');
  const [reason, setReason] = useState('');
  return (
    <form
      className="threads-card-panel spam-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (busy || reason.trim().length < 5 || reason.trim().length > 2000) return;
        void onSaved(() =>
          call('/moderation/account-appeals/' + item.appeal.id + '/resolve', 'POST', {
            outcome,
            reason: reason.trim(),
            expected_version: version,
          }).then(() => undefined),
        );
      }}
    >
      <h3>Yêu cầu xem xét lại</h3>
      <p>
        <strong>
          Quyết định gốc: {item.action === 'BAN' ? 'Cấm đăng bài và phản hồi' : 'Cảnh cáo'}
        </strong>
      </p>
      <ReasonDetails label="Lý do quyết định gốc">
        <p className="spam-ban-reason">{item.reason}</p>
      </ReasonDetails>
      <p className="spam-context">Yêu cầu xem xét lại: {item.appeal.reason}</p>
      <label>
        Kết quả
        <select
          aria-label="Kết quả"
          value={outcome}
          disabled={busy}
          onChange={(event) => {
            setOutcome(event.target.value);
            setReason(preset ? accountAppealReason(event.target.value, item.action) : '');
          }}
        >
          <option value="UPHELD">Giữ quyết định</option>
          <option value="OVERTURNED">Hủy quyết định</option>
        </select>
      </label>
      <label>
        Mẫu phản hồi
        <select
          value={preset}
          disabled={busy}
          onChange={(event) => {
            setPreset(event.target.value);
            setReason(event.target.value ? accountAppealReason(outcome, item.action) : '');
          }}
        >
          <option value="">Tự viết lý do</option>
          <option value="outcome">
            {outcome === 'UPHELD'
              ? 'Đủ căn cứ giữ quyết định'
              : 'Chưa đủ căn cứ duy trì quyết định'}
          </option>
        </select>
      </label>
      <label>
        Giải thích gửi cho người dùng
        <textarea
          required
          minLength={5}
          maxLength={2000}
          disabled={busy}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </label>
      <p className="threads-small-muted">
        {reason.length}/2000 ký tự · Có thể sửa toàn bộ nội dung mẫu. Kết quả chỉ áp dụng cho quyết
        định đang được đề nghị xem xét lại.
      </p>
      <button
        className="threads-primary-pill"
        disabled={busy || reason.trim().length < 5 || reason.trim().length > 2000}
      >
        Lưu kết quả xem xét lại
      </button>
    </form>
  );
}
