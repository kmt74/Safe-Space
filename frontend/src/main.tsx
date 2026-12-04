import React, { useEffect, useState, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ShieldCheck,
  Home,
  Bookmark,
  UserRound,
  LayoutDashboard,
  MessageSquare,
  ClipboardList,
  BookOpen,
  History,
  Bell,
  LogOut,
  ArrowUpRight,
  Plus,
  Search,
  Check,
  X,
  RotateCcw,
  Flag,
  Send,
  Sparkles,
  ChevronRight,
  Activity,
  Menu,
  Heart,
  MessageCircle,
  Repeat2,
  Share2,
  MoreHorizontal,
  Trash2,
  ArrowLeft,
  Image as ImageIcon,
  Smile,
  Hash,
  SlidersHorizontal,
} from 'lucide-react';
import './style.css';
import { AuthScreen } from './accounts';
import { BrandMark } from './brand';
import { decisionPresets, type DecisionAction } from './moderation';
import { AccountHistory, RestrictionNotice, SpamWorkspace } from './spam';
import { useDialog } from './useDialog';
import { DirectHideDialog } from './directModeration';

type Item = Record<string, any>;
type PostModerationActions = {
  hide: (comment: Item) => void;
  account: (comment: Item) => void;
};

async function api(
  path: string,
  method = 'GET',
  body?: unknown,
  headers: Record<string, string> = {},
  signal?: AbortSignal,
) {
  const r = await fetch('/api' + path, {
    method,
    credentials: 'include',
    signal,
    headers: { 'Content-Type': 'application/json', ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const endpoint = '/api' + path.split('?')[0];
  const fallback = `API ${endpoint} trả về HTTP ${r.status}.`;
  const data = await r.json().catch(() => {
    throw new Error(r.ok ? `API ${endpoint} trả về dữ liệu không hợp lệ.` : fallback);
  });
  if (!r.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === 'string' ? detail : (JSON.stringify(detail) ?? fallback));
  }
  return data;
}

const labels = ['toxic', 'severe_toxic', 'obscene', 'threat', 'insult', 'identity_hate'];
const statusLabel: Record<string, string> = {
  PUBLISHED: 'Đã đăng',
  DELETED: 'Đã xóa',
  HELD: 'Tạm giữ',
  SPAM_HELD: 'Chờ xem xét spam',
  HIDDEN: 'Đã ẩn',
  UNANALYZED: 'Chờ phân tích',
  PENDING_ANALYSIS: 'Đang phân tích',
  UNDER_REVIEW: 'Đang xem xét',
  NEEDS_MORE_REVIEW: 'Cần xem xét thêm',
  APPEALED: 'Đang khiếu nại',
  OPEN: 'Chờ xử lý',
  CLOSED: 'Đã đóng',
};

const date = (v: number) =>
  new Date(v * 1000).toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });

function Badge({ value }: { value: string }) {
  return (
    <span className={'threads-badge ' + value.toLowerCase()}>{statusLabel[value] || value}</span>
  );
}

function Pager({
  page,
  count,
  size = 50,
  busy,
  change,
}: {
  page: number;
  count: number;
  size?: number;
  busy: boolean;
  change: (page: number) => void;
}) {
  return (
    <nav className="threads-pagination" aria-label="Phân trang">
      <button
        className="threads-secondary-pill"
        disabled={busy || page === 0}
        onClick={() => change(page - 1)}
      >
        Trang trước
      </button>
      <span>Trang {page + 1}</span>
      <button
        className="threads-secondary-pill"
        disabled={busy || count < size}
        onClick={() => change(page + 1)}
      >
        Trang sau
      </button>
    </nav>
  );
}

