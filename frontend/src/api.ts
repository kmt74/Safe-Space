export type Item = Record<string, any>;

export type ApiCall = (path: string, method?: string, body?: unknown) => Promise<any>;

export async function api(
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
