const PLAYER_ID_KEY = 'chess_trainer_player_id';

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = 'error') {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function getPlayerId(): string {
  let id = localStorage.getItem(PLAYER_ID_KEY);
  if (!id) {
    try {
      id = crypto.randomUUID();
    } catch {
      id = 'p-' + Math.random().toString(36).slice(2) + Date.now().toString(36);
    }
    localStorage.setItem(PLAYER_ID_KEY, id);
  }
  return id;
}

function errorMessage(data: unknown, fallback: string): string {
  if (data && typeof data === 'object') {
    const obj = data as Record<string, unknown>;
    if (typeof obj.detail === 'string') return obj.detail;
    if (typeof obj.message === 'string') return obj.message;
    if (obj.message && typeof obj.message === 'object') {
      const msg = obj.message as Record<string, string>;
      return msg.ru || msg.en || fallback;
    }
  }
  return fallback;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(options.headers as Record<string, string> | undefined) };
  if (options.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  let response: Response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new ApiError('Сервер недоступен / Server unavailable', 0, 'network_error');
  }
  const contentType = response.headers.get('content-type') || '';
  let payload: unknown = null;
  if (contentType.includes('application/json')) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  } else {
    payload = await response.text();
  }
  if (!response.ok) {
    const message = errorMessage(payload, `HTTP ${response.status}`);
    const code = payload && typeof payload === 'object' && 'code' in payload
      ? String((payload as Record<string, unknown>).code)
      : 'error';
    throw new ApiError(message, response.status, code);
  }
  return payload as T;
}

export const api = {
  get<T>(path: string, signal?: AbortSignal): Promise<T> {
    return request<T>(path, { signal });
  },
  post<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    return request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body), signal });
  },
  put<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, { method: 'PUT', body: JSON.stringify(body ?? {}) });
  },
  del<T>(path: string): Promise<T> {
    return request<T>(path, { method: 'DELETE' });
  },
};

export function wsUrl(code: string, name: string, token: string, playerId: string): string {
  const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
  const params = new URLSearchParams();
  if (name) params.set('name', name);
  if (token) params.set('token', token);
  if (playerId) params.set('player_id', playerId);
  return `${protocol}://${window.location.host}/ws/rooms/${encodeURIComponent(code)}?${params.toString()}`;
}