function ThreadCard({
  c,
  own = false,
  user,
  onReport,
  onAppeal,
  onToast,
  onPostChange,
  onOpen,
  moderation,
}: {
  c: Item;
  own?: boolean;
  user: Item | null;
  onReport?: (c: Item) => void;
  onAppeal?: (c: Item) => void;
  onToast?: (msg: string) => void;
  onPostChange?: (deleted?: Item) => void;
  onOpen?: (c: Item) => void;
  moderation?: PostModerationActions | null;
}) {
  const [reactions, setReactions] = useState(c);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuPanel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menuOpen) return;
    function outside(event: MouseEvent) {
      if (!menuPanel.current?.contains(event.target as Node)) setMenuOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        setMenuOpen(false);
        menuPanel.current?.querySelector<HTMLButtonElement>('button')?.focus();
      }
    }
    document.addEventListener('click', outside, true);
    document.addEventListener('keydown', escape, true);
    return () => {
      document.removeEventListener('click', outside, true);
      document.removeEventListener('keydown', escape, true);
    };
  }, [menuOpen]);
  const [pending, setPending] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [removed, setRemoved] = useState(false);
  useEffect(() => setReactions(c), [c]);
  async function react(kind: 'like' | 'save' | 'repost') {
    if (!user) {
      onToast?.('Vui lòng đăng nhập để thực hiện thao tác này.');
      return;
    }
    if (pending) return;
    const key = { like: 'liked_by_me', save: 'saved_by_me', repost: 'reposted_by_me' }[kind];
    const enabled = !reactions[key];
    setPending(kind);
    try {
      const result = await api('/comments/' + c.id + '/' + kind, enabled ? 'PUT' : 'DELETE');
      setReactions(result);
      onPostChange?.();
      if (kind === 'save') onToast?.(enabled ? 'Đã lưu bài viết.' : 'Đã bỏ lưu bài viết.');
      if (kind === 'repost') onToast?.(enabled ? 'Đã đăng lại bài viết.' : 'Đã hủy đăng lại.');
    } catch (error) {
      onToast?.((error as Error).message);
    } finally {
      setPending('');
      setMenuOpen(false);
    }
  }
  async function sharePost() {
    const link = new URL(window.location.origin);
    link.searchParams.set('post', c.id);
    try {
      await navigator.clipboard.writeText(link.toString());
      onToast?.('Đã sao chép liên kết bài viết.');
    } catch {
      onToast?.('Không thể sao chép liên kết. Vui lòng thử lại.');
    }
    setMenuOpen(false);
  }
  const interactive = c.status === 'PUBLISHED';
  const deleteLabel = c.parent_id ? 'Xóa bình luận' : 'Xóa bài viết';
  async function removeContent() {
    if (pending) return;
    setPending('delete');
    try {
      await api('/comments/' + c.id, 'DELETE');
      setRemoved(true);
      onToast?.(c.parent_id ? 'Đã xóa bình luận.' : 'Đã xóa bài viết.');
      onPostChange?.(c);
    } catch (e) {
      onToast?.((e as Error).message);
    } finally {
      setPending('');
    }
  }
  if (removed) return null;
  return (
    <article
      className={'threads-post-card' + (onOpen && interactive ? ' is-openable' : '')}
      data-post-id={c.id}
      onClick={(event) => {
        if (!onOpen || !interactive || confirmDelete || window.getSelection()?.toString()) return;
        if (
          (event.target as HTMLElement).closest('button, a, input, textarea, [role="alertdialog"]')
        )
          return;
        onOpen(c);
      }}
    >
      {c.reposted_by && (
        <div className="threads-repost-banner">
          <Repeat2 size={14} />
          <span>{c.reposted_by} đã đăng lại</span>
        </div>
      )}
      <div className="threads-post-aside">
        <div className="threads-avatar">{(c.author || 'U').slice(0, 1).toUpperCase()}</div>
      </div>
      <div className="threads-post-body">
        <div className="threads-post-header">
          <div className="threads-author-meta">
            <span className="threads-author-name">{c.author}</span>
            {c.parent_id && <span className="threads-post-time">Phản hồi</span>}
            <span className="threads-post-time">{date(c.created)}</span>
          </div>
          <div className="threads-header-right">
            {(own || !interactive) && <Badge value={c.status} />}
            <div className="threads-context-menu-wrapper" ref={menuPanel}>
              <button
                className="icon-btn threads-menu-trigger"
                aria-label="Tùy chọn"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen(!menuOpen)}
              >
                <MoreHorizontal size={20} />
              </button>
              {menuOpen && (
                <div className="threads-dropdown-box">
                  {interactive && (
                    <button
                      className="threads-dropdown-item"
                      onClick={() => void react('save')}
                      disabled={Boolean(pending)}
                    >
                      <Bookmark size={17} />
                      <span>{reactions.saved_by_me ? 'Bỏ lưu bài viết' : 'Lưu bài viết'}</span>
                    </button>
                  )}
                  <button className="threads-dropdown-item" onClick={() => void sharePost()}>
                    <Share2 size={17} />
                    <span>Sao chép liên kết</span>
                  </button>
                  {moderation && user?.id !== c.author_id && (
                    <>
                      {interactive && (
                        <button
                          className="threads-dropdown-item danger-item"
                          onClick={() => {
                            setMenuOpen(false);
                            moderation.hide(c);
                          }}
                        >
                          <ShieldCheck size={17} />
                          <span>Ẩn nội dung</span>
                        </button>
                      )}
                      <button
                        className="threads-dropdown-item danger-item"
                        onClick={() => {
                          setMenuOpen(false);
                          moderation.account(c);
                        }}
                      >
                        <UserRound size={17} />
                        <span>Cấm tài khoản</span>
                      </button>
                    </>
                  )}
                  {onReport && !own && user && c.author_id !== user.id && (
                    <button
                      className="threads-dropdown-item danger-item"
                      onClick={() => {
                        setMenuOpen(false);
                        onReport?.(c);
                      }}
                    >
                      <Flag size={17} />
                      <span>Báo cáo bài viết</span>
                    </button>
                  )}
                  {own && c.status === 'HIDDEN' && (
                    <button
                      className="threads-dropdown-item"
                      onClick={() => {
                        setMenuOpen(false);
                        onAppeal?.(c);
                      }}
                    >
                      <RotateCcw size={17} />
                      <span>Khiếu nại quyết định</span>
                    </button>
                  )}
                  {user?.id === c.author_id && (
                    <button
                      className="threads-dropdown-item danger-item"
                      disabled={Boolean(pending)}
                      onClick={() => {
                        setMenuOpen(false);
                        setConfirmDelete(true);
                      }}
                    >
                      <Trash2 size={17} />
                      <span>{deleteLabel}</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
        <p className="threads-post-content">{c.text}</p>
        <div className="threads-post-actions">
          <button
            className={'threads-action-btn ' + (reactions.liked_by_me ? 'is-liked' : '')}
            aria-label={reactions.liked_by_me ? 'Bỏ thích' : 'Thích'}
            aria-pressed={Boolean(reactions.liked_by_me)}
            disabled={!interactive || Boolean(pending)}
            onClick={() => void react('like')}
          >
            <Heart size={21} fill={reactions.liked_by_me ? 'currentColor' : 'none'} />
            <span className="threads-action-count">{reactions.likes_count || 0}</span>
          </button>
          {onOpen && (
            <button
              className="threads-action-btn"
              aria-label="Xem bài viết"
              disabled={!interactive || Boolean(pending)}
              onClick={() => onOpen(c)}
            >
              <MessageCircle size={21} />
              <span className="threads-action-count">{reactions.replies_count || 0}</span>
            </button>
          )}
          <button
            className={'threads-action-btn ' + (reactions.reposted_by_me ? 'is-reposted' : '')}
            aria-label={reactions.reposted_by_me ? 'Hủy đăng lại' : 'Đăng lại'}
            aria-pressed={Boolean(reactions.reposted_by_me)}
            disabled={!interactive || Boolean(pending)}
            onClick={() => void react('repost')}
          >
            <Repeat2 size={22} />
            <span className="threads-action-count">{reactions.reposts_count || 0}</span>
          </button>
          <button
            className="threads-action-btn"
            aria-label="Chia sẻ"
            disabled={!interactive}
            onClick={() => void sharePost()}
          >
            <Send size={20} />
          </button>
          <button
            className={
              'threads-action-btn threads-save-action ' + (reactions.saved_by_me ? 'is-saved' : '')
            }
            aria-label={reactions.saved_by_me ? 'Bỏ lưu bài viết' : 'Lưu bài viết'}
            aria-pressed={Boolean(reactions.saved_by_me)}
            disabled={!interactive || Boolean(pending)}
            onClick={() => void react('save')}
          >
            <Bookmark size={21} fill={reactions.saved_by_me ? 'currentColor' : 'none'} />
          </button>
          {own && c.status === 'HIDDEN' && (
            <button className="threads-subtle-link appeal-link" onClick={() => onAppeal?.(c)}>
              <RotateCcw size={13} />
              <span>Khiếu nại</span>
            </button>
          )}
        </div>
        {own && c.decisions?.length > 0 && (
          <div className="threads-decision-note">
            <strong>Quyết định gần nhất</strong>
            <p>
              {c.decisions.at(-1).action} · {c.decisions.at(-1).reason}
            </p>
          </div>
        )}
      </div>
      {confirmDelete && (
        <div className="threads-delete-confirm" role="alertdialog" aria-label={deleteLabel}>
          <strong>{deleteLabel} này?</strong>
          <p>
            Nội dung và luồng phản hồi bên dưới sẽ ngừng hiển thị. Bạn không thể hoàn tác thao tác
            này.
          </p>
          <div>
            <button
              className="threads-secondary-pill"
              disabled={Boolean(pending)}
              onClick={() => setConfirmDelete(false)}
            >
              Hủy
            </button>
            <button
              className="threads-delete-button"
              disabled={Boolean(pending)}
              onClick={() => void removeContent()}
            >
              {pending === 'delete' ? 'Đang xóa…' : 'Xác nhận xóa'}
            </button>
          </div>
        </div>
      )}
    </article>
  );
}

function Conversation({
  initial,
  user,
  onClose,
  onChange,
  onToast,
  onNavigate,
  moderation,
}: {
  initial: Item;
  user: Item | null;
  onClose: () => void;
  onChange: (deleted?: Item) => void;
  onToast: (message: string) => void;
  onNavigate: (comment: Item, replace?: boolean) => void;
  moderation?: PostModerationActions | null;
}) {
  const focus = initial.id;
  const [page, setPage] = useState(0);
  const [conversation, setConversation] = useState<Item | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [revision, setRevision] = useState(0);
  const requestKey = useRef<{ signature: string; key: string } | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const panel = useRef<HTMLElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const drafts = useRef<Record<string, string>>({});
  useEffect(() => {
    const previousFocus = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    panel.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus();
    };
  }, []);
  useEffect(() => {
    setPage(0);
    setText(drafts.current[focus] || '');
    scroll.current?.scrollTo({ top: 0 });
  }, [focus]);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    api('/comments/conversation/' + focus + '?offset=' + page * 50)
      .then((data) => {
        if (active) setConversation(data);
      })
      .catch((e) => {
        if (active) {
          setConversation(null);
          setError(e.message);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [focus, page, revision]);
  useEffect(() => {
    function closeWithEscape(event: KeyboardEvent) {
      if (
        event.key === 'Escape' &&
        panel.current?.querySelector('.threads-menu-trigger[aria-expanded="true"]')
      )
        return;
      if (event.key === 'Escape' && !sending) onClose();
      if (event.key === 'Tab' && panel.current) {
        const controls = Array.from(
          panel.current.querySelectorAll<HTMLElement>(
            'button:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]',
          ),
        ).filter((el) => el.getClientRects().length);
        const first = controls[0],
          last = controls.at(-1);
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
    window.addEventListener('keydown', closeWithEscape);
    return () => window.removeEventListener('keydown', closeWithEscape);
  }, [onClose, sending]);
  function open(c: Item, replace = false) {
    if (sending) return;
    drafts.current[focus] = text;
    onNavigate(c, replace);
    setPage(0);
    input.current?.focus();
  }
  function changed(deleted?: Item) {
    if (deleted?.id === focus) {
      const parent = conversation?.ancestors.at(-1);
      if (parent) open(parent, true);
      else onClose();
      onChange(deleted);
      return;
    }
    if (deleted && page > 0 && conversation?.replies.length === 1) setPage(page - 1);
    setRevision((r) => r + 1);
    onChange(deleted);
  }
  async function reply(event: React.FormEvent) {
    event.preventDefault();
    if (!text.trim() || sending || loading) return;
    const signature = JSON.stringify([focus, text.trim()]);
    if (requestKey.current?.signature !== signature)
      requestKey.current = { signature, key: crypto.randomUUID() };
    setSending(true);
    setError('');
    try {
      const result = await api(
        '/comments',
        'POST',
        { text: text.trim(), language: 'en', parent_id: focus },
        { 'Idempotency-Key': requestKey.current.key },
      );
      setText('');
      drafts.current[focus] = '';
      requestKey.current = null;
      onToast(
        result.status === 'PUBLISHED'
          ? 'Đã gửi phản hồi.'
          : 'Phản hồi đang chờ kiểm duyệt. Bạn có thể theo dõi tại Trang cá nhân.',
      );
      if (result.status === 'PUBLISHED')
        setPage(Math.floor((conversation?.post.replies_count || 0) / 50));
      changed();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSending(false);
    }
  }
  return (
    <div
      className="threads-modal-overlay conversation-overlay"
      onClick={(event) => {
        if (event.target === event.currentTarget && !sending) onClose();
      }}
    >
      <section
        ref={panel}
        className="threads-conversation"
        role="dialog"
        aria-modal="true"
        tabIndex={-1}
        aria-label="Chi tiết bài viết"
      >
        <header className="threads-feed-header conversation-header">
          {conversation?.ancestors.length ? (
            <button
              className="icon-btn"
              aria-label="Quay lại"
              disabled={sending}
              onClick={() => open(conversation.ancestors.at(-1), true)}
            >
              <ArrowLeft size={22} />
            </button>
          ) : (
            <span className="conversation-header-spacer" />
          )}
          <h2 className="threads-header-title">Bài viết</h2>
          <button
            className="icon-btn"
            aria-label="Đóng bài viết"
            disabled={sending}
            onClick={() => onClose()}
          >
            <X size={21} />
          </button>
        </header>
        <div className="conversation-scroll" ref={scroll} aria-busy={loading}>
          {error && (
            <p className="conversation-error" role="alert">
              {error} <button onClick={() => setRevision((r) => r + 1)}>Tải lại</button>
            </p>
          )}
          {loading && conversation?.post.id !== focus && (
            <p className="conversation-note" role="status">
              Đang tải phản hồi…
            </p>
          )}
          {conversation && conversation.post.id === focus && (
            <>
              <div className="conversation-original">
                <ThreadCard
                  moderation={moderation}
                  key={conversation.post.id}
                  c={conversation.post}
                  user={user}
                  onToast={onToast}
                  onPostChange={changed}
                  onOpen={() => input.current?.focus()}
                />
              </div>
              <h3 className="conversation-heading">
                Phản hồi · {conversation.post.replies_count || 0}
              </h3>
              {conversation.replies.map((c: Item) => (
                <div className="conversation-reply" key={c.id}>
                  <ThreadCard
                    moderation={moderation}
                    c={c}
                    user={user}
                    onToast={onToast}
                    onPostChange={changed}
                    onOpen={() => open(c)}
                  />
                </div>
              ))}
              {conversation.replies.length === 0 && (
                <p className="conversation-note">Chưa có phản hồi. Hãy bắt đầu cuộc trò chuyện.</p>
              )}
              {(page > 0 || conversation.replies.length >= 50) && (
                <Pager
                  page={page}
                  count={conversation.replies.length}
                  busy={sending}
                  change={setPage}
                />
              )}
            </>
          )}
        </div>
        {conversation && conversation.post.id === focus && (
          <form className="conversation-composer" onSubmit={(e) => void reply(e)}>
            <div className="threads-avatar">{(user?.name || 'U').slice(0, 1).toUpperCase()}</div>
            <div className="conversation-editor">
              <textarea
                id="reply-text"
                ref={input}
                aria-label={'Trả lời ' + conversation.post.author}
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  drafts.current[focus] = e.target.value;
                  e.target.style.height = 'auto';
                  e.target.style.height = Math.min(e.target.scrollHeight, 160) + 'px';
                }}
                maxLength={1000}
                rows={1}
                placeholder="Viết phản hồi…"
                required
                disabled={sending}
              />
            </div>
            <button
              className="icon-btn conversation-submit"
              aria-label="Gửi phản hồi"
              disabled={sending || loading || !text.trim()}
              type="submit"
            >
              <Send size={21} />
            </button>
          </form>
        )}
      </section>
    </div>
  );
}

function App() {
  const [user, setUser] = useState<Item | null>(null);
  const [ready, setReady] = useState(false);
  const [health, setHealth] = useState<Item>({});
  const [tab, setTab] = useState('community');
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState(false);

  const [feed, setFeed] = useState<Item[]>([]);
  const [mine, setMine] = useState<Item[]>([]);
  const [favorites, setFavorites] = useState<Item[]>([]);
  const [saved, setSaved] = useState<Item[]>([]);
  const [reposts, setReposts] = useState<Item[]>([]);
  const [explore, setExplore] = useState<Item[]>([]);
  const [exploreQuery, setExploreQuery] = useState('');
  const [cases, setCases] = useState<Item[]>([]);
  const [selected, setSelected] = useState<Item | null>(null);
  const [stats, setStats] = useState<Item>({});
  const [policy, setPolicy] = useState<Item | null>(null);
  const [notifications, setNotifications] = useState<Item[]>([]);
  const [adminAlerts, setAdminAlerts] = useState<Item[]>([]);
  const [adminAlertPopup, setAdminAlertPopup] = useState<Item | null>(null);
  const [adminAlertToast, setAdminAlertToast] = useState<Item | null>(null);
  const [audit, setAudit] = useState<Item[]>([]);
  const [pages, setPages] = useState<Record<string, number>>({});
  const [ownDetail, setOwnDetail] = useState<Item | null>(null);
  const [briefHistory, setBriefHistory] = useState<Item[]>([]);
  const [mineStatus, setMineStatus] = useState('');
  const [mineQuery, setMineQuery] = useState('');
  const [priority, setPriority] = useState('');
  const [auditQuery, setAuditQuery] = useState('');
  const [auditActor, setAuditActor] = useState('');
  const [auditEvent, setAuditEvent] = useState('');

  const [text, setText] = useState('');
  const [topic, setTopic] = useState('General discussion');
  const [reason, setReason] = useState('');
  const [reasonPreset, setReasonPreset] = useState('');
  const [search, setSearch] = useState('');
  const [queueType, setQueueType] = useState('open');
  const [queueSort, setQueueSort] = useState('priority');
  const [reviewPane, setReviewPane] = useState('content');
  const [spamTarget, setSpamTarget] = useState<Item | null>(null);
  const [directHide, setDirectHide] = useState<Item | null>(null);
  const [accountModeration, setAccountModeration] = useState<Item | null>(null);
  const [spamPending, setSpamPending] = useState(0);
  const [accountAppealsPending, setAccountAppealsPending] = useState(0);
  const [modal, setModal] = useState<Item | null>(null);
  const [activePost, setActivePost] = useState<Item | null>(null);
  const [policyText, setPolicyText] = useState('');

  const [menu, setMenu] = useState(false);

  const [composeModalOpen, setComposeModalOpen] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const composePanel = useRef<HTMLDivElement>(null);
  const composeOpener = useRef<HTMLElement | null>(null);
  const reasonPanel = useRef<HTMLFormElement>(null);
  useDialog(composeModalOpen, composePanel, () => setComposeModalOpen(false), busy, composeOpener);
  useDialog(Boolean(modal), reasonPanel, () => setModal(null), busy);
  function openComposer() {
    composeOpener.current = document.activeElement as HTMLElement | null;
    setComposeModalOpen(true);
  }
  const pendingSubmission = useRef<{ user: string; text: string; key: string } | null>(null);
  const submitting = useRef(false);
  const page = (key: string) => pages[key] || 0;
  const changePage = (key: string, value: number) =>
    setPages((prev) => ({ ...prev, [key]: value }));
  const pageQuery = (key: string) => `offset=${page(key) * 50}&limit=50`;

  const canReview = user && ['admin', 'moderator'].includes(user.role);
  const reasonOptions = decisionPresets(
    selected?.policy?.clauses ?? [],
    selected?.comment.text ?? '',
    selected?.kind === 'appeal',
    selected?.policy_version,
  );
  const selectedReason = reasonOptions.find((option) => option.id === reasonPreset);
  const decisionReason = reason.trim();
  const invalidDecisionReason = decisionReason.length < 5 || decisionReason.length > 2000;
  const canDecide = (value: DecisionAction) =>
    !invalidDecisionReason && (!reasonPreset || selectedReason?.action === value);

  useEffect(() => {
    setReasonPreset('');
    setReason('');
  }, [selected?.id, selected?.policy_version]);

  useEffect(() => {
    Promise.all([
      api('/auth/me')
        .then(setUser)
        .catch(() => {}),
      api('/health')
        .then(setHealth)
        .catch(() => {}),
    ]).finally(() => setReady(true));
  }, []);

  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => setToast(''), 4500);
      return () => clearTimeout(t);
    }
  }, [toast]);

  const refreshScope = JSON.stringify([
    user?.id,
    user?.role,
    tab,
    refreshVersion,
    pages,
    queueType,
    queueSort,
    search,
    priority,
    mineQuery,
    mineStatus,
    auditQuery,
    auditActor,
    auditEvent,
    exploreQuery,
    ownDetail?.id,
  ]);
  const currentRefreshScope = useRef(refreshScope);
  currentRefreshScope.current = refreshScope;
  const refreshRequest = useRef<{ sequence: number; controller?: AbortController }>({
    sequence: 0,
  });

  async function refresh(deletedId?: string) {
    // A mutation started in an old view/session must not restart that view's queries.
    if (!user || currentRefreshScope.current !== refreshScope) return;
    refreshRequest.current.controller?.abort();
    const controller = new AbortController();
    const sequence = refreshRequest.current.sequence + 1;
    refreshRequest.current = { sequence, controller };
    const active = () =>
      !controller.signal.aborted &&
      refreshRequest.current.sequence === sequence &&
      currentRefreshScope.current === refreshScope;
    const load = (path: string, apply: (data: any) => void) =>
      api(path, 'GET', undefined, {}, controller.signal).then((data) => {
        if (active()) apply(data);
      });
    const tasks: Promise<void>[] = [
      load('/notifications?' + pageQuery('notifications'), setNotifications),
      load('/account/moderation', setAccountModeration),
    ];
    if (tab === 'community')
      tasks.push(
        load('/comments' + (page('community') ? '?offset=' + page('community') * 50 : ''), setFeed),
      );
    if (tab === 'policy')
      tasks.push(
        load('/policy', (p) => {
          setPolicy(p);
          setPolicyText(JSON.stringify(p.clauses, null, 2));
        }),
      );
    if (tab === 'mine')
      tasks.push(
        load(
          '/comments/mine?include_reposts=true&' +
            pageQuery('mine') +
            '&status=' +
            encodeURIComponent(mineStatus) +
            '&q=' +
            encodeURIComponent(mineQuery),
          setMine,
        ),
      );
    if (tab === 'favorites')
      tasks.push(load('/comments/favorites?' + pageQuery('favorites'), setFavorites));
    if (tab === 'saved') tasks.push(load('/comments/saved?' + pageQuery('saved'), setSaved));
    if (tab === 'reposts')
      tasks.push(load('/comments/reposts?' + pageQuery('reposts'), setReposts));
    if (tab === 'search')
      tasks.push(
        load(
          '/comments?q=' + encodeURIComponent(exploreQuery) + '&offset=' + page('search') * 50,
          setExplore,
        ),
      );
    if (user && ownDetail && ownDetail.id !== deletedId)
      tasks.push(load('/comments/' + ownDetail.id, setOwnDetail));
    if (canReview)
      tasks.push(
        load('/stats', setStats),
        load('/moderation/spam-summary', (value) => {
          setSpamPending(value.open_alerts);
          setAccountAppealsPending(value.pending_appeals);
        }),
      );
    if (canReview && tab === 'review')
      tasks.push(
        load(
          '/cases?status=' +
            queueType +
            '&' +
            pageQuery('cases') +
            '&q=' +
            encodeURIComponent(search) +
            '&sort=' +
            queueSort +
            (priority ? '&priority=' + priority : ''),
          setCases,
        ),
      );
    if (user?.role === 'admin' && tab === 'audit')
      tasks.push(
        load(
          '/audit?' +
            pageQuery('audit') +
            '&q=' +
            encodeURIComponent(auditQuery) +
            '&actor_id=' +
            encodeURIComponent(auditActor) +
            '&event=' +
            encodeURIComponent(auditEvent),
          setAudit,
        ),
      );

    const results = await Promise.allSettled(tasks);
    const failed = results.find((r) => r.status === 'rejected');
    if (active() && failed?.status === 'rejected') setError(failed.reason.message);
  }

  useEffect(() => {
    const timer = setTimeout(() => {
      if (ready && user) void refresh();
    }, 200);
    return () => {
      clearTimeout(timer);
      refreshRequest.current.controller?.abort();
    };
  }, [ready, refreshScope]);

  useEffect(() => {
    setOwnDetail(null);
    setSelected(null);
    setFavorites([]);
    setSaved([]);
    setReposts([]);
    setMine([]);
    setNotifications([]);
    setAudit([]);
    setStats({});
    setPolicy(null);
    setFeed([]);
    setExplore([]);
    setPages({});
    pendingSubmission.current = null;
    setAccountModeration(null);
    setSpamPending(0);
    setAccountAppealsPending(0);
    setSpamTarget(null);
    setDirectHide(null);
  }, [user?.id]);

  useEffect(() => {
    if (user?.role !== 'admin') {
      setAdminAlerts([]);
      setAdminAlertPopup(null);
      return;
    }
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let delay = 15000;
    const poll = async () => {
      if (document.hidden) return;
      try {
        const result = await api('/admin/alerts/summary');
        if (!alive) return;
        const rows: Item[] = result.alerts || [];
        setAdminAlerts(rows);
        const key = `admin-alerts-seen:${user.id}`;
        const seen = new Set<string>(JSON.parse(sessionStorage.getItem(key) || '[]'));
        const critical = rows.find(
          (a) => a.severity === 'CRITICAL' && !a.acknowledged_at && !seen.has(a.id),
        );
        if (critical) {
          seen.add(critical.id);
          setAdminAlertPopup(critical);
        }
        const warning = rows.find(
          (a) => a.severity === 'WARNING' && !a.acknowledged_at && !seen.has(a.id),
        );
        if (warning) {
          seen.add(warning.id);
          setAdminAlertToast(warning);
        }
        sessionStorage.setItem(key, JSON.stringify([...seen]));
        delay = 15000;
      } catch {
        delay = Math.min(delay * 2, 120000);
      }
      if (alive) timer = setTimeout(poll, delay);
    };
    const visible = () => {
      if (!document.hidden) {
        if (timer) clearTimeout(timer);
        void poll();
      }
    };
    document.addEventListener('visibilitychange', visible);
    void poll();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [user?.id, user?.role]);

  useEffect(() => {
    if (!adminAlertToast) return;
    const timer = setTimeout(() => setAdminAlertToast(null), 10000);
    return () => clearTimeout(timer);
  }, [adminAlertToast]);

  async function acknowledgeAdminAlert(alert: Item) {
    await api(`/admin/alerts/${alert.id}/ack`, 'POST');
    setAdminAlerts((rows) =>
      rows.map((row) =>
        row.id === alert.id ? { ...row, acknowledged_at: Date.now() / 1000 } : row,
      ),
    );
    setAdminAlertPopup((current) => (current?.id === alert.id ? null : current));
  }

  useEffect(() => {
    if (!user) return;
    let alive = true;
    const timer = setInterval(() => {
      api('/account/moderation')
        .then((value) => {
          if (alive) setAccountModeration(value);
        })
        .catch(() => {});
      if (canReview)
        api('/moderation/spam-summary')
          .then((value) => {
            if (alive) {
              setSpamPending(value.open_alerts);
              setAccountAppealsPending(value.pending_appeals);
            }
          })
          .catch(() => {});
    }, 15000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [user?.id, canReview]);

  useEffect(() => {
    if (!selected) {
      setBriefHistory([]);
      return;
    }
    let alive = true;
    api('/cases/' + selected.id + '/briefs?' + pageQuery('briefs'))
      .then((result) => {
        if (alive) setBriefHistory(result);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [selected?.id, selected?.context_version, selected?.brief?.status, pages.briefs]);

  useEffect(() => {
    if (!selected || selected.status === 'CLOSED') return;
    let alive = true;
    const t = setInterval(() => {
      api('/cases/' + selected.id)
        .then((c) => {
          if (!alive) return;
          if (c.version !== selected.version) {
            setError(
              'Case đã được cập nhật bởi thao tác khác. Quay lại hàng đợi và mở lại case trước khi quyết định.',
            );
            return;
          }
          setSelected(c);
        })
        .catch((e) => {
          if (alive) setError(e.message);
        });
    }, 2500);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [selected?.id, selected?.status, selected?.version]);

  async function action(fn: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function postChanged(deleted?: Item) {
    if (deleted?.id === ownDetail?.id) setOwnDetail(null);
    void refresh(deleted?.id);
  }

  function nav(t: string) {
    closePost();
    setTab(t);
    setSelected(null);
    setOwnDetail(null);
    setError('');
    setMenu(false);
    setRefreshVersion((value) => value + 1);
  }

  async function openCase(c: Item) {
    await action(async () => {
      const result = await api('/cases/' + c.id + '/open', 'POST');
      setSelected(result);
      changePage('briefs', 0);
    });
  }

  async function decide(value: DecisionAction) {
    await action(async () => {
      if (!selected || !canDecide(value)) return;
      await api('/cases/' + selected.id + '/decision', 'POST', {
        action: value,
        reason: decisionReason,
        expected_version: selected.version,
      });
      setSelected(null);
      setToast('Đã lưu quyết định và thông báo cho tác giả.');
      await refresh();
    });
  }

  async function postComment() {
    if (submitting.current || !user) return;
    submitting.current = true;
    await action(async () => {
      const value = text.trim();
      if (
        !pendingSubmission.current ||
        pendingSubmission.current.user !== user.id ||
        pendingSubmission.current.text !== value
      ) {
        pendingSubmission.current = { user: user.id, text: value, key: crypto.randomUUID() };
      }
      const c = await api(
        '/comments',
        'POST',
        { text: value, language: 'en' },
        { 'Idempotency-Key': pendingSubmission.current.key },
      );
      pendingSubmission.current = null;
      setText('');
      setComposeModalOpen(false);
      setToast(
        c.status === 'PUBLISHED'
          ? 'Bình luận của bạn đã được đăng.'
          : 'Đã lưu bình luận và chuyển đến hàng đợi kiểm duyệt.',
      );
      await refresh();
    });
    submitting.current = false;
  }

  async function openOwnComment(id: string) {
    await action(async () => {
      const c = await api('/comments/' + id);
      setOwnDetail(c);
      setTab('mine');
      setSelected(null);
    });
  }

  const navigation = [
    { id: 'community', icon: Home, name: 'Dành cho bạn', group: 'main' },
    { id: 'search', icon: Search, name: 'Tìm kiếm', group: 'main' },
    { id: 'notifications', icon: Heart, name: 'Hoạt động', group: 'main' },
    { id: 'mine', icon: UserRound, name: 'Trang cá nhân', group: 'main' },
    { id: 'saved', icon: Bookmark, name: 'Đã lưu', group: 'library' },
    { id: 'favorites', icon: Heart, name: 'Đã thích', group: 'library' },
    { id: 'reposts', icon: Repeat2, name: 'Đã đăng lại', group: 'library' },
    ...(canReview
      ? [
          {
            id: 'overview',
            icon: LayoutDashboard,
            name: 'Tổng quan kiểm duyệt',
            group: 'moderation',
          },
          { id: 'review', icon: ShieldCheck, name: 'Kiểm duyệt', group: 'moderation' },
        ]
      : []),
    {
      id: 'policy',
      icon: BookOpen,
      name: 'Quy tắc cộng đồng',
      group: canReview ? 'moderation' : 'main',
    },
    ...(user?.role === 'admin'
      ? [
          { id: 'system-alerts', icon: Bell, name: 'Cảnh báo hệ thống', group: 'moderation' },
          { id: 'audit', icon: History, name: 'Lịch sử hệ thống', group: 'moderation' },
        ]
      : []),
  ];
  const collections: Record<
    string,
    { items: Item[]; icon: typeof Heart; title: string; hint: string }
  > = {
    saved: {
      items: saved,
      icon: Bookmark,
      title: 'Chưa có bài viết đã lưu',
      hint: 'Nhấn biểu tượng dấu trang trên bài viết để lưu riêng cho bạn.',
    },
    favorites: {
      items: favorites,
      icon: Heart,
      title: 'Chưa có bài viết đã thích',
      hint: 'Những bài viết bạn thả tim sẽ xuất hiện ở đây.',
    },
    reposts: {
      items: reposts,
      icon: Repeat2,
      title: 'Chưa có bài viết đăng lại',
      hint: 'Đăng lại bài viết để chia sẻ với mọi người trong bảng tin.',
    },
  };
  function openPost(comment: Item, replace = false) {
    const url = new URL(window.location.href);
    if (url.searchParams.get('post') !== comment.id) {
      url.searchParams.set('post', comment.id);
      window.history[replace ? 'replaceState' : 'pushState'](
        replace ? window.history.state : { thraedsPost: true },
        '',
        url,
      );
    }
    setActivePost(comment);
    setMenu(false);
  }
  function closePost() {
    setActivePost(null);
    const url = new URL(window.location.href);
    url.searchParams.delete('post');
    window.history.replaceState(null, '', url);
  }
  useEffect(() => {
    let alive = true;
    function syncPost() {
      const id = new URLSearchParams(window.location.search).get('post');
      if (!id || !user) {
        setActivePost(null);
        return;
      }
      api('/comments/public/' + encodeURIComponent(id))
        .then((post) => {
          if (alive && new URLSearchParams(window.location.search).get('post') === id)
            setActivePost(post);
        })
        .catch((e) => {
          if (alive) {
            setActivePost(null);
            setError(e.message);
          }
        });
    }
    if (ready) syncPost();
    window.addEventListener('popstate', syncPost);
    return () => {
      alive = false;
      window.removeEventListener('popstate', syncPost);
    };
  }, [ready, user?.id]);

  const handleTextareaChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setText(e.target.value);
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = Math.min(textareaRef.current.scrollHeight, 260) + 'px';
    }
  };

  const moderation: PostModerationActions | null = canReview
    ? {
        hide: (comment) => {
          closePost();
          setDirectHide(comment);
        },
        account: (comment) => {
          closePost();
          setSpamTarget({ user_id: comment.author_id, action: 'BAN' });
        },
      }
    : null;

  if (!ready) {
    return (
      <div className="threads-splash">
        <div className="threads-splash-logo">
          <BrandMark size={48} />
        </div>
        <p>Đang mở thraeds…</p>
      </div>
    );
  }

  if (!user) {
    return <AuthScreen call={api} health={health} onLogin={setUser} />;
  }

  return (
    <div className="threads-app">
      {/* 1. LEFT SIDEBAR (Navigation) */}
      <aside className={'threads-sidebar ' + (menu ? 'show' : '')}>
        <div className="threads-sidebar-top">
          {/* Brand / Logo */}
          <div className="threads-brand" onClick={() => nav('community')}>
            <div className="threads-brand-icon">
              <BrandMark size={32} />
            </div>
            <span className="threads-brand-text">thraeds</span>
          </div>

          {/* Navigation Stack */}
          <div className="threads-nav-stack">
            {[
              { id: 'main', name: 'Điều hướng chính' },
              { id: 'library', name: 'Thư viện' },
              { id: 'moderation', name: 'Kiểm duyệt' },
            ].map((group) => {
              const items = navigation.filter((n) => n.group === group.id);
              if (!items.length) return null;
              return (
                <nav
                  key={group.id}
                  className="threads-nav-group"
                  data-group={group.id}
                  aria-label={group.name}
                >
                  {group.id !== 'main' && (
                    <h2 className="threads-nav-group-heading">{group.name}</h2>
                  )}
                  {items.map((n) => {
                    const Icon = n.icon;
                    const isActive = tab === n.id;
                    return (
                      <button
                        key={n.id}
                        aria-current={isActive ? 'page' : undefined}
                        aria-label={n.name}
                        title={n.name}
                        className={'threads-nav-button ' + (isActive ? 'active' : '')}
                        onClick={() => nav(n.id)}
                      >
                        <div className="threads-nav-icon-wrap">
                          <Icon size={22} strokeWidth={isActive ? 2.5 : 2} />
                          {n.id === 'review' && stats.open_cases > 0 && (
                            <span className="threads-nav-badge">{stats.open_cases}</span>
                          )}
                          {n.id === 'notifications' && notifications.some((x) => !x.read) && (
                            <span className="threads-nav-dot" />
                          )}
                        </div>
                        <span className="threads-nav-label">{n.name}</span>
                      </button>
                    );
                  })}
                </nav>
              );
            })}
          </div>
        </div>

        {/* Left Sidebar Bottom User Section */}
        <div className="threads-sidebar-bottom">
          <div className="threads-user-pill">
            <div className="threads-avatar">{user.name[0].toUpperCase()}</div>
            <div className="threads-user-details">
              <span className="threads-user-name">{user.name}</span>
              <span className="threads-user-role">@{user.email.split('@')[0]}</span>
            </div>
            <button
              aria-label="Đăng xuất"
              className="icon-btn threads-logout-btn"
              onClick={() =>
                void action(async () => {
                  await api('/auth/logout', 'POST');
                  setUser(null);
                  setSelected(null);
                })
              }
              title="Đăng xuất"
            >
              <LogOut size={17} />
            </button>
          </div>
          {/* Direct Create Post Button in Nav */}
          <button
            className="threads-nav-compose-trigger"
            onClick={openComposer}
            title="Tạo bài viết mới"
          >
            <Plus size={20} strokeWidth={2.5} />
            <span className="threads-nav-label">Bài viết mới</span>
          </button>
        </div>
      </aside>

      {/* Mobile Sidebar Backdrop */}
      {menu && <div className="threads-sidebar-overlay" onClick={() => setMenu(false)} />}

      {/* MAIN CONTENT WRAPPER */}
      <div className="threads-main-wrapper">
        {/* 2. CENTER COLUMN (Main Feed) */}
        <main className={`threads-center-column ${tab === 'community' ? 'is-feed' : ''}`}>
          {/* Feed Header */}
          <header className="threads-feed-header">
            <div className="threads-feed-header-left">
              <button
                className="icon-btn threads-mobile-menu-btn"
                aria-label="Menu"
                onClick={() => setMenu(!menu)}
              >
                <Menu size={20} />
              </button>
              <h2 className="threads-header-title">
                {tab === 'community'
                  ? 'Dành cho bạn'
                  : navigation.find((n) => n.id === tab)?.name || 'thraeds'}
              </h2>
            </div>

            <div className="threads-feed-header-right">
              <button
                aria-label="Thông báo"
                className={`icon-btn threads-bell-btn ${notifications.some((n) => !n.read) ? 'has-unread' : ''}`}
                onClick={() => nav('notifications')}
                title="Thông báo"
              >
                <Bell size={20} />
                {notifications.some((n) => !n.read) && <i className="threads-bell-dot" />}
                {user.role === 'admin' && adminAlerts.some((a) => !a.acknowledged_at) && (
                  <span className="admin-alert-count">
                    {adminAlerts.filter((a) => !a.acknowledged_at).length}
                  </span>
                )}
              </button>
            </div>
          </header>

          {/* Alerts / Toasts */}
          <RestrictionNotice
            value={accountModeration?.restriction}
            latest={accountModeration?.actions?.[0]}
            onOpen={() => nav('notifications')}
          />
          {canReview && (spamPending > 0 || accountAppealsPending > 0) && tab !== 'review' && (
            <div className="spam-mod-notice" role="status">
              <span>
                {spamPending} cảnh báo nghi ngờ spam · {accountAppealsPending} khiếu nại tài khoản
                đang chờ.
              </span>
              <button
                className="threads-subtle-link"
                onClick={() => {
                  nav('review');
                  setReviewPane('spam');
                }}
              >
                Xem cảnh báo spam
              </button>
            </div>
          )}
          {error && (
            <div className="threads-error-banner" role="alert">
              <span>{error}</span>
              <button className="icon-btn" onClick={() => setError('')} aria-label="Đóng lỗi">
                <X size={16} />
              </button>
            </div>
          )}
          {toast && (
            <div className="threads-toast-box" role="status">
              <Check size={18} />
              <span>{toast}</span>
            </div>
          )}

          {user.role === 'admin' &&
            adminAlerts.some((a) => a.severity === 'CRITICAL' && !a.acknowledged_at) && (
              <div className="admin-alert-banner" role="alert">
                <strong>Cảnh báo hệ thống cần xử lý</strong>
                <span>
                  {
                    adminAlerts.filter((a) => a.severity === 'CRITICAL' && !a.acknowledged_at)
                      .length
                  }{' '}
                  cảnh báo nghiêm trọng chưa xác nhận.
                </span>
                <button className="threads-subtle-link" onClick={() => nav('system-alerts')}>
                  Xem cảnh báo
                </button>
              </div>
            )}
          {adminAlertToast && user.role === 'admin' && (
            <div className="admin-alert-toast" role="status">
              <strong>{adminAlertToast.title}</strong>
              <span>{adminAlertToast.message}</span>
              <button className="threads-subtle-link" onClick={() => nav('system-alerts')}>
                Xem
              </button>
            </div>
          )}
          <div className="threads-tab-content">
            {/* VIEW: COMMUNITY FEED */}
            {tab === 'community' && (
              <div className="threads-feed-view">
                {/* THREADS FEED FRAME (KHUNG CỐ ĐỊNH NHƯ THREADS) */}
                <div className="threads-feed-frame">
                  {/* Quick Composer Bar ("What's new?" / Cố định trên đầu khung) */}
                  <div
                    className="threads-quick-composer-bar"
                    onClick={openComposer}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') openComposer();
                    }}
                  >
                    <div className="threads-avatar">{user.name[0].toUpperCase()}</div>
                    <div className="threads-composer-placeholder">Có gì mới?</div>
                    <button
                      className="threads-quick-post-pill"
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        openComposer();
                      }}
                    >
                      Đăng
                    </button>
                  </div>

                  {/* Post List inside frame */}
                  <div className="threads-feed-list">
                    {feed.length ? (
                      feed.map((c) => (
                        <ThreadCard
                          moderation={moderation}
                          key={c.feed_key || c.id}
                          c={c}
                          user={user}
                          onReport={(comment) => setModal({ type: 'report', comment })}
                          onAppeal={(comment) => setModal({ type: 'appeal', comment })}
                          onToast={setToast}
                          onPostChange={postChanged}
                          onOpen={openPost}
                        />
                      ))
                    ) : (
                      <div className="threads-empty-card">
                        <MessageSquare size={36} />
                        <h3>Chưa có bài viết nào</h3>
                        <p>Hãy là người đầu tiên bắt đầu một cuộc trò chuyện tôn trọng!</p>
                      </div>
                    )}
                  </div>
                  {(feed.length >= 50 || page('community') > 0) && (
                    <Pager
                      page={page('community')}
                      count={feed.length}
                      busy={busy}
                      change={(value) => changePage('community', value)}
                    />
                  )}
                </div>
              </div>
            )}

            {/* VIEW: MINE */}
            {tab === 'mine' && (
              <div className="threads-feed-view">
                <div className="thraeds-profile-header">
                  <div>
                    <h1>{user.name}</h1>
                    <p>@{user.email.split('@')[0]}</p>
                  </div>
                  <div className="threads-avatar">{user.name.slice(0, 1).toUpperCase()}</div>
                </div>
                <div className="threads-review-toolbar">
                  <input
                    aria-label="Tìm bình luận của tôi"
                    placeholder="Tìm nội dung…"
                    value={mineQuery}
                    onChange={(e) => {
                      setMineQuery(e.target.value);
                      changePage('mine', 0);
                      setOwnDetail(null);
                    }}
                  />
                  <select
                    aria-label="Trạng thái bình luận"
                    value={mineStatus}
                    onChange={(e) => {
                      setMineStatus(e.target.value);
                      changePage('mine', 0);
                      setOwnDetail(null);
                    }}
                  >
                    <option value="">Tất cả trạng thái</option>
                    {Object.entries(statusLabel)
                      .filter(([key]) => !['OPEN', 'CLOSED', 'DELETED'].includes(key))
                      .map(([key, label]) => (
                        <option key={key} value={key}>
                          {label}
                        </option>
                      ))}
                  </select>
                </div>
                {ownDetail && (
                  <div className="threads-card-panel">
                    <button className="threads-subtle-link" onClick={() => setOwnDetail(null)}>
                      Đóng chi tiết từ thông báo
                    </button>
                    <ThreadCard
                      moderation={moderation}
                      c={ownDetail}
                      own
                      user={user}
                      onAppeal={(comment) => setModal({ type: 'appeal', comment })}
                      onToast={setToast}
                      onPostChange={postChanged}
                      onOpen={openPost}
                    />
                    {ownDetail.decisions?.map((d: Item) => (
                      <p key={d.id}>
                        {d.action}: {d.reason}
                      </p>
                    ))}
                  </div>
                )}
                <div className="threads-feed-frame">
                  <div className="threads-feed-list">
                    {mine.length ? (
                      mine.map((c) => (
                        <ThreadCard
                          moderation={moderation}
                          key={c.feed_key || c.id}
                          c={c}
                          own={c.author_id === user.id}
                          user={user}
                          onAppeal={(comment) => setModal({ type: 'appeal', comment })}
                          onToast={setToast}
                          onPostChange={postChanged}
                          onOpen={openPost}
                        />
                      ))
                    ) : (
                      <div className="threads-empty-card">
                        <MessageSquare size={36} />
                        <h3>Bạn chưa đăng bài viết nào</h3>
                        <button className="threads-primary-pill" onClick={() => nav('community')}>
                          Đến cộng đồng
                        </button>
                      </div>
                    )}
                  </div>
                  <Pager
                    page={page('mine')}
                    count={mine.length}
                    busy={busy}
                    change={(p) => changePage('mine', p)}
                  />
                </div>
              </div>
            )}

            {collections[tab] && (
              <div className="threads-feed-view">
                <div className="threads-feed-frame">
                  <div className="threads-feed-list">
                    {collections[tab].items.length ? (
                      collections[tab].items.map((c) => (
                        <ThreadCard
                          moderation={moderation}
                          key={c.feed_key || c.id}
                          c={c}
                          user={user}
                          onReport={(comment) => setModal({ type: 'report', comment })}
                          onToast={setToast}
                          onPostChange={postChanged}
                          onOpen={openPost}
                        />
                      ))
                    ) : (
                      <div className="threads-empty-card">
                        <Bookmark size={34} />
                        <h3>{collections[tab].title}</h3>
                        <p>{collections[tab].hint}</p>
                      </div>
                    )}
                  </div>
                  {(page(tab) > 0 || collections[tab].items.length === 50) && (
                    <Pager
                      page={page(tab)}
                      count={collections[tab].items.length}
                      busy={busy}
                      change={(value) => changePage(tab, value)}
                    />
                  )}
                </div>
              </div>
            )}
            {tab === 'search' && (
              <div className="threads-feed-view">
                <label className="thraeds-search-field">
                  <Search size={21} />
                  <input
                    aria-label="Tìm kiếm bài viết"
                    placeholder="Tìm kiếm bài viết…"
                    value={exploreQuery}
                    onChange={(e) => {
                      setExploreQuery(e.target.value);
                      changePage('search', 0);
                    }}
                  />
                </label>
                <div className="threads-feed-frame">
                  <div className="threads-feed-list">
                    {explore.length ? (
                      explore.map((c) => (
                        <ThreadCard
                          moderation={moderation}
                          key={c.feed_key || c.id}
                          c={c}
                          user={user}
                          onReport={(comment) => setModal({ type: 'report', comment })}
                          onToast={setToast}
                          onPostChange={postChanged}
                          onOpen={openPost}
                        />
                      ))
                    ) : (
                      <div className="threads-empty-card">
                        <Search size={34} />
                        <h3>Không tìm thấy bài viết</h3>
                        <p>Thử tìm bằng một từ khóa khác.</p>
                      </div>
                    )}
                  </div>
                  {(explore.length >= 50 || page('search') > 0) && (
                    <Pager
                      page={page('search')}
                      count={explore.length}
                      busy={busy}
                      change={(value) => changePage('search', value)}
                    />
                  )}
                </div>
              </div>
            )}

            {/* VIEW: OVERVIEW (MODERATION DASHBOARD) */}
            {tab === 'overview' && canReview && (
              <div className="threads-dashboard-view">
                <div className="threads-hero-banner with-action">
                  <div>
                    <span className="threads-eyebrow">MODERATION WORKSPACE</span>
                    <h1 className="threads-hero-heading">Chào {user.name.split(' ')[0]},</h1>
                    <p className="threads-hero-subheading">
                      Góc nhìn tổng quan về sức khỏe cộng đồng và các ca cần xử lý.
                    </p>
                  </div>
                  <button className="threads-primary-pill" onClick={() => nav('review')}>
                    <span>Mở hàng đợi</span>
                    <ArrowUpRight size={17} />
                  </button>
                </div>

                <div className="threads-stats-grid">
                  {[
                    { name: 'Tổng bình luận', value: stats.total || 0, icon: MessageSquare },
                    { name: 'Chờ kiểm duyệt', value: stats.open_cases || 0, icon: ClipboardList },
                    { name: 'Đã xuất bản', value: stats.counts?.PUBLISHED || 0, icon: Check },
                    {
                      name: 'p95 phân tích',
                      value: stats.p95_ms ? stats.p95_ms + ' ms' : '—',
                      icon: Activity,
                    },
                  ].map((s) => (
                    <div className="threads-stat-card" key={s.name}>
                      <div className="threads-stat-header">
                        <span>{s.name}</span>
                        <s.icon size={18} />
                      </div>
                      <strong className="threads-stat-number">{s.value}</strong>
                      <small className="threads-stat-hint">Dữ liệu thời gian thực</small>
                    </div>
                  ))}
                </div>

                <div className="threads-card-panel">
                  <div className="threads-panel-header">
                    <h3>Cần sự chú ý của bạn</h3>
                    <button className="threads-subtle-link" onClick={() => nav('review')}>
                      <span>Xem tất cả</span>
                      <ArrowUpRight size={15} />
                    </button>
                  </div>
                  {cases.length ? (
                    cases.slice(0, 5).map((c) => (
                      <button
                        className="threads-case-preview-btn"
                        key={c.feed_key || c.id}
                        onClick={() => {
                          setTab('review');
                          void openCase(c);
                        }}
                      >
                        <span className={'threads-priority-tag p' + c.priority}>P{c.priority}</span>
                        <div className="threads-case-preview-text">
                          <strong>{c.comment.text}</strong>
                          <span>
                            {c.reason} · {date(c.created)}
                          </span>
                        </div>
                        <ChevronRight size={18} />
                      </button>
                    ))
                  ) : (
                    <div className="threads-empty-card compact">
                      <ShieldCheck size={28} />
                      <h3>Hàng đợi đã được xử lý sạch sẽ</h3>
                      <p>Bạn đã xem xét tất cả các ca hiện tại.</p>
                    </div>
                  )}
                </div>

                <div className="threads-quiet-info-card">
                  <p>
                    p95 ở đây là thời gian phân tích và định tuyến ghi nhận ở backend, chưa bao gồm
                    toàn bộ thời gian HTTP. Dùng script benchmark để đánh giá REQ-07. Chế độ ML:{' '}
                    <b>{stats.ml_mode}</b> · Brief: <b>{stats.llm_provider}</b>.
                  </p>
                </div>
              </div>
            )}

            {/* VIEW: REVIEW (MODERATION QUEUE & DETAIL) */}
            {tab === 'review' && canReview && (
              <div
                className={
                  'threads-review-view' +
                  (!selected && reviewPane === 'content' ? ' threads-queue-view' : '')
                }
              >
                <div className="spam-toolbar" aria-label="Nhóm kiểm duyệt">
                  <button
                    className="threads-secondary-pill"
                    aria-pressed={reviewPane === 'content'}
                    onClick={() => {
                      setReviewPane('content');
                      setSelected(null);
                    }}
                  >
                    Bình luận
                  </button>
                  <button
                    className="threads-secondary-pill"
                    aria-pressed={reviewPane === 'spam'}
                    onClick={() => {
                      setReviewPane('spam');
                      setSelected(null);
                    }}
                  >
                    Cảnh báo spam{' '}
                    {spamPending + accountAppealsPending > 0
                      ? `(${spamPending + accountAppealsPending})`
                      : ''}
                  </button>
                </div>
                <div
                  className={
                    'threads-hero-banner with-action' + (!selected ? ' threads-queue-header' : '')
                  }
                >
                  <div>
                    <span className="threads-eyebrow">HUMAN IN THE LOOP</span>
                    <h1 className="threads-hero-heading">
                      {selected
                        ? 'Xem xét bình luận'
                        : reviewPane === 'spam'
                          ? 'Cảnh báo spam và lịch sử tài khoản'
                          : 'Hàng đợi kiểm duyệt'}
                    </h1>
                    <p className="threads-hero-subheading">
                      {selected
                        ? 'Đọc nguồn, kiểm tra bằng chứng và đưa ra quyết định của bạn.'
                        : reviewPane === 'spam'
                          ? 'Xem bằng chứng và lịch sử trước khi cảnh cáo hoặc cấm tài khoản.'
                          : queueSort === 'newest'
                            ? 'Hiển thị các ca được tạo gần đây nhất trước.'
                            : queueSort === 'oldest'
                              ? 'Hiển thị các ca được tạo lâu nhất trước.'
                              : 'Ưu tiên các ca nguy cơ cao, sau đó đến các ca chờ lâu hơn.'}
                    </p>
                  </div>
                  {!selected && reviewPane === 'content' && (
                    <label className="threads-search-label threads-queue-search">
                      <Search size={16} />
                      <input
                        aria-label="Tìm case"
                        placeholder="Tìm bình luận…"
                        value={search}
                        maxLength={200}
                        onChange={(e) => {
                          setSearch(e.target.value);
                          changePage('cases', 0);
                        }}
                      />
                    </label>
                  )}
                  {selected && (
                    <button
                      className="threads-secondary-pill"
                      onClick={() => {
                        setSelected(null);
                        void refresh();
                      }}
                    >
                      ← Về hàng đợi
                    </button>
                  )}
                </div>

                {reviewPane === 'spam' && !selected ? (
                  <SpamWorkspace
                    call={api}
                    onReview={(item) => {
                      setReviewPane('content');
                      void openCase(item);
                    }}
                  />
                ) : !selected ? (
                  <>
                    <div className="threads-review-toolbar threads-queue-toolbar">
                      <div className="threads-segmented-group">
                        <button
                          className={queueType === 'open' ? 'active' : ''}
                          onClick={() => {
                            setQueueType('open');
                            changePage('cases', 0);
                          }}
                        >
                          Đang chờ
                        </button>
                        <button
                          className={queueType === 'closed' ? 'active' : ''}
                          onClick={() => {
                            setQueueType('closed');
                            changePage('cases', 0);
                          }}
                        >
                          Đã xử lý
                        </button>
                      </div>

                      <select
                        aria-label="Sắp xếp theo thời gian"
                        value={queueSort}
                        onChange={(e) => {
                          setQueueSort(e.target.value);
                          changePage('cases', 0);
                        }}
                      >
                        <option value="priority">Ưu tiên mặc định</option>
                        <option value="newest">Mới nhất trước</option>
                        <option value="oldest">Cũ nhất trước</option>
                      </select>

                      <select
                        aria-label="Lọc trạng thái case"
                        value={queueType}
                        onChange={(e) => {
                          setQueueType(e.target.value);
                          changePage('cases', 0);
                        }}
                      >
                        <option value="open">Tất cả đang chờ</option>
                        <option value="closed">Đã đóng</option>
                        {['OPEN', 'UNDER_REVIEW', 'NEEDS_MORE_REVIEW', 'APPEALED'].map((value) => (
                          <option key={value} value={value}>
                            {statusLabel[value]}
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label="Lọc ưu tiên"
                        value={priority}
                        onChange={(e) => {
                          setPriority(e.target.value);
                          changePage('cases', 0);
                        }}
                      >
                        <option value="">Mọi ưu tiên</option>
                        {[3, 2, 1].map((value) => (
                          <option key={value} value={value}>
                            P{value}
                          </option>
                        ))}
                      </select>
                      <button className="threads-secondary-pill" onClick={() => void refresh()}>
                        Làm mới
                      </button>
                    </div>

                    <div
                      className="threads-table-wrapper threads-queue-table"
                      tabIndex={0}
                      aria-label="Danh sách ca kiểm duyệt"
                    >
                      <table className="threads-table">
                        <thead>
                          <tr>
                            <th>Ưu tiên</th>
                            <th>Bình luận / Lý do</th>
                            <th>Trạng thái</th>
                            <th>Thời gian</th>
                            <th />
                          </tr>
                        </thead>
                        <tbody>
                          {cases.map((c) => (
                            <tr
                              key={c.feed_key || c.id}
                              className={busy ? undefined : 'threads-case-row'}
                              onClick={(event) => {
                                if (
                                  !busy &&
                                  event.target instanceof Element &&
                                  !event.target.closest('button')
                                ) {
                                  void openCase(c);
                                }
                              }}
                            >
                              <td>
                                <span className={'threads-priority-tag p' + c.priority}>
                                  P{c.priority}
                                </span>
                              </td>
                              <td className="threads-comment-cell">
                                <strong>{c.comment.text}</strong>
                                <small>
                                  {c.reason} · {c.kind === 'appeal' ? 'Khiếu nại' : 'Kiểm duyệt'}
                                </small>
                                {c.spam_alert && (
                                  <button
                                    className="spam-shortcut"
                                    onClick={() => setSpamTarget(c.spam_alert)}
                                  >
                                    Nghi spam · Xem hồ sơ
                                  </button>
                                )}
                              </td>
                              <td>
                                <Badge value={c.status} />
                              </td>
                              <td className="threads-time-cell">{date(c.created)}</td>
                              <td>
                                <button
                                  aria-label="Mở case"
                                  className="threads-subtle-link"
                                  disabled={busy}
                                  onClick={() => void openCase(c)}
                                >
                                  <span>Mở case</span>
                                  <ArrowUpRight size={15} />
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      {!cases.length && (
                        <div className="threads-empty-card">
                          <ShieldCheck size={32} />
                          <h3>Không có ca trong danh sách này</h3>
                        </div>
                      )}
                    </div>
                    <Pager
                      page={page('cases')}
                      count={cases.length}
                      busy={busy}
                      change={(p) => changePage('cases', p)}
                    />
                  </>
                ) : (
                  <div className="threads-review-detail-grid">
                    <section className="threads-review-left">
                      <div className="threads-card-panel">
                        <div className="threads-panel-header">
                          <h3>Bình luận gốc</h3>
                          <Badge value={selected.comment.status} />
                        </div>
                        <p className="threads-original-comment-text">{selected.comment.text}</p>
                        <div className="threads-comment-meta-sub">
                          {selected.comment.author} · {date(selected.comment.created)} · Case v
                          {selected.version}
                        </div>
                        <button
                          className="threads-subtle-link"
                          onClick={() => {
                            setSpamTarget(
                              selected.spam_alert || { user_id: selected.comment.author_id },
                            );
                          }}
                        >
                          {selected.spam_alert
                            ? 'Nghi spam · Xem hồ sơ'
                            : 'Xem lịch sử xử lý tài khoản'}
                        </button>
                        {selected.appeals?.map((a: Item) => (
                          <div className="threads-appeal-note" key={a.id}>
                            <strong>Lý do khiếu nại</strong>
                            <p>{a.reason}</p>
                          </div>
                        ))}
                        {selected.reports?.map((r: Item, i: number) => (
                          <div className="threads-decision-note" key={i}>
                            <strong>Báo cáo từ người dùng</strong>
                            <p>{r.reason}</p>
                          </div>
                        ))}
                      </div>

                      <div className="threads-card-panel">
                        <h3>Điểm phân loại ML</h3>
                        {selected.comment.prediction?.scores ? (
                          labels.map((l) => {
                            const s = selected.comment.prediction.scores[l];
                            const t = selected.comment.prediction.thresholds[l];
                            return (
                              <div className="threads-score-row" key={l}>
                                <div className="threads-score-info">
                                  <span>{l}</span>
                                  <strong>{(s * 100).toFixed(1)}%</strong>
                                </div>
                                <div className="threads-track">
                                  <span
                                    style={{
                                      width: s * 100 + '%',
                                      background: s >= t ? '#FF453A' : '#30D158',
                                    }}
                                  />
                                  <i style={{ left: t * 100 + '%' }} />
                                </div>
                              </div>
                            );
                          })
                        ) : (
                          <div className="threads-empty-card compact">
                            Chưa có điểm ML. Cần kiểm duyệt thủ công.
                          </div>
                        )}
                        <p className="threads-small-muted">
                          Vạch đứng: ngưỡng định tuyến ·{' '}
                          {selected.comment.prediction?.model_version || 'Không có model'}
                          <br />
                          Không có nhãn độc hại không bảo đảm nội dung an toàn.
                        </p>
                      </div>

                      <div className="threads-card-panel">
                        <h3>Policy v{selected.policy_version}</h3>
                        {selected.policy?.clauses.map((cl: Item) => (
                          <div className="threads-clause-item" key={cl.id}>
                            <strong>
                              {cl.id} · {cl.title}
                            </strong>
                            <p>{cl.text}</p>
                          </div>
                        ))}
                      </div>
                    </section>

                    <section className="threads-review-right">
                      <div className="threads-card-panel threads-brief-panel">
                        <div className="threads-panel-header">
                          <h3>
                            <Sparkles size={18} />
                            <span>Moderator Brief</span>
                          </h3>
                          <span className="threads-ai-tag">
                            {selected.brief?.provider === 'demo' ? 'DEMO TEMPLATE' : 'AI-GENERATED'}
                          </span>
                        </div>

                        {!selected.brief ? (
                          <div className="threads-empty-card compact">
                            <p>
                              {selected.brief_unavailable_reason === 'POLICY_UNAVAILABLE'
                                ? 'Chưa có policy để tạo brief.'
                                : selected.status === 'CLOSED'
                                  ? 'Case đã đóng; xem các brief trước ở lịch sử.'
                                  : 'Brief chưa được yêu cầu.'}{' '}
                              Bạn vẫn có thể review thủ công.
                            </p>
                            {selected.policy && selected.status !== 'CLOSED' && (
                              <button
                                className="threads-secondary-pill"
                                disabled={busy}
                                onClick={() =>
                                  void action(async () => {
                                    await api('/cases/' + selected.id + '/brief', 'POST');
                                    setSelected(await api('/cases/' + selected.id));
                                  })
                                }
                              >
                                Tạo brief
                              </button>
                            )}
                          </div>
                        ) : ['QUEUED', 'RUNNING', 'RETRY'].includes(selected.brief.status) ? (
                          <div className="threads-empty-card">
                            <span className="threads-spinner" />
                            <h3>Đang tạo brief…</h3>
                            <p>Bạn vẫn có thể quyết định ngay khi chưa có brief.</p>
                          </div>
                        ) : selected.brief.status === 'READY' ? (
                          <>
                            <p className="threads-brief-summary">{selected.brief.result.summary}</p>
                            <div className="threads-brief-section">
                              <h4>Bằng chứng quan sát</h4>
                              {selected.brief.result.observed_evidence.map((e: Item, i: number) => (
                                <blockquote key={i} className="threads-blockquote">
                                  <p>“{e.quote}”</p>
                                  <small>{e.explanation}</small>
                                </blockquote>
                              ))}
                            </div>
                            <div className="threads-brief-section">
                              <h4>Nhận định của AI</h4>
                              <p>{selected.brief.result.ai_assessment}</p>
                            </div>
                            <div className="threads-brief-section">
                              <h4>Điều khoản liên quan</h4>
                              {selected.brief.result.matched_policy_clauses.length ? (
                                selected.brief.result.matched_policy_clauses.map(
                                  (m: Item, i: number) => (
                                    <p key={i}>
                                      <b>{m.clause_id}</b> · “{m.quote}”
                                      <br />
                                      {m.explanation}
                                    </p>
                                  ),
                                )
                              ) : (
                                <p className="threads-small-muted">
                                  Chưa đối chiếu được điều khoản cụ thể.
                                </p>
                              )}
                            </div>
                            <div className="threads-brief-section">
                              <h4>Điểm cần kiểm tra</h4>
                              <ul>
                                {selected.brief.result.points_to_check.map((p: string) => (
                                  <li key={p}>{p}</li>
                                ))}
                              </ul>
                            </div>
                            <div className="threads-suggestion-card">
                              <span>
                                Gợi ý: <b>{selected.brief.result.suggested_action}</b>
                              </span>
                              <small>Chỉ để tham khảo; không tự động áp dụng.</small>
                            </div>
                          </>
                        ) : selected.brief.status === 'REDACTED' ? (
                          <div className="threads-empty-card compact">
                            <p>
                              Brief đã hết thời hạn lưu nội dung; quyết định kiểm duyệt vẫn được
                              giữ.
                            </p>
                          </div>
                        ) : (
                          <div className="threads-empty-card compact">
                            <p>
                              Brief không có sẵn:{' '}
                              {selected.brief.error === 'LLM_RESOURCE_LIMIT'
                                ? 'Đã chạm hạn mức tài nguyên. Bạn vẫn có thể đọc bằng chứng và quyết định thủ công; thử tạo lại brief sau.'
                                : selected.brief.error === 'LLM_INPUT_BLOCKED'
                                  ? 'Context không đáp ứng kiểm tra an toàn để gửi AI. Bạn vẫn có thể đọc nội dung gốc và quyết định thủ công.'
                                  : selected.brief.error === 'LLM_OUTPUT_REJECTED'
                                    ? 'Brief không vượt qua kiểm tra an toàn hoặc căn cứ. Hãy đối chiếu nội dung gốc và quyết định thủ công.'
                                    : selected.brief.error || selected.brief.status}
                            </p>
                            <button
                              className="threads-secondary-pill"
                              disabled={busy || selected.status === 'CLOSED'}
                              onClick={() =>
                                void action(async () => {
                                  await api('/cases/' + selected.id + '/brief', 'POST');
                                  setSelected(await api('/cases/' + selected.id));
                                })
                              }
                            >
                              <RotateCcw size={15} /> Thử lại
                            </button>
                          </div>
                        )}
                      </div>

                      <div className="threads-card-panel">
                        <h3>Lịch sử brief</h3>
                        {briefHistory.length ? (
                          briefHistory.map((job) => (
                            <details className="threads-details" key={job.id}>
                              <summary>
                                {job.is_current ? 'Hiện hành' : 'Hết hiệu lực'} · {job.status} ·{' '}
                                {date(job.created)}
                              </summary>
                              <p>
                                {job.provider} / {job.model} · {job.prompt_version}
                              </p>
                              <p>{job.result?.summary || job.error || job.status}</p>
                              {job.result && <pre>{JSON.stringify(job.result, null, 2)}</pre>}
                            </details>
                          ))
                        ) : (
                          <p>Chưa có brief.</p>
                        )}
                        <Pager
                          page={page('briefs')}
                          count={briefHistory.length}
                          busy={busy}
                          change={(p) => changePage('briefs', p)}
                        />
                      </div>

                      {selected.status !== 'CLOSED' && (
                        <div className="threads-card-panel threads-decision-box">
                          <h3>Quyết định của moderator</h3>
                          <label className="threads-input-label">
                            Lý do có sẵn
                            <select
                              className="threads-text-input"
                              value={reasonPreset}
                              onChange={(e) => {
                                const id = e.target.value;
                                setReasonPreset(id);
                                setReason(
                                  reasonOptions.find((option) => option.id === id)?.reason ?? '',
                                );
                              }}
                            >
                              <option value="">Tự viết lý do</option>
                              {reasonOptions.map((option) => (
                                <option key={option.id} value={option.id}>
                                  {option.label}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label className="threads-input-label">
                            Nội dung gửi cho tác giả
                            <textarea
                              aria-label="Lý do quyết định"
                              className="threads-textarea threads-decision-draft"
                              value={reason}
                              onChange={(e) => setReason(e.target.value)}
                              placeholder="Tự viết lý do hoặc chọn một mẫu rồi sửa nội dung tại đây…"
                              maxLength={2000}
                            />
                            <span>
                              {decisionReason.length}/2000 ký tự · Có thể sửa toàn bộ nội dung mẫu.
                              Nội dung trong ô này sẽ được gửi cho tác giả, cần ít nhất 5 ký tự.
                            </span>
                          </label>
                          {selectedReason && (
                            <p className="threads-small-muted">
                              Với lý do này, chỉ có thể chọn: {selectedReason.actionLabel}.
                            </p>
                          )}
                          <div className="threads-decision-btn-row">
                            <button
                              aria-label={
                                selected.kind === 'appeal' ? 'Chấp nhận khiếu nại' : 'Duyệt đăng'
                              }
                              className="threads-primary-pill approve-btn"
                              disabled={
                                busy ||
                                !canDecide(selected.kind === 'appeal' ? 'OVERTURNED' : 'APPROVE')
                              }
                              onClick={() =>
                                void decide(selected.kind === 'appeal' ? 'OVERTURNED' : 'APPROVE')
                              }
                            >
                              <Check size={17} />
                              <span>
                                {selected.kind === 'appeal' ? 'Chấp nhận khiếu nại' : 'Duyệt đăng'}
                              </span>
                            </button>
                            <button
                              aria-label={
                                selected.kind === 'appeal' ? 'Giữ quyết định ẩn' : 'Ẩn nội dung'
                              }
                              className="threads-danger-pill"
                              disabled={
                                busy || !canDecide(selected.kind === 'appeal' ? 'UPHELD' : 'HIDE')
                              }
                              onClick={() =>
                                void decide(selected.kind === 'appeal' ? 'UPHELD' : 'HIDE')
                              }
                            >
                              <X size={17} />
                              <span>
                                {selected.kind === 'appeal' ? 'Giữ quyết định ẩn' : 'Ẩn nội dung'}
                              </span>
                            </button>
                            <button
                              className="threads-secondary-pill wide-pill"
                              disabled={busy || !canDecide('REQUEST_MORE_REVIEW')}
                              onClick={() => void decide('REQUEST_MORE_REVIEW')}
                            >
                              Yêu cầu xem xét thêm
                            </button>
                          </div>
                        </div>
                      )}

                      <div className="threads-card-panel">
                        <h3>Lịch sử quyết định</h3>
                        {selected.comment.decisions?.length ? (
                          selected.comment.decisions.map((d: Item) => (
                            <div className="threads-timeline-item" key={d.id}>
                              <strong>{d.action}</strong>
                              <p>{d.reason}</p>
                              <small>{date(d.created)}</small>
                            </div>
                          ))
                        ) : (
                          <p className="threads-small-muted">Chưa có quyết định.</p>
                        )}
                      </div>
                    </section>
                  </div>
                )}
              </div>
            )}

            {/* VIEW: POLICY */}
            {tab === 'policy' && policy && (
              <div className="threads-policy-view">
                <div className="threads-hero-banner">
                  <span className="threads-eyebrow">SHARED PRINCIPLES</span>
                  <h1 className="threads-hero-heading">Quy tắc cộng đồng</h1>
                  <p className="threads-hero-subheading">
                    {policy.name} · Phiên bản {policy.version}
                  </p>
                </div>

                <div className="threads-policy-list">
                  {policy.clauses.map((cl: Item) => (
                    <div className="threads-card-panel threads-policy-clause" key={cl.id}>
                      <span className="threads-clause-badge">{cl.id}</span>
                      <div className="threads-clause-content">
                        <h3>{cl.title}</h3>
                        <p>{cl.text}</p>
                        <div className="threads-tag-row">
                          {cl.labels.map((l: string) => (
                            <span className="threads-tag-pill" key={l}>
                              {l}
                            </span>
                          ))}
                        </div>
                      </div>
                    </div>
                  ))}

                  {user.role === 'admin' && (
                    <div className="threads-card-panel">
                      <h3>Tạo phiên bản policy mới</h3>
                      <p className="threads-small-muted">
                        Mỗi lần lưu tạo phiên bản mới và đánh dấu brief cũ không còn phù hợp. Không
                        sửa lịch sử quyết định.
                      </p>
                      <label className="threads-input-label">
                        Clauses JSON
                        <textarea
                          className="threads-code-editor"
                          aria-label="Policy JSON"
                          value={policyText}
                          onChange={(e) => setPolicyText(e.target.value)}
                        />
                      </label>
                      <button
                        className="threads-primary-pill"
                        disabled={busy}
                        onClick={() =>
                          void action(async () => {
                            await api('/policy', 'POST', {
                              name: policy.name,
                              expected_version: policy.version,
                              clauses: JSON.parse(policyText),
                            });
                            setToast('Đã tạo policy mới.');
                            await refresh();
                          })
                        }
                      >
                        <Plus size={16} />
                        <span>Lưu phiên bản mới</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* VIEW: NOTIFICATIONS */}
            {tab === 'notifications' && (
              <div className="threads-feed-view">
                <AccountHistory
                  call={api}
                  version={accountModeration?.restriction?.version}
                  onChange={() => void refresh()}
                />
                <div className="threads-hero-banner with-action">
                  <div>
                    <span className="threads-eyebrow">YOUR UPDATES</span>
                    <h1 className="threads-hero-heading">Thông báo</h1>
                  </div>
                  <button
                    className="threads-secondary-pill"
                    onClick={() =>
                      void action(async () => {
                        await api('/notifications/read', 'POST');
                        await refresh();
                      })
                    }
                  >
                    Đánh dấu đã đọc
                  </button>
                </div>

                <div className="threads-feed-list">
                  {notifications.length ? (
                    notifications.map((n) => (
                      <div
                        className={'threads-notification-card ' + (!n.read ? 'is-unread' : '')}
                        key={n.id}
                      >
                        <div className="threads-notif-icon">
                          <Bell size={18} />
                        </div>
                        <div className="threads-notif-body">
                          <p>{n.message}</p>
                          <small>{date(n.created)}</small>
                          <button
                            className="threads-subtle-link"
                            disabled={busy}
                            onClick={() => void openOwnComment(n.comment_id)}
                          >
                            Xem bình luận
                          </button>
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="threads-empty-card">
                      <Bell size={32} />
                      <h3>Bạn chưa có thông báo nào</h3>
                    </div>
                  )}
                </div>
                <Pager
                  page={page('notifications')}
                  count={notifications.length}
                  busy={busy}
                  change={(p) => changePage('notifications', p)}
                />
              </div>
            )}

            {tab === 'system-alerts' && user.role === 'admin' && (
              <div className="threads-feed-view">
                <div className="threads-hero-banner">
                  <span className="threads-eyebrow">ADMIN</span>
                  <h1 className="threads-hero-heading">Cảnh báo hệ thống</h1>
                </div>
                <div className="threads-feed-list">
                  {adminAlerts.length ? (
                    adminAlerts.map((a) => (
                      <article
                        className={`admin-alert-card severity-${String(a.severity).toLowerCase()}`}
                        key={a.id}
                      >
                        <div>
                          <strong>{a.title}</strong>
                          <span className="admin-alert-severity">
                            {a.severity} · {a.count} lần
                          </span>
                        </div>
                        <p>{a.message}</p>
                        {a.hint && <small>{a.hint}</small>}
                        <small>{date(a.last_seen)}</small>
                        {!a.acknowledged_at && (
                          <button
                            className="threads-secondary-pill"
                            onClick={() => void acknowledgeAdminAlert(a)}
                          >
                            Đã xem
                          </button>
                        )}
                      </article>
                    ))
                  ) : (
                    <div className="threads-empty-card">
                      <Bell size={32} />
                      <h3>Chưa có cảnh báo hệ thống</h3>
                    </div>
                  )}
                </div>
              </div>
            )}
            {/* VIEW: AUDIT LOG */}
            {tab === 'audit' && user.role === 'admin' && (
              <div className="threads-review-view">
                <div className="threads-hero-banner">
                  <span className="threads-eyebrow">ACCOUNTABILITY</span>
                  <h1 className="threads-hero-heading">Lịch sử hệ thống</h1>
                  <p className="threads-hero-subheading">
                    Tra cứu lịch sử theo người xử lý, sự kiện và lý do.
                  </p>
                </div>

                <div className="threads-review-toolbar">
                  <input
                    aria-label="Lọc audit theo actor"
                    placeholder="Actor ID"
                    value={auditActor}
                    onChange={(e) => {
                      setAuditActor(e.target.value);
                      changePage('audit', 0);
                    }}
                  />
                  <input
                    aria-label="Lọc audit theo sự kiện"
                    placeholder="Sự kiện"
                    value={auditEvent}
                    onChange={(e) => {
                      setAuditEvent(e.target.value);
                      changePage('audit', 0);
                    }}
                  />
                  <input
                    aria-label="Tìm lý do trong audit"
                    placeholder="Lý do xử lý"
                    value={auditQuery}
                    onChange={(e) => {
                      setAuditQuery(e.target.value);
                      changePage('audit', 0);
                    }}
                  />
                </div>
                <div className="threads-table-wrapper">
                  <table className="threads-table">
                    <thead>
                      <tr>
                        <th>Thời gian</th>
                        <th>Sự kiện</th>
                        <th>Chi tiết</th>
                      </tr>
                    </thead>
                    <tbody>
                      {audit.map((a) => (
                        <tr key={a.id}>
                          <td className="threads-time-cell">{date(a.created)}</td>
                          <td>
                            <strong>{a.event}</strong>
                            <small>{a.actor_id || 'System'}</small>
                          </td>
                          <td>
                            <details className="threads-details">
                              <summary>{a.object_id.slice(0, 8)} · Xem dữ liệu</summary>
                              <pre>{JSON.stringify(a.details, null, 2)}</pre>
                            </details>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager
                  page={page('audit')}
                  count={audit.length}
                  busy={busy}
                  change={(p) => changePage('audit', p)}
                />
              </div>
            )}
          </div>
        </main>
      </div>

      {activePost && (
        <Conversation
          moderation={moderation}
          initial={activePost}
          user={user}
          onToast={setToast}
          onChange={postChanged}
          onNavigate={openPost}
          onClose={closePost}
        />
      )}
      {/* 4. CREATE POST MODAL */}
      {canReview && spamTarget && (
        <SpamWorkspace
          key={spamTarget.user_id + ':' + (spamTarget.id || '')}
          call={api}
          initialUserId={spamTarget.user_id}
          initialAlertId={spamTarget.id}
          initialAction={spamTarget.action}
          onClose={() => {
            setSpamTarget(null);
            void refresh();
          }}
          onReview={(item) => {
            setSpamTarget(null);
            nav('review');
            setReviewPane('content');
            void openCase(item);
          }}
        />
      )}
      {canReview && directHide && (
        <DirectHideDialog
          key={directHide.id}
          comment={directHide}
          loadPolicy={() => api('/policy')}
          onClose={() => setDirectHide(null)}
          onHide={async (reason) => {
            await api('/comments/' + directHide.id + '/moderate', 'POST', { reason });
            setDirectHide(null);
            setToast('Đã ẩn nội dung và gửi lý do cho tác giả.');
            await refresh();
          }}
        />
      )}
      {composeModalOpen && (
        <div className="threads-modal-overlay" onClick={() => !busy && setComposeModalOpen(false)}>
          <div
            className="threads-compose-modal"
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-labelledby="compose-title"
            ref={composePanel}
            tabIndex={-1}
          >
            {/* Modal Header */}
            <div className="threads-compose-header">
              <button
                type="button"
                className="threads-modal-cancel-btn"
                disabled={busy}
                onClick={() => setComposeModalOpen(false)}
              >
                Hủy
              </button>
              <h3 id="compose-title" className="threads-compose-title">
                Bài viết mới
              </h3>
              <button
                type="button"
                className="icon-btn threads-compose-close-btn"
                onClick={() => setComposeModalOpen(false)}
                aria-label="Đóng"
                disabled={busy}
              >
                <X size={20} />
              </button>
            </div>

            {/* Editor Area */}
            <div className="threads-compose-body">
              <div className="threads-compose-avatar-col">
                <div className="threads-avatar">{user.name[0].toUpperCase()}</div>
              </div>

              <div className="threads-compose-input-col">
                <div className="threads-compose-user-row">
                  <span className="threads-compose-name">{user.name}</span>
                  <div className="threads-topic-pill">
                    <select
                      className="threads-topic-select"
                      value={topic}
                      onChange={(e) => setTopic(e.target.value)}
                    >
                      <option value="General discussion">General discussion</option>
                      <option value="Ý tưởng mới">Ý tưởng mới</option>
                      <option value="Góp ý cộng đồng">Góp ý cộng đồng</option>
                      <option value="Chia sẻ kiến thức">Chia sẻ kiến thức</option>
                    </select>
                  </div>
                </div>

                <textarea
                  ref={textareaRef}
                  className="threads-seamless-textarea"
                  aria-label="Bình luận mới"
                  placeholder="Có gì mới? / What's new?"
                  maxLength={1000}
                  value={text}
                  onChange={handleTextareaChange}
                  autoFocus
                  rows={3}
                />

                <div className="threads-compose-advisory-row">
                  <span className="threads-char-count">{text.length}/1000</span>
                  <span className="threads-advisory-note">
                    Bình luận được phân tích trước khi đăng
                  </span>
                </div>
              </div>
            </div>

            {/* Modal Footer */}
            <div className="threads-compose-footer">
              <div className="threads-accessory-icons">
                <button type="button" className="threads-accessory-btn" title="Đính kèm hình ảnh">
                  <ImageIcon size={19} />
                </button>
                <button type="button" className="threads-accessory-btn" title="Biểu tượng cảm xúc">
                  <Smile size={19} />
                </button>
                <button type="button" className="threads-accessory-btn" title="Thẻ chủ đề">
                  <Hash size={19} />
                </button>
                <button type="button" className="threads-accessory-btn" title="Tùy chọn tương tác">
                  <SlidersHorizontal size={19} />
                </button>
              </div>

              <button
                aria-label="Đăng"
                className="threads-post-action-btn"
                disabled={busy || !text.trim()}
                onClick={() => void postComment()}
              >
                {busy ? 'Đang gửi…' : 'Đăng'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 5. REPORT / APPEAL MODAL */}
      {modal && ['report', 'appeal'].includes(modal.type) && (
        <div className="threads-modal-overlay" onClick={() => !busy && setModal(null)}>
          <form
            className="threads-simple-dialog"
            ref={reasonPanel}
            role="dialog"
            aria-modal="true"
            aria-labelledby="reason-title"
            tabIndex={-1}
            onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              void action(async () => {
                await api('/comments/' + modal.comment.id + '/' + modal.type, 'POST', {
                  reason: form.get('reason'),
                });
                setModal(null);
                setToast('Đã gửi yêu cầu xem xét.');
                await refresh();
              });
            }}
          >
            <div className="threads-dialog-header">
              <h2 id="reason-title">
                {modal.type === 'appeal' ? 'Gửi khiếu nại' : 'Báo cáo bình luận'}
              </h2>
              <button
                type="button"
                className="icon-btn push"
                aria-label="Đóng"
                disabled={busy}
                onClick={() => setModal(null)}
              >
                <X size={20} />
              </button>
            </div>

            <blockquote className="threads-dialog-quote">{modal.comment.text}</blockquote>

            <label className="threads-input-label">
              Lý do
              <textarea
                name="reason"
                className="threads-textarea"
                required
                minLength={5}
                maxLength={2000}
                placeholder="Giúp moderator hiểu vấn đề cần xem xét…"
                rows={4}
              />
            </label>

            {error && <p className="threads-auth-error">{error}</p>}

            <button className="threads-primary-pill wide-pill" disabled={busy}>
              <span>Gửi yêu cầu</span>
              <Send size={16} />
            </button>
          </form>
        </div>
      )}

      {adminAlertPopup && user.role === 'admin' && (
        <div className="threads-modal-overlay admin-alert-overlay">
          <section
            className="threads-simple-dialog admin-alert-dialog"
            role="alertdialog"
            aria-modal="true"
          >
            <span className="admin-alert-severity">
              CẢNH BÁO NGHIÊM TRỌNG · {adminAlertPopup.count} lần
            </span>
            <h2>{adminAlertPopup.title}</h2>
            <p>{adminAlertPopup.message}</p>
            {adminAlertPopup.hint && <small>{adminAlertPopup.hint}</small>}
            <div className="admin-alert-actions">
              <button
                className="threads-secondary-pill"
                onClick={() => {
                  setAdminAlertPopup(null);
                  nav('system-alerts');
                }}
              >
                Xem chi tiết
              </button>
              <button
                className="threads-primary-pill"
                onClick={() => void acknowledgeAdminAlert(adminAlertPopup)}
              >
                Đã xem
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
