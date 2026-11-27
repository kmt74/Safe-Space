import { useEffect, useRef, useState } from 'react';
import { decisionPresets } from './moderation';
import { useDialog } from './useDialog';

export function DirectHideDialog({
  comment,
  loadPolicy,
  onHide,
  onClose,
}: {
  comment: Record<string, any>;
  loadPolicy: () => Promise<any>;
  onHide: (reason: string) => Promise<void>;
  onClose: () => void;
}) {
  const panel = useRef<HTMLFormElement>(null);
  const [policy, setPolicy] = useState<any>(null);
  const [preset, setPreset] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useDialog(true, panel, onClose, busy);
  useEffect(() => {
    let alive = true;
    loadPolicy()
      .then((value) => {
        if (alive) setPolicy(value);
      })
      .catch(() => {
        if (alive) setError('Không tải được mẫu quy tắc. Bạn vẫn có thể tự nhập lý do.');
      });
    return () => {
      alive = false;
    };
  }, []);
  const options = decisionPresets(
    policy?.clauses ?? [],
    comment.text,
    false,
    policy?.version,
  ).filter((item) => item.action === 'HIDE');
  return (
    <div className="threads-modal-overlay" onClick={() => !busy && onClose()}>
      <form
        className="threads-card-panel spam-form direct-hide-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="direct-hide-title"
        ref={panel}
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
        onSubmit={async (event) => {
          event.preventDefault();
          if (busy || reason.trim().length < 5 || reason.trim().length > 2000) return;
          setBusy(true);
          setError('');
          try {
            await onHide(reason.trim());
          } catch (failure) {
            setError((failure as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <h2 id="direct-hide-title">Ẩn nội dung</h2>
        <p className="direct-hide-source">{comment.text}</p>
        <label>
          Mẫu lý do
          <select
            aria-label="Mẫu lý do ẩn"
            value={preset}
            disabled={busy}
            onChange={(event) => {
              setPreset(event.target.value);
              setReason(options.find((item) => item.id === event.target.value)?.reason ?? '');
            }}
          >
            <option value="">Tự viết lý do</option>
            {options.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Lý do gửi cho người dùng
          <textarea
            aria-label="Lý do gửi cho người dùng"
            required
            minLength={5}
            maxLength={2000}
            value={reason}
            disabled={busy}
            onChange={(event) => setReason(event.target.value)}
          />
        </label>
        <p>Tác giả sẽ nhận được lý do và có thể khiếu nại từ trang cá nhân.</p>
        {error && (
          <p role="alert" className="threads-error-banner">
            {error}
          </p>
        )}
        <div className="direct-hide-actions">
          <button
            type="button"
            className="threads-secondary-pill"
            disabled={busy}
            onClick={onClose}
          >
            Hủy
          </button>
          <button
            className="threads-primary-pill"
            disabled={busy || reason.trim().length < 5 || reason.trim().length > 2000}
          >
            {busy ? 'Đang ẩn…' : 'Xác nhận ẩn'}
          </button>
        </div>
      </form>
    </div>
  );
}
