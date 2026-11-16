import { useEffect, useState } from 'react';
import { ShieldCheck, ArrowUpRight } from 'lucide-react';

type Item = Record<string, any>;
type Call = (path: string, method?: string, body?: unknown) => Promise<any>;
export type AccountLink = { kind: 'verify' | 'reset'; token: string } | null;

export function readAccountLink(): AccountLink {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const verify = params.get('verify-email');
  const reset = params.get('reset-password');
  if (verify) return { kind: 'verify', token: verify };
  if (reset) return { kind: 'reset', token: reset };
  return null;
}

export function AuthScreen({
  call,
  health,
  onLogin,
  link,
  onLinkFinished,
  notice = '',
}: {
  call: Call;
  health: Item;
  onLogin: (user: Item) => void;
  link: AccountLink;
  onLinkFinished: () => void;
  notice?: string;
}) {
  const [mode, setMode] = useState(
    link?.kind === 'verify' ? 'verify' : link?.kind === 'reset' ? 'reset' : 'login',
  );
  const [token, setToken] = useState(link?.token || '');
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState(notice);
  useEffect(() => {
    if (!link) return;
    setToken(link.token);
    setMode(link.kind === 'verify' ? 'verify' : 'reset');
    setError('');
    setMessage('');
    setPassword('');
    setConfirm('');
  }, [link]);
  const titles: Record<string, string> = {
    login: 'Chào mừng trở lại',
    register: 'Tạo tài khoản',
    forgot: 'Quên mật khẩu',
    resend: 'Gửi lại email xác minh',
    verify: 'Xác minh email',
    reset: 'Đặt lại mật khẩu',
    sent: 'Kiểm tra hộp thư',
  };
  const buttons: Record<string, string> = {
    login: 'Đăng nhập',
    register: 'Tạo tài khoản',
    forgot: 'Gửi liên kết khôi phục',
    resend: 'Gửi email xác minh',
    verify: 'Xác minh email',
    reset: 'Lưu mật khẩu mới',
  };
  function switchMode(next: string) {
    setMode(next);
    setError('');
    setMessage('');
    setPassword('');
    setConfirm('');
  }
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError('');
    setMessage('');
    if (['register', 'reset'].includes(mode) && password !== confirm) {
      setError('Hai mật khẩu không khớp.');
      return;
    }
    setBusy(true);
    try {
      if (mode === 'login' || mode === 'register') {
        const result = await call('/auth/' + mode, 'POST', {
          email,
          password,
          ...(mode === 'register' ? { name } : {}),
        });
        setPassword('');
        setConfirm('');
        if (result.verification_required) {
          setMessage(result.message);
          setMode('sent');
        } else onLogin(result);
      } else if (mode === 'forgot' || mode === 'resend') {
        const result = await call(
          '/auth/' + (mode === 'forgot' ? 'forgot-password' : 'resend-verification'),
          'POST',
          { email },
        );
        setMessage(result.message);
        setMode('sent');
      } else {
        const result = await call(
          '/auth/' + (mode === 'verify' ? 'verify-email' : 'reset-password'),
          'POST',
          { token, ...(mode === 'reset' ? { new_password: password } : {}) },
        );
        setPassword('');
        setConfirm('');
        setToken('');
        setMode('login');
        setMessage(result.message);
        onLinkFinished();
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="threads-auth-shell">
      <div className="threads-auth-card">
        <div className="threads-auth-brand">
          <div className="threads-logo-icon">
            <ShieldCheck size={36} strokeWidth={2.4} />
          </div>
          <h1 className="threads-brand-title">SafeSpace</h1>
          <span className="threads-brand-subtitle">A little more thoughtful</span>
        </div>
        <div className="threads-auth-box">
          <h2 className="threads-auth-heading">{titles[mode]}</h2>
          <p className="threads-auth-desc">
            {mode === 'register'
              ? health.email_verification_required
                ? 'Xác minh địa chỉ email để bắt đầu tham gia cộng đồng.'
                : 'Tham gia những cuộc thảo luận có ý nghĩa và tôn trọng.'
              : mode === 'verify'
                ? 'Nhấn nút bên dưới để xác nhận địa chỉ email của bạn.'
                : mode === 'reset'
                  ? 'Chọn mật khẩu mới. Các thiết bị đang đăng nhập sẽ được đăng xuất.'
                  : mode === 'forgot' || mode === 'resend'
                    ? 'Nhập địa chỉ email của bạn để nhận hướng dẫn.'
                    : mode === 'sent'
                      ? 'Nếu không nhận được email, kiểm tra thư rác hoặc thử gửi lại sau một phút. Nếu đã có tài khoản, bạn có thể đăng nhập hoặc khôi phục mật khẩu.'
                      : 'Đăng nhập để tham gia cộng đồng của bạn.'}
          </p>
          {message && (
            <div className="account-notice" role="status">
              {message}
            </div>
          )}
          {error && (
            <div className="threads-auth-error" role="alert">
              {error}
            </div>
          )}
          {mode !== 'sent' && (
            <form className="threads-auth-form" onSubmit={submit}>
              {mode === 'register' && (
                <label className="threads-input-label">
                  Họ và tên
                  <input
                    className="threads-text-input"
                    autoComplete="name"
                    required
                    minLength={2}
                    maxLength={80}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </label>
              )}
              {!['verify', 'reset'].includes(mode) && (
                <label className="threads-input-label">
                  Email
                  <input
                    className="threads-text-input"
                    type="email"
                    autoComplete="email"
                    required
                    maxLength={180}
                    placeholder="you@example.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </label>
              )}
              {['login', 'register', 'reset'].includes(mode) && (
                <label className="threads-input-label">
                  {mode === 'reset' ? 'Mật khẩu mới' : 'Mật khẩu'}
                  <input
                    className="threads-text-input"
                    type="password"
                    required
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    minLength={mode === 'login' ? 1 : 10}
                    maxLength={128}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </label>
              )}
              {['register', 'reset'].includes(mode) && (
                <label className="threads-input-label">
                  Nhập lại mật khẩu
                  <input
                    className="threads-text-input"
                    type="password"
                    required
                    autoComplete="new-password"
                    minLength={10}
                    maxLength={128}
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                  />
                </label>
              )}
              <button className="threads-primary-pill wide-pill" disabled={busy}>
                <span>{busy ? 'Đang xử lý…' : buttons[mode]}</span>
                <ArrowUpRight size={17} />
              </button>
            </form>
          )}
          <div className="account-auth-links">
            {mode !== 'login' && (
              <button
                type="button"
                disabled={busy}
                className="threads-switch-auth-btn"
                onClick={() => switchMode('login')}
              >
                Quay lại đăng nhập
              </button>
            )}
            {mode === 'login' && health.registration_enabled !== false && (
              <button
                type="button"
                disabled={busy}
                className="threads-switch-auth-btn"
                onClick={() => switchMode('register')}
              >
                Chưa có tài khoản? Đăng ký
              </button>
            )}
            {mode === 'login' && health.registration_enabled === false && (
              <p>Đăng ký công khai hiện đang tắt</p>
            )}
            {health.account_email_enabled !== false ? (
              <>
                {mode !== 'forgot' && (
                  <button
                    type="button"
                    disabled={busy}
                    className="threads-switch-auth-btn"
                    onClick={() => switchMode('forgot')}
                  >
                    Quên mật khẩu?
                  </button>
                )}
                {mode !== 'resend' && (
                  <button
                    type="button"
                    disabled={busy}
                    className="threads-switch-auth-btn"
                    onClick={() => switchMode('resend')}
                  >
                    Gửi lại email xác minh
                  </button>
                )}
              </>
            ) : (
              <p>
                Khôi phục qua email hiện chưa khả dụng. Vui lòng liên hệ quản trị viên nếu cần hỗ
                trợ.
              </p>
            )}
          </div>
          {health.ml_mode === 'demo' && mode === 'login' && (
            <div className="threads-demo-login-box">
              <span className="demo-tag">Bản chạy thử local</span>
              <p>AI đang ở chế độ demo. Chọn nhanh tài khoản để đăng nhập thử nghiệm:</p>
              <div className="threads-demo-roles">
                {['author', 'moderator', 'admin'].map((role) => (
                  <button
                    key={role}
                    type="button"
                    className="threads-role-chip"
                    onClick={() => {
                      setEmail(role + '@safespace.local');
                      setPassword('LocalDemo-ChangeMe42!');
                    }}
                  >
                    {role}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function AccountSettings({
  call,
  user,
  onSignedOut,
}: {
  call: Call;
  user: Item;
  onSignedOut: (message: string) => void;
}) {
  const [sessions, setSessions] = useState<Item[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  useEffect(() => {
    let alive = true;
    call('/auth/sessions')
      .then((result) => {
        if (alive) setSessions(result);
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
  }, [call]);
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="account-settings">
      <h1>Tài khoản và bảo mật</h1>
      <p>
        {user.email} · {user.email_verified === false ? 'Chưa xác minh email' : 'Email đã xác minh'}
      </p>
      {error && (
        <div className="threads-auth-error" role="alert">
          {error}
        </div>
      )}
      {message && (
        <div className="account-notice" role="status">
          {message}
        </div>
      )}
      <section className="account-section">
        <h2>Đổi mật khẩu</h2>
        <p>Thay đổi mật khẩu sẽ đăng xuất tất cả thiết bị, bao gồm thiết bị hiện tại.</p>
        <form
          className="threads-auth-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (password !== confirm) {
              setError('Hai mật khẩu mới không khớp.');
              return;
            }
            void run(async () => {
              const result = await call('/auth/change-password', 'POST', {
                current_password: current,
                new_password: password,
              });
              setCurrent('');
              setPassword('');
              setConfirm('');
              onSignedOut(result.message);
            });
          }}
        >
          <label className="threads-input-label">
            Mật khẩu hiện tại
            <input
              type="password"
              className="threads-text-input"
              required
              maxLength={128}
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </label>
          <label className="threads-input-label">
            Mật khẩu mới
            <input
              type="password"
              className="threads-text-input"
              required
              minLength={10}
              maxLength={128}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <label className="threads-input-label">
            Nhập lại mật khẩu mới
            <input
              type="password"
              className="threads-text-input"
              required
              minLength={10}
              maxLength={128}
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          </label>
          <button className="threads-primary-pill" disabled={busy}>
            Đổi mật khẩu
          </button>
        </form>
      </section>
      <section className="account-section" aria-label="Phiên đăng nhập">
        <h2>Thiết bị đang đăng nhập</h2>
        <p>Tối đa 50 phiên gần đây còn hiệu lực được hiển thị.</p>
        {loading && <p role="status">Đang tải thiết bị…</p>}
        {!loading && !sessions.length && <p>Không có phiên đăng nhập để hiển thị.</p>}
        {sessions.map((session) => (
          <div className="account-session" key={session.id}>
            <div>
              <strong>{session.current ? 'Thiết bị hiện tại' : 'Thiết bị khác'}</strong>
              <p className="account-device">{session.device}</p>
              <small>
                Đăng nhập: {new Date(session.created * 1000).toLocaleString('vi-VN')} · Hết hạn:{' '}
                {new Date(session.expires * 1000).toLocaleString('vi-VN')}
              </small>
            </div>
            <button
              className="threads-secondary-pill"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  const result = await call(
                    '/auth/sessions/' + encodeURIComponent(session.id) + '/revoke',
                    'POST',
                  );
                  if (result.current_revoked) onSignedOut(result.message);
                  else {
                    setMessage(result.message);
                    setSessions(await call('/auth/sessions'));
                  }
                })
              }
            >
              Đăng xuất thiết bị
            </button>
          </div>
        ))}
        <div className="account-session-actions">
          <button
            className="threads-secondary-pill"
            disabled={busy || loading}
            onClick={() =>
              void run(async () => {
                const result = await call('/auth/sessions/revoke-others', 'POST');
                setMessage(result.message);
                setSessions(await call('/auth/sessions'));
              })
            }
          >
            Đăng xuất thiết bị khác
          </button>
          <button
            className="threads-secondary-pill"
            disabled={busy || loading}
            onClick={() =>
              void run(async () => {
                const result = await call('/auth/sessions/revoke-all', 'POST');
                onSignedOut(result.message);
              })
            }
          >
            Đăng xuất tất cả thiết bị
          </button>
        </div>
      </section>
    </div>
  );
}
