import React, { useEffect, useState, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import {
    ShieldCheck, LayoutDashboard, MessageSquare, ClipboardList, BookOpen,
    History, Bell, LogOut, ArrowUpRight, Plus, Search, Check, X, RotateCcw,
    Flag, Send, Sparkles, ChevronRight, Activity, Users, Menu,
    Heart, MessageCircle, Repeat2, Share2, MoreHorizontal, Image as ImageIcon,
    Smile, Hash, SlidersHorizontal, ChevronDown
} from 'lucide-react';
import './style.css';

type Item = Record<string, any>;

async function api(path: string, method = 'GET', body?: unknown, headers: Record<string, string> = {}) {
    const r = await fetch('/api' + path, {
        method,
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...headers },
        body: body === undefined ? undefined : JSON.stringify(body)
    });
    const data = await r.json();
    if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
    return data;
}

const labels = ['toxic', 'severe_toxic', 'obscene', 'threat', 'insult', 'identity_hate'];
const statusLabel: Record<string, string> = {
    PUBLISHED: 'Đã đăng',
    HELD: 'Tạm giữ',
    HIDDEN: 'Đã ẩn',
    UNANALYZED: 'Chờ phân tích',
    PENDING_ANALYSIS: 'Đang phân tích',
    UNDER_REVIEW: 'Đang xem xét',
    NEEDS_MORE_REVIEW: 'Cần xem xét thêm',
    APPEALED: 'Đang khiếu nại',
    OPEN: 'Chờ xử lý',
    CLOSED: 'Đã đóng'
};

const date = (v: number) =>
    new Date(v * 1000).toLocaleString('vi-VN', {
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit'
    });

function Badge({ value }: { value: string }) {
    return <span className={'threads-badge ' + value.toLowerCase()}>{statusLabel[value] || value}</span>;
}

function Pager({ page, count, size = 50, busy, change }: { page: number; count: number; size?: number; busy: boolean; change: (page: number) => void }) {
    return <nav className="threads-pagination" aria-label="Phân trang">
        <button className="threads-secondary-pill" disabled={busy || page === 0} onClick={() => change(page - 1)}>Trang trước</button>
        <span>Trang {page + 1}</span>
        <button className="threads-secondary-pill" disabled={busy || count < size} onClick={() => change(page + 1)}>Trang sau</button>
    </nav>;
}

