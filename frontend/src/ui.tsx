export const labels = ['toxic', 'severe_toxic', 'obscene', 'threat', 'insult', 'identity_hate'];
export const statusLabel: Record<string, string> = {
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

export const date = (v: number) =>
  new Date(v * 1000).toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });

export function Badge({ value }: { value: string }) {
  return (
    <span className={'threads-badge ' + value.toLowerCase()}>{statusLabel[value] || value}</span>
  );
}

export function Pager({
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
