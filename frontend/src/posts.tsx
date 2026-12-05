import React, { useEffect, useRef, useState } from 'react';
import {
  ShieldCheck,
  Bookmark,
  UserRound,
  X,
  RotateCcw,
  Flag,
  Send,
  Heart,
  MessageCircle,
  Repeat2,
  Share2,
  MoreHorizontal,
  Trash2,
  ArrowLeft,
} from 'lucide-react';
import { api, type Item } from './api';
import { Badge, Pager, date } from './ui';

export type PostModerationActions = {
  hide: (comment: Item) => void;
  account: (comment: Item) => void;
};

export function ThreadCard({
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

export function Conversation({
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