function ThreadCard({
    c,
    own = false,
    user,
    onReport,
    onAppeal,
    onToast,
    onLikeToggle
}: {
    c: Item;
    own?: boolean;
    user: Item | null;
    onReport?: (c: Item) => void;
    onAppeal?: (c: Item) => void;
    onToast?: (msg: string) => void;
    onLikeToggle?: (commentId: string, liked: boolean, count: number) => void;
}) {
    const [liked, setLiked] = useState(() => Boolean(c.liked_by_me));
    const [likeCount, setLikeCount] = useState<number>(() => Number(c.likes_count) || 0);
    const [menuOpen, setMenuOpen] = useState(false);
    const [copied, setCopied] = useState(false);
    const [liking, setLiking] = useState(false);

    useEffect(() => {
        setLiked(Boolean(c.liked_by_me));
        setLikeCount(Number(c.likes_count) || 0);
    }, [c.liked_by_me, c.likes_count]);

    const toggleLike = async () => {
        if (!user) {
            onToast?.('Vui lòng đăng nhập để thích bài viết.');
            return;
        }
        if (liking) return;
        const prevLiked = liked;
        const prevCount = likeCount;
        const nextLiked = !prevLiked;
        const nextCount = Math.max(0, prevCount + (nextLiked ? 1 : -1));

        setLiked(nextLiked);
        setLikeCount(nextCount);
        setLiking(true);

        try {
            const res = await api('/comments/' + c.id + '/like', 'POST');
            if (res && typeof res.liked === 'boolean') {
                setLiked(res.liked);
                setLikeCount(res.likes_count);
                onLikeToggle?.(c.id, res.liked, res.likes_count);
            }
        } catch (e) {
            setLiked(prevLiked);
            setLikeCount(prevCount);
            onToast?.((e as Error).message || 'Không thể cập nhật lượt thích.');
        } finally {
            setLiking(false);
        }
    };

    const copyPost = () => {
        if (navigator.clipboard) {
            void navigator.clipboard.writeText(c.text);
            setCopied(true);
            onToast?.('Đã sao chép nội dung bài viết.');
            setTimeout(() => setCopied(false), 2000);
        }
        setMenuOpen(false);
    };

    return (
        <article className="threads-post-card">
            <div className="threads-post-aside">
                <div className="threads-avatar">
                    {(c.author || 'U').slice(0, 1).toUpperCase()}
                </div>
            </div>

            <div className="threads-post-body">
                <div className="threads-post-header">
                    <div className="threads-author-meta">
                        <span className="threads-author-name">{c.author}</span>
                        <span className="threads-meta-dot">·</span>
                        <span className="threads-post-time">{date(c.created)}</span>
                    </div>

                    <div className="threads-header-right">
                        {(own || c.status !== 'PUBLISHED') && <Badge value={c.status} />}
                        <div className="threads-context-menu-wrapper">
                            <button
                                className="icon-btn threads-menu-trigger"
                                aria-label="Tùy chọn"
                                onClick={() => setMenuOpen(!menuOpen)}
                            >
                                <MoreHorizontal size={17} />
                            </button>
                            {menuOpen && (
                                <div className="threads-dropdown-box" onClick={() => setMenuOpen(false)}>
                                    <button className="threads-dropdown-item" onClick={copyPost}>
                                        <Share2 size={14} />
                                        <span>{copied ? 'Đã sao chép' : 'Sao chép nội dung'}</span>
                                    </button>
                                    {!own && user && c.author_id !== user.id && (
                                        <button className="threads-dropdown-item danger-item" onClick={() => onReport?.(c)}>
                                            <Flag size={14} />
                                            <span>Báo cáo bài viết</span>
                                        </button>
                                    )}
                                    {own && c.status === 'HIDDEN' && (
                                        <button className="threads-dropdown-item" onClick={() => onAppeal?.(c)}>
                                            <RotateCcw size={14} />
                                            <span>Khiếu nại quyết định</span>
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
                        className={`threads-action-btn ${liked ? 'is-liked' : ''}`}
                        onClick={toggleLike}
                        title="Thích"
                    >
                        <Heart size={18} fill={liked ? '#FF3040' : 'none'} color={liked ? '#FF3040' : 'currentColor'} />
                        <span className="threads-action-count">{likeCount}</span>
                    </button>
                    <button className="threads-action-btn" title="Bình luận" onClick={() => onToast?.('Tính năng trả lời đang được hoàn thiện.')}>
                        <MessageCircle size={18} />
                        <span className="threads-action-count">0</span>
                    </button>
                    <button className="threads-action-btn" title="Đăng lại" onClick={copyPost}>
                        <Repeat2 size={18} />
                    </button>
                    <button className="threads-action-btn" title="Chia sẻ" onClick={copyPost}>
                        <Share2 size={18} />
                    </button>

                    <div className="threads-actions-push">
                        {!own && user && c.author_id !== user.id && (
                            <button className="threads-subtle-link" onClick={() => onReport?.(c)}>
                                <Flag size={13} />
                                <span>Báo cáo</span>
                            </button>
                        )}
                        {own && c.status === 'HIDDEN' && (
                            <button className="threads-subtle-link appeal-link" onClick={() => onAppeal?.(c)}>
                                <RotateCcw size={13} />
                                <span>Khiếu nại</span>
                            </button>
                        )}
                    </div>
                </div>

                {own && c.decisions?.length > 0 && (
                    <div className="threads-decision-note">
                        <strong>Quyết định gần nhất</strong>
                        <p>{c.decisions.at(-1).action} · {c.decisions.at(-1).reason}</p>
                    </div>
                )}
            </div>
        </article>
    );
}

function App() {
    const [user, setUser] = useState<Item | null>(null);
    const [ready, setReady] = useState(false);
    const [health, setHealth] = useState<Item>({});
    const [tab, setTab] = useState('community');
    const [error, setError] = useState('');
    const [toast, setToast] = useState('');
    const [busy, setBusy] = useState(false);

    const [feed, setFeed] = useState<Item[]>([]);
    const [mine, setMine] = useState<Item[]>([]);
    const [favorites, setFavorites] = useState<Item[]>([]);
    const [cases, setCases] = useState<Item[]>([]);
    const [selected, setSelected] = useState<Item | null>(null);
    const [stats, setStats] = useState<Item>({});
    const [policy, setPolicy] = useState<Item | null>(null);
    const [notifications, setNotifications] = useState<Item[]>([]);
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
    const [search, setSearch] = useState('');
    const [feedSearch, setFeedSearch] = useState('');
    const [queueType, setQueueType] = useState('open');
    const [modal, setModal] = useState<Item | null>(null);
    const [policyText, setPolicyText] = useState('');

    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [name, setName] = useState('');
    const [register, setRegister] = useState(false);
    const [menu, setMenu] = useState(false);

    const [composeModalOpen, setComposeModalOpen] = useState(false);
    const textareaRef = useRef<HTMLTextAreaElement>(null);
    const pendingSubmission = useRef<{ user: string; text: string; key: string } | null>(null);
    const submitting = useRef(false);
    const page = (key: string) => pages[key] || 0;
    const changePage = (key: string, value: number) => setPages(prev => ({ ...prev, [key]: value }));
    const pageQuery = (key: string) => `offset=${page(key) * 50}&limit=50`;

    const canReview = user && ['admin', 'moderator'].includes(user.role);

    useEffect(() => {
        Promise.all([
            api('/auth/me').then(setUser).catch(() => { }),
            api('/health').then(setHealth).catch(() => { })
        ]).finally(() => setReady(true));
    }, []);

    useEffect(() => {
        if (toast) {
            const t = setTimeout(() => setToast(''), 4500);
            return () => clearTimeout(t);
        }
    }, [toast]);

    async function refresh() {
        const tasks = [
            api('/comments').then(setFeed),
            api('/policy').then(p => {
                setPolicy(p);
                setPolicyText(JSON.stringify(p.clauses, null, 2));
            })
        ];
        if (user) tasks.push(
            api('/comments/mine?' + pageQuery('mine') + '&status=' + encodeURIComponent(mineStatus) + '&q=' + encodeURIComponent(mineQuery)).then(setMine),
            api('/comments/favorites').then(setFavorites),
            api('/notifications?' + pageQuery('notifications')).then(setNotifications)
        );
        if (user && ownDetail) tasks.push(api('/comments/' + ownDetail.id).then(setOwnDetail));
        if (canReview) tasks.push(api('/stats').then(setStats), api('/cases?status=' + queueType + '&' + pageQuery('cases') + '&q=' + encodeURIComponent(search) + (priority ? '&priority=' + priority : '')).then(setCases));
        if (user?.role === 'admin') tasks.push(api('/audit?' + pageQuery('audit') + '&q=' + encodeURIComponent(auditQuery) + '&actor_id=' + encodeURIComponent(auditActor) + '&event=' + encodeURIComponent(auditEvent)).then(setAudit));

        const results = await Promise.allSettled(tasks);
        const failed = results.find(r => r.status === 'rejected');
        if (failed?.status === 'rejected') setError(failed.reason.message);
    }

    useEffect(() => {
        const timer = setTimeout(() => { if (ready) void refresh(); }, 200);
        return () => clearTimeout(timer);
    }, [ready, user?.id, queueType, pages, search, priority, mineQuery, mineStatus, auditQuery, auditActor, auditEvent]);

    useEffect(() => {
        setOwnDetail(null); setSelected(null); setPages({});
        pendingSubmission.current = null;
    }, [user?.id]);

    useEffect(() => {
        if (!selected) { setBriefHistory([]); return; }
        let alive = true;
        api('/cases/' + selected.id + '/briefs?' + pageQuery('briefs'))
            .then(result => { if (alive) setBriefHistory(result); })
            .catch(e => { if (alive) setError(e.message); });
        return () => { alive = false; };
    }, [selected?.id, selected?.context_version, selected?.brief?.status, pages.briefs]);

    useEffect(() => {
        if (!selected || selected.status === 'CLOSED') return;
        let alive = true;
        const t = setInterval(() => {
            api('/cases/' + selected.id)
                .then(c => {
                    if (!alive) return;
                    if (c.version !== selected.version) {
                        setError('Case đã được cập nhật bởi thao tác khác. Quay lại hàng đợi và mở lại case trước khi quyết định.');
                        return;
                    }
                    setSelected(c);
                })
                .catch(e => {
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

    function nav(t: string) {
        setTab(t);
        setSelected(null);
        setOwnDetail(null);
        setError('');
        setMenu(false);
        void refresh();
    }

    async function openCase(c: Item) {
        await action(async () => {
            const result = await api('/cases/' + c.id + '/open', 'POST');
            setSelected(result);
            changePage('briefs', 0);
            setReason('');
        });
    }

    async function decide(value: string) {
        await action(async () => {
            if (!selected) return;
            await api('/cases/' + selected.id + '/decision', 'POST', {
                action: value,
                reason,
                expected_version: selected.version
            });
            setSelected(null);
            setReason('');
            setToast('Đã lưu quyết định và thông báo cho tác giả.');
            await refresh();
        });
    }

    async function postComment() {
        if (submitting.current || !user) return;
        submitting.current = true;
        await action(async () => {
            const value = text.trim();
            if (!pendingSubmission.current || pendingSubmission.current.user !== user.id || pendingSubmission.current.text !== value) {
                pendingSubmission.current = { user: user.id, text: value, key: crypto.randomUUID() };
            }
            const c = await api('/comments', 'POST', { text: value, language: 'en' }, { 'Idempotency-Key': pendingSubmission.current.key });
            pendingSubmission.current = null;
            setText('');
            setComposeModalOpen(false);
            setToast(c.status === 'PUBLISHED' ? 'Bình luận của bạn đã được đăng.' : 'Đã lưu bình luận và chuyển đến hàng đợi kiểm duyệt.');
            await refresh();
        });
        submitting.current = false;
    }

    async function openOwnComment(id: string) {
        await action(async () => {
            const c = await api('/comments/' + id);
            setOwnDetail(c); setTab('mine'); setSelected(null);
        });
    }

    const handleLikeToggle = (commentId: string, liked: boolean, count: number) => {
        setFeed(prev => prev.map(item => item.id === commentId ? { ...item, liked_by_me: liked, likes_count: count } : item));
        setMine(prev => prev.map(item => item.id === commentId ? { ...item, liked_by_me: liked, likes_count: count } : item));
        setFavorites(prev => {
            if (!liked) {
                return prev.filter(item => item.id !== commentId);
            } else {
                const existing = prev.find(item => item.id === commentId);
                if (existing) {
                    return prev.map(item => item.id === commentId ? { ...item, liked_by_me: liked, likes_count: count } : item);
                }
                const found = feed.find(item => item.id === commentId) || mine.find(item => item.id === commentId);
                if (found) {
                    return [{ ...found, liked_by_me: true, likes_count: count }, ...prev];
                }
                return prev;
            }
        });
    };

    const navigation = [
        { id: 'community', icon: MessageSquare, name: 'Cộng đồng' },
        { id: 'mine', icon: ClipboardList, name: 'Bình luận của tôi' },
        { id: 'favorites', icon: Heart, name: 'Yêu thích' },
        ...(canReview
            ? [
                { id: 'overview', icon: LayoutDashboard, name: 'Tổng quan' },
                { id: 'review', icon: ShieldCheck, name: 'Kiểm duyệt' }
            ]
            : []),
        { id: 'policy', icon: BookOpen, name: 'Quy tắc cộng đồng' },
        ...(user?.role === 'admin' ? [{ id: 'audit', icon: History, name: 'Lịch sử hệ thống' }] : [])
    ];

    const filteredFeed = feed.filter(c =>
        feedSearch ? c.text.toLowerCase().includes(feedSearch.toLowerCase()) || c.author.toLowerCase().includes(feedSearch.toLowerCase()) : true
    );

    const handleTextareaChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
        setText(e.target.value);
        if (textareaRef.current) {
            textareaRef.current.style.height = 'auto';
            textareaRef.current.style.height = Math.min(textareaRef.current.scrollHeight, 260) + 'px';
        }
    };

    if (!ready) {
        return (
            <div className="threads-splash">
                <div className="threads-splash-logo">
                    <ShieldCheck size={44} strokeWidth={2.2} />
                </div>
                <p>Đang mở SafeSpace…</p>
            </div>
        );
    }

    if (!user) {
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
                        <span className="threads-auth-eyebrow">THOUGHTFUL CONVERSATIONS START HERE</span>
                        <h2 className="threads-auth-heading">{register ? 'Tạo tài khoản' : 'Chào mừng trở lại'}</h2>
                        <p className="threads-auth-desc">
                            {register ? 'Tham gia những cuộc thảo luận có ý nghĩa và tôn trọng.' : 'Đăng nhập để tham gia cộng đồng của bạn.'}
                        </p>

                        <form
                            className="threads-auth-form"
                            onSubmit={e => {
                                e.preventDefault();
                                void action(async () => {
                                    setUser(
                                        await api('/auth/' + (register ? 'register' : 'login'), 'POST', {
                                            email,
                                            password,
                                            ...(register ? { name } : {})
                                        })
                                    );
                                    setPassword('');
                                });
                            }}
                        >
                            {register && (
                                <label className="threads-input-label">
                                    Họ và tên
                                    <input
                                        className="threads-text-input"
                                        required
                                        value={name}
                                        onChange={e => setName(e.target.value)}
                                        minLength={2}
                                        placeholder="Nguyễn Văn A"
                                    />
                                </label>
                            )}
                            <label className="threads-input-label">
                                Email
                                <input
                                    className="threads-text-input"
                                    type="email"
                                    required
                                    placeholder="you@example.com"
                                    value={email}
                                    onChange={e => setEmail(e.target.value)}
                                />
                            </label>
                            <label className="threads-input-label">
                                Mật khẩu
                                <input
                                    className="threads-text-input"
                                    type="password"
                                    required
                                    value={password}
                                    onChange={e => setPassword(e.target.value)}
                                    placeholder="Nhập mật khẩu"
                                    minLength={register ? 10 : 1}
                                />
                            </label>

                            {error && (
                                <div className="threads-auth-error" role="alert">
                                    {error}
                                </div>
                            )}

                            <button
                                aria-label={busy ? 'Đang xử lý…' : register ? 'Tạo tài khoản' : 'Đăng nhập'}
                                className="threads-primary-pill wide-pill"
                                disabled={busy}
                            >
                                <span>{busy ? 'Đang xử lý…' : register ? 'Tạo tài khoản' : 'Đăng nhập'}</span>
                                <ArrowUpRight size={17} />
                            </button>
                        </form>

                        <button
                            type="button"
                            className="threads-switch-auth-btn"
                            onClick={() => {
                                if (health.registration_enabled !== false) setRegister(!register);
                                setError('');
                            }}
                        >
                            {health.registration_enabled === false ? 'Đăng ký công khai hiện đang tắt' : register ? 'Đã có tài khoản? Đăng nhập' : 'Chưa có tài khoản? Đăng ký'}
                        </button>

                        {health.ml_mode === 'demo' && (
                            <div className="threads-demo-login-box">
                                <span className="demo-tag">Bản chạy thử local</span>
                                <p>AI đang ở chế độ demo. Chọn nhanh tài khoản để đăng nhập thử nghiệm:</p>
                                <div className="threads-demo-roles">
                                    {['author', 'moderator', 'admin'].map(r => (
                                        <button
                                            key={r}
                                            type="button"
                                            className="threads-role-chip"
                                            onClick={() => {
                                                setEmail(r + '@safespace.local');
                                                setPassword('LocalDemo-ChangeMe42!');
                                            }}
                                        >
                                            {r}
                                        </button>
                                    ))}
                                </div>
                            </div>
                        )}
                    </div>

                    <div className="threads-auth-footer-tag">
                        SAFESPACE / NHÓM 4 / CHỦ ĐỀ 2 · THREADS DARK THEME
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="threads-app">
            {/* 1. LEFT SIDEBAR (Navigation) */}
            <aside className={'threads-sidebar ' + (menu ? 'show' : '')}>
                <div className="threads-sidebar-top">
                    {/* Brand / Logo */}
                    <div className="threads-brand" onClick={() => nav('community')}>
                        <div className="threads-brand-icon">
                            <ShieldCheck size={28} strokeWidth={2.4} />
                        </div>
                        <span className="threads-brand-text">SafeSpace</span>
                    </div>

                    {/* Navigation Stack */}
                    <nav className="threads-nav-stack">
                        {navigation.map(n => {
                            const Icon = n.icon;
                            const isActive = tab === n.id;
                            return (
                                <button
                                    key={n.id}
                                    aria-label={n.name}
                                    className={'threads-nav-button ' + (isActive ? 'active' : '')}
                                    onClick={() => nav(n.id)}
                                >
                                    <div className="threads-nav-icon-wrap">
                                        <Icon size={22} strokeWidth={isActive ? 2.5 : 2} />
                                        {n.id === 'review' && stats.open_cases > 0 && (
                                            <span className="threads-nav-badge">{stats.open_cases}</span>
                                        )}
                                        {n.id === 'notifications' && notifications.some(x => !x.read) && (
                                            <span className="threads-nav-dot" />
                                        )}
                                    </div>
                                    <span className="threads-nav-label">{n.name}</span>
                                </button>
                            );
                        })}

                        {/* Direct Create Post Button in Nav */}
                        <button
                            className="threads-nav-compose-trigger"
                            onClick={() => setComposeModalOpen(true)}
                            title="Tạo bài viết mới"
                        >
                            <Plus size={20} strokeWidth={2.5} />
                            <span className="threads-nav-label">Tạo bài viết</span>
                        </button>
                    </nav>
                </div>

                {/* Left Sidebar Bottom User Section */}
                <div className="threads-sidebar-bottom">
                    <div className="threads-user-pill">
                        <div className="threads-avatar">{user.name[0].toUpperCase()}</div>
                        <div className="threads-user-details">
                            <span className="threads-user-name">{user.name}</span>
                            <span className="threads-user-role">@{user.email.split('@')[0]} · {user.role}</span>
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
                                {tab === 'community' ? 'Dành cho bạn' : (navigation.find(n => n.id === tab)?.name || 'SafeSpace')}
                            </h2>
                        </div>

                        <div className="threads-feed-header-right">
                            <button
                                aria-label="Thông báo"
                                className={`icon-btn threads-bell-btn ${notifications.some(n => !n.read) ? 'has-unread' : ''}`}
                                onClick={() => nav('notifications')}
                                title="Thông báo"
                            >
                                <Bell size={20} />
                                {notifications.some(n => !n.read) && <i className="threads-bell-dot" />}
                            </button>
                        </div>
                    </header>

                    {/* Alerts / Toasts */}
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

                    {/* VIEW: COMMUNITY FEED */}
                    {tab === 'community' && (
                        <div className="threads-feed-view">
                            {feedSearch && (
                                <div className="threads-search-active-bar">
                                    <span>Tìm kiếm: <b>"{feedSearch}"</b> ({filteredFeed.length} kết quả)</span>
                                    <button className="threads-clear-search-btn" onClick={() => setFeedSearch('')}>
                                        Xóa lọc
                                    </button>
                                </div>
                            )}

                            {/* THREADS FEED FRAME (KHUNG CỐ ĐỊNH NHƯ THREADS) */}
                            <div className="threads-feed-frame">
                                {/* Quick Composer Bar ("What's new?" / Cố định trên đầu khung) */}
                                <div
                                    className="threads-quick-composer-bar"
                                    onClick={() => setComposeModalOpen(true)}
                                    role="button"
                                    tabIndex={0}
                                    onKeyDown={e => {
                                        if (e.key === 'Enter' || e.key === ' ') setComposeModalOpen(true);
                                    }}
                                >
                                    <div className="threads-avatar">{user.name[0].toUpperCase()}</div>
                                    <div className="threads-composer-placeholder">
                                        Có gì mới?
                                    </div>
                                    <button
                                        className="threads-quick-post-pill"
                                        type="button"
                                        onClick={e => {
                                            e.stopPropagation();
                                            setComposeModalOpen(true);
                                        }}
                                    >
                                        Đăng
                                    </button>
                                </div>

                                {/* Post List inside frame */}
                                <div className="threads-feed-list">
                                    {filteredFeed.length ? (
                                        filteredFeed.map(c => (
                                            <ThreadCard
                                                key={c.id}
                                                c={c}
                                                user={user}
                                                onReport={comment => setModal({ type: 'report', comment })}
                                                onAppeal={comment => setModal({ type: 'appeal', comment })}
                                                onToast={setToast}
                                                onLikeToggle={handleLikeToggle}
                                            />
                                        ))
                                    ) : (
                                        <div className="threads-empty-card">
                                            <MessageSquare size={36} />
                                            <h3>Chưa có bài viết nào</h3>
                                            <p>
                                                {feedSearch
                                                    ? 'Không tìm thấy bài viết khớp với từ khóa tìm kiếm.'
                                                    : 'Hãy là người đầu tiên bắt đầu một cuộc trò chuyện tôn trọng!'}
                                            </p>
                                        </div>
                                    )}
                                </div>
                            </div>
                        </div>
                    )}

                    {/* VIEW: MINE */}
                    {tab === 'mine' && (
                        <div className="threads-feed-view">
                            <div className="threads-review-toolbar">
                                <input aria-label="Tìm bình luận của tôi" placeholder="Tìm nội dung…" value={mineQuery} onChange={e => { setMineQuery(e.target.value); changePage('mine', 0); setOwnDetail(null); }} />
                                <select aria-label="Trạng thái bình luận" value={mineStatus} onChange={e => { setMineStatus(e.target.value); changePage('mine', 0); setOwnDetail(null); }}>
                                    <option value="">Tất cả trạng thái</option>
                                    {Object.entries(statusLabel).filter(([key]) => !['OPEN', 'CLOSED'].includes(key)).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                                </select>
                            </div>
                            {ownDetail && <div className="threads-card-panel">
                                <button className="threads-subtle-link" onClick={() => setOwnDetail(null)}>Đóng chi tiết từ thông báo</button>
                                <ThreadCard c={ownDetail} own user={user} onAppeal={comment => setModal({ type: 'appeal', comment })} onToast={setToast} onLikeToggle={handleLikeToggle} />
                                {ownDetail.decisions?.map((d: Item) => <p key={d.id}>{d.action}: {d.reason}</p>)}
                            </div>}
                            <div className="threads-feed-frame">
                                <div className="threads-feed-list">
                                    {mine.length ? (
                                        mine.map(c => (
                                            <ThreadCard
                                                key={c.id}
                                                c={c}
                                                own={true}
                                                user={user}
                                                onAppeal={comment => setModal({ type: 'appeal', comment })}
                                                onToast={setToast}
                                                onLikeToggle={handleLikeToggle}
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
                                <Pager page={page('mine')} count={mine.length} busy={busy} change={p => changePage('mine', p)} />
                            </div>
                        </div>
                    )}

                    {/* VIEW: FAVORITES */}
                    {tab === 'favorites' && (
                        <div className="threads-feed-view">
                            <div className="threads-feed-frame">
                                <div className="threads-feed-list">
                                    {!user ? (
                                        <div className="threads-empty-card">
                                            <Heart size={36} />
                                            <h3>Vui lòng đăng nhập</h3>
                                            <p>Đăng nhập để xem danh sách các bài viết bạn đã yêu thích.</p>
                                            <button className="threads-primary-pill" onClick={() => setModal({ type: 'auth' })}>
                                                Đăng nhập
                                            </button>
                                        </div>
                                    ) : favorites.length ? (
                                        favorites.map(c => (
                                            <ThreadCard
                                                key={c.id}
                                                c={c}
                                                user={user}
                                                onReport={comment => setModal({ type: 'report', comment })}
                                                onAppeal={comment => setModal({ type: 'appeal', comment })}
                                                onToast={setToast}
                                                onLikeToggle={handleLikeToggle}
                                            />
                                        ))
                                    ) : (
                                        <div className="threads-empty-card">
                                            <Heart size={36} />
                                            <h3>Chưa có bài viết yêu thích</h3>
                                            <p>Thả tim các bài viết bạn thích trong cộng đồng để lưu lại tại đây.</p>
                                            <button className="threads-primary-pill" onClick={() => nav('community')}>
                                                Khám phá cộng đồng
                                            </button>
                                        </div>
                                    )}
                                </div>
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
                                    <p className="threads-hero-subheading">Góc nhìn tổng quan về sức khỏe cộng đồng và các ca cần xử lý.</p>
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
                                    { name: 'p95 phân tích', value: stats.p95_ms ? stats.p95_ms + ' ms' : '—', icon: Activity }
                                ].map(s => (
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
                                    cases.slice(0, 5).map(c => (
                                        <button
                                            className="threads-case-preview-btn"
                                            key={c.id}
                                            onClick={() => {
                                                setTab('review');
                                                void openCase(c);
                                            }}
                                        >
                                            <span className={'threads-priority-tag p' + c.priority}>P{c.priority}</span>
                                            <div className="threads-case-preview-text">
                                                <strong>{c.comment.text}</strong>
                                                <span>{c.reason} · {date(c.created)}</span>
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
                                    p95 ở đây là thời gian phân tích và định tuyến ghi nhận ở backend, chưa bao gồm toàn bộ thời gian HTTP. Dùng script benchmark để đánh giá REQ-07. Chế độ ML: <b>{stats.ml_mode}</b> · Brief: <b>{stats.llm_provider}</b>.
                                </p>
                            </div>
                        </div>
                    )}

                    {/* VIEW: REVIEW (MODERATION QUEUE & DETAIL) */}
                    {tab === 'review' && canReview && (
                        <div className="threads-review-view">
                            <div className="threads-hero-banner with-action">
                                <div>
                                    <span className="threads-eyebrow">HUMAN IN THE LOOP</span>
                                    <h1 className="threads-hero-heading">{selected ? 'Xem xét bình luận' : 'Hàng đợi kiểm duyệt'}</h1>
                                    <p className="threads-hero-subheading">
                                        {selected
                                            ? 'Đọc nguồn, kiểm tra bằng chứng và đưa ra quyết định của bạn.'
                                            : 'Ưu tiên các ca nguy cơ cao, sau đó đến các ca chờ lâu hơn.'}
                                    </p>
                                </div>
                                {selected && (
                                    <button className="threads-secondary-pill" onClick={() => { setSelected(null); void refresh(); }}>
                                        ← Về hàng đợi
                                    </button>
                                )}
                            </div>

                            {!selected ? (
                                <>
                                    <div className="threads-review-toolbar">
                                        <div className="threads-segmented-group">
                                            <button
                                                className={queueType === 'open' ? 'active' : ''}
                                                onClick={() => { setQueueType('open'); changePage('cases', 0); }}
                                            >
                                                Đang chờ
                                            </button>
                                            <button
                                                className={queueType === 'closed' ? 'active' : ''}
                                                onClick={() => { setQueueType('closed'); changePage('cases', 0); }}
                                            >
                                                Đã xử lý
                                            </button>
                                        </div>

                                        <label className="threads-search-label">
                                            <Search size={16} />
                                            <input
                                                aria-label="Tìm case"
                                                placeholder="Tìm bình luận…"
                                                value={search}
                                                onChange={e => { setSearch(e.target.value); changePage('cases', 0); }}
                                            />
                                        </label>

                                        <select aria-label="Lọc trạng thái case" value={queueType} onChange={e => { setQueueType(e.target.value); changePage('cases', 0); }}>
                                            <option value="open">Tất cả đang chờ</option><option value="closed">Đã đóng</option>
                                            {['OPEN', 'UNDER_REVIEW', 'NEEDS_MORE_REVIEW', 'APPEALED'].map(value => <option key={value} value={value}>{statusLabel[value]}</option>)}
                                        </select>
                                        <select aria-label="Lọc ưu tiên" value={priority} onChange={e => { setPriority(e.target.value); changePage('cases', 0); }}>
                                            <option value="">Mọi ưu tiên</option>{[3, 2, 1].map(value => <option key={value} value={value}>P{value}</option>)}
                                        </select>
                                        <button className="threads-secondary-pill" onClick={() => void refresh()}>
                                            Làm mới
                                        </button>
                                    </div>

                                    <div className="threads-table-wrapper">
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
                                                {cases
                                                    .map(c => (
                                                        <tr key={c.id}>
                                                            <td>
                                                                <span className={'threads-priority-tag p' + c.priority}>
                                                                    P{c.priority}
                                                                </span>
                                                            </td>
                                                            <td className="threads-comment-cell">
                                                                <strong>{c.comment.text}</strong>
                                                                <small>{c.reason} · {c.kind === 'appeal' ? 'Khiếu nại' : 'Kiểm duyệt'}</small>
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
                                    <Pager page={page('cases')} count={cases.length} busy={busy} change={p => changePage('cases', p)} />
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
                                                {selected.comment.author} · {date(selected.comment.created)} · Case v{selected.version}
                                            </div>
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
                                                labels.map(l => {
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
                                                                        background: s >= t ? '#FF453A' : '#30D158'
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
                                                Vạch đứng: ngưỡng định tuyến · {selected.comment.prediction?.model_version || 'Không có model'}
                                                <br />
                                                Không có nhãn độc hại không bảo đảm nội dung an toàn.
                                            </p>
                                        </div>

                                        <div className="threads-card-panel">
                                            <h3>Policy v{selected.policy_version}</h3>
                                            {selected.policy?.clauses.map((cl: Item) => (
                                                <div className="threads-clause-item" key={cl.id}>
                                                    <strong>{cl.id} · {cl.title}</strong>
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
                                                    <p>{selected.brief_unavailable_reason === 'POLICY_UNAVAILABLE' ? 'Chưa có policy để tạo brief.' : selected.status === 'CLOSED' ? 'Case đã đóng; xem các brief trước ở lịch sử.' : 'Brief chưa được yêu cầu.'} Bạn vẫn có thể review thủ công.</p>
                                                    {selected.policy && selected.status !== 'CLOSED' && <button className="threads-secondary-pill" disabled={busy} onClick={() => void action(async () => {
                                                        await api('/cases/' + selected.id + '/brief', 'POST');
                                                        setSelected(await api('/cases/' + selected.id));
                                                    })}>Tạo brief</button>}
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
                                                            selected.brief.result.matched_policy_clauses.map((m: Item, i: number) => (
                                                                <p key={i}>
                                                                    <b>{m.clause_id}</b> · “{m.quote}”
                                                                    <br />
                                                                    {m.explanation}
                                                                </p>
                                                            ))
                                                        ) : (
                                                            <p className="threads-small-muted">Chưa đối chiếu được điều khoản cụ thể.</p>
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
                                                        <span>Gợi ý: <b>{selected.brief.result.suggested_action}</b></span>
                                                        <small>Chỉ để tham khảo; không tự động áp dụng.</small>
                                                    </div>
                                                </>
                                            ) : (
                                                <div className="threads-empty-card compact">
                                                    <p>Brief không có sẵn: {selected.brief.error || selected.brief.status}</p>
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
                                            {briefHistory.length ? briefHistory.map(job => <details className="threads-details" key={job.id}>
                                                <summary>{job.is_current ? 'Hiện hành' : 'Hết hiệu lực'} · {job.status} · {date(job.created)}</summary>
                                                <p>{job.provider} / {job.model} · {job.prompt_version}</p>
                                                <p>{job.result?.summary || job.error || job.status}</p>
                                                {job.result && <pre>{JSON.stringify(job.result, null, 2)}</pre>}
                                            </details>) : <p>Chưa có brief.</p>}
                                            <Pager page={page('briefs')} count={briefHistory.length} busy={busy} change={p => changePage('briefs', p)} />
                                        </div>

                                        {selected.status !== 'CLOSED' && (
                                            <div className="threads-card-panel threads-decision-box">
                                                <h3>Quyết định của moderator</h3>
                                                <label className="threads-input-label">
                                                    Lý do xử lý
                                                    <textarea
                                                        aria-label="Lý do quyết định"
                                                        className="threads-textarea"
                                                        value={reason}
                                                        onChange={e => setReason(e.target.value)}
                                                        placeholder="Nêu điều khoản và lý do của bạn…"
                                                        minLength={5}
                                                    />
                                                </label>
                                                <div className="threads-decision-btn-row">
                                                    <button
                                                        aria-label={selected.kind === 'appeal' ? 'Chấp nhận khiếu nại' : 'Duyệt đăng'}
                                                        className="threads-primary-pill approve-btn"
                                                        disabled={busy || reason.trim().length < 5}
                                                        onClick={() => void decide(selected.kind === 'appeal' ? 'OVERTURNED' : 'APPROVE')}
                                                    >
                                                        <Check size={17} />
                                                        <span>{selected.kind === 'appeal' ? 'Chấp nhận khiếu nại' : 'Duyệt đăng'}</span>
                                                    </button>
                                                    <button
                                                        aria-label={selected.kind === 'appeal' ? 'Giữ quyết định ẩn' : 'Ẩn nội dung'}
                                                        className="threads-danger-pill"
                                                        disabled={busy || reason.trim().length < 5}
                                                        onClick={() => void decide(selected.kind === 'appeal' ? 'UPHELD' : 'HIDE')}
                                                    >
                                                        <X size={17} />
                                                        <span>{selected.kind === 'appeal' ? 'Giữ quyết định ẩn' : 'Ẩn nội dung'}</span>
                                                    </button>
                                                    <button
                                                        className="threads-secondary-pill wide-pill"
                                                        disabled={busy || reason.trim().length < 5}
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
                                <p className="threads-hero-subheading">{policy.name} · Phiên bản {policy.version}</p>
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
                                                    <span className="threads-tag-pill" key={l}>{l}</span>
                                                ))}
                                            </div>
                                        </div>
                                    </div>
                                ))}

                                {user.role === 'admin' && (
                                    <div className="threads-card-panel">
                                        <h3>Tạo phiên bản policy mới</h3>
                                        <p className="threads-small-muted">
                                            Mỗi lần lưu tạo phiên bản mới và đánh dấu brief cũ không còn phù hợp. Không sửa lịch sử quyết định.
                                        </p>
                                        <label className="threads-input-label">
                                            Clauses JSON
                                            <textarea
                                                className="threads-code-editor"
                                                aria-label="Policy JSON"
                                                value={policyText}
                                                onChange={e => setPolicyText(e.target.value)}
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
                                                        clauses: JSON.parse(policyText)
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
                                    notifications.map(n => (
                                        <div className={'threads-notification-card ' + (!n.read ? 'is-unread' : '')} key={n.id}>
                                            <div className="threads-notif-icon">
                                                <Bell size={18} />
                                            </div>
                                            <div className="threads-notif-body">
                                                <p>{n.message}</p>
                                                <small>{date(n.created)}</small>
                                                <button className="threads-subtle-link" disabled={busy} onClick={() => void openOwnComment(n.comment_id)}>Xem bình luận</button>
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
                            <Pager page={page('notifications')} count={notifications.length} busy={busy} change={p => changePage('notifications', p)} />
                        </div>
                    )}

                    {/* VIEW: AUDIT LOG */}
                    {tab === 'audit' && user.role === 'admin' && (
                        <div className="threads-review-view">
                            <div className="threads-hero-banner">
                                <span className="threads-eyebrow">ACCOUNTABILITY</span>
                                <h1 className="threads-hero-heading">Lịch sử hệ thống</h1>
                                <p className="threads-hero-subheading">Tra cứu lịch sử theo người xử lý, sự kiện và lý do.</p>
                            </div>

                            <div className="threads-review-toolbar">
                                <input aria-label="Lọc audit theo actor" placeholder="Actor ID" value={auditActor} onChange={e => { setAuditActor(e.target.value); changePage('audit', 0); }} />
                                <input aria-label="Lọc audit theo sự kiện" placeholder="Sự kiện" value={auditEvent} onChange={e => { setAuditEvent(e.target.value); changePage('audit', 0); }} />
                                <input aria-label="Tìm lý do trong audit" placeholder="Lý do xử lý" value={auditQuery} onChange={e => { setAuditQuery(e.target.value); changePage('audit', 0); }} />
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
                                        {audit.map(a => (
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
                            <Pager page={page('audit')} count={audit.length} busy={busy} change={p => changePage('audit', p)} />
                        </div>
                    )}
                </main>

                {/* 3. RIGHT SIDEBAR (Information Widgets) */}
                <aside className="threads-right-sidebar">
                    {/* Pill Search Input */}
                    <div className="threads-search-bar-wrap">
                        <Search size={18} className="threads-search-icon" />
                        <input
                            type="text"
                            placeholder="Tìm kiếm nội dung…"
                            value={feedSearch}
                            onChange={e => setFeedSearch(e.target.value)}
                            className="threads-search-pill-input"
                        />
                        {feedSearch && (
                            <button
                                className="icon-btn threads-search-clear"
                                onClick={() => setFeedSearch('')}
                                aria-label="Xóa tìm kiếm"
                            >
                                <X size={15} />
                            </button>
                        )}
                    </div>

                    {/* Widget: Be kind. Be curious. */}
                    <div className="threads-widget-card">
                        <div className="threads-widget-header">
                            <div className="threads-widget-icon-tile">
                                <ShieldCheck size={22} strokeWidth={2.4} />
                            </div>
                            <h3>Be kind. Be curious.</h3>
                        </div>
                        <p className="threads-widget-desc">
                            Mỗi người đều xứng đáng được lắng nghe trong một môi trường an toàn.
                        </p>
                        <ul className="threads-widget-list">
                            <li>Trao đổi về ý tưởng, không công kích.</li>
                            <li>Tôn trọng sự khác biệt.</li>
                            <li>Report khi thấy nội dung đáng lo.</li>
                        </ul>
                        <button className="threads-widget-link-btn" onClick={() => nav('policy')}>
                            <span>Xem quy tắc cộng đồng</span>
                            <ArrowUpRight size={15} />
                        </button>
                    </div>

                    {/* Widget: AI hỗ trợ, con người quyết định */}
                    <div className="threads-widget-card">
                        <div className="threads-widget-header">
                            <div className="threads-widget-icon-tile sparkles-tile">
                                <Sparkles size={20} />
                            </div>
                            <h4>AI hỗ trợ, con người quyết định</h4>
                        </div>
                        <p className="threads-widget-desc">
                            Bình luận cần xem xét sẽ được chuyển đến moderator. Bạn luôn có thể theo dõi trạng thái và khiếu nại quyết định ẩn.
                        </p>
                    </div>

                    {/* Demo Notice */}
                    {health.ml_mode === 'demo' && (
                        <div className="threads-widget-card demo-card">
                            <span className="threads-demo-badge">DEMO MODE</span>
                            <p>Điểm ML dùng quy tắc minh họa; chưa phải mô hình Jigsaw đã huấn luyện.</p>
                        </div>
                    )}

                    {/* Footer Info */}
                    <footer className="threads-right-footer">
                        <span>SafeSpace · Built for thoughtful communities</span>
                        <span>Nhóm 4 / Chủ đề 2 · Threads Dark Theme</span>
                    </footer>
                </aside>
            </div>

            {/* 4. CREATE POST MODAL */}
            {composeModalOpen && (
                <div className="threads-modal-overlay" onClick={() => setComposeModalOpen(false)}>
                    <div
                        className="threads-compose-modal"
                        onClick={e => e.stopPropagation()}
                        role="dialog"
                        aria-modal="true"
                    >
                        {/* Modal Header */}
                        <div className="threads-compose-header">
                            <button
                                type="button"
                                className="threads-modal-cancel-btn"
                                onClick={() => setComposeModalOpen(false)}
                            >
                                Hủy
                            </button>
                            <h3 className="threads-compose-title">Bài viết mới</h3>
                            <button
                                type="button"
                                className="icon-btn threads-compose-close-btn"
                                onClick={() => setComposeModalOpen(false)}
                                aria-label="Đóng"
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
                                            onChange={e => setTopic(e.target.value)}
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
                                    <span className="threads-advisory-note">Bình luận được phân tích trước khi đăng</span>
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
            {modal && (
                <div className="threads-modal-overlay" onClick={() => setModal(null)}>
                    <form
                        className="threads-simple-dialog"
                        onClick={e => e.stopPropagation()}
                        onSubmit={e => {
                            e.preventDefault();
                            const form = new FormData(e.currentTarget);
                            void action(async () => {
                                await api('/comments/' + modal.comment.id + '/' + modal.type, 'POST', {
                                    reason: form.get('reason')
                                });
                                setModal(null);
                                setToast('Đã gửi yêu cầu xem xét.');
                                await refresh();
                            });
                        }}
                    >
                        <div className="threads-dialog-header">
                            <h2>{modal.type === 'appeal' ? 'Gửi khiếu nại' : 'Báo cáo bình luận'}</h2>
                            <button
                                type="button"
                                className="icon-btn push"
                                aria-label="Đóng"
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
        </div>
    );
}

createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
        <App />
    </React.StrictMode>
);
