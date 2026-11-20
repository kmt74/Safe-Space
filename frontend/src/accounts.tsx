import { useState } from 'react';
import { ArrowUpRight } from 'lucide-react';
import { BrandMark } from './brand';

type Item = Record<string, any>;
type Call = (path: string, method?: string, body?: unknown) => Promise<any>;
export function AuthScreen({
  call,
  health,
  onLogin,
}: {
  call: Call;
  health: Item;
  onLogin: (user: Item) => void;
}) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  function switchMode(next: 'login' | 'register') {
    setMode(next);
    setError('');
    setPassword('');
    setConfirm('');
  }
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError('');
    if (mode === 'register' && password !== confirm) {
      setError('Hai mật khẩu không khớp.');
      return;
    }
    setBusy(true);
    try {
      const result = await call('/auth/' + mode, 'POST', {
        email,
        password,
        ...(mode === 'register' ? { name } : {}),
      });
      setPassword('');
      setConfirm('');
      onLogin(result);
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
            <BrandMark size={44} />
          </div>
          <h1 className="threads-brand-title">thraeds</h1>
          <span className="threads-brand-subtitle">A little more thoughtful</span>
        </div>
        <div className="threads-auth-box">
          <h2 className="threads-auth-heading">
            {mode === 'register' ? 'Tạo tài khoản' : 'Chào mừng trở lại'}
          </h2>
          <p className="threads-auth-desc">
            {mode === 'register'
              ? 'Tạo tài khoản để tham gia cộng đồng ngay.'
              : 'Đăng nhập để tham gia cộng đồng của bạn.'}
          </p>
          {error && (
            <div className="threads-auth-error" role="alert">
              {error}
            </div>
          )}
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
            <label className="threads-input-label">
              Mật khẩu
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
            {mode === 'register' && (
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
              <span>
                {busy ? 'Đang xử lý…' : mode === 'register' ? 'Tạo tài khoản' : 'Đăng nhập'}
              </span>
              <ArrowUpRight size={17} />
            </button>
          </form>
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
