import { apiFetch, apiJson, telegramInitData } from './api';

describe('api helper', () => {
  const realFetch = global.fetch;
  const realTelegram = global.window?.Telegram;

  afterEach(() => {
    global.fetch = realFetch;
    if (global.window) global.window.Telegram = realTelegram;
    jest.clearAllMocks();
  });

  function mockFetch(response) {
    global.fetch = jest.fn().mockResolvedValue(response);
    return global.fetch;
  }

  test('telegramInitData returns the WebApp initData when present', () => {
    global.window.Telegram = { WebApp: { initData: 'auth_date=1&hash=abc' } };
    expect(telegramInitData()).toBe('auth_date=1&hash=abc');
  });

  test('telegramInitData returns "" outside Telegram', () => {
    global.window.Telegram = undefined;
    expect(telegramInitData()).toBe('');
  });

  test('apiFetch attaches the X-Telegram-Init-Data header inside Telegram', async () => {
    global.window.Telegram = { WebApp: { initData: 'signed-data' } };
    const fetchMock = mockFetch({ ok: true });
    await apiFetch('/api/user/subscription-status', { method: 'POST' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, opts] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/user/subscription-status');
    expect(opts.headers['X-Telegram-Init-Data']).toBe('signed-data');
    expect(opts.method).toBe('POST');
  });

  test('apiFetch omits the header outside Telegram and preserves existing headers', async () => {
    global.window.Telegram = undefined;
    const fetchMock = mockFetch({ ok: true });
    await apiFetch('/api/x', { headers: { 'Content-Type': 'application/json' } });
    const [, opts] = fetchMock.mock.calls[0];
    expect(opts.headers['X-Telegram-Init-Data']).toBeUndefined();
    expect(opts.headers['Content-Type']).toBe('application/json');
  });

  test('apiFetch passes absolute URLs through and never leaks initData to a third party', async () => {
    global.window.Telegram = { WebApp: { initData: 'signed-data' } };
    const fetchMock = mockFetch({ ok: true });
    await apiFetch('https://ipapi.co/json/');
    const [url, opts] = fetchMock.mock.calls[0];
    expect(url).toBe('https://ipapi.co/json/');
    // Security: the signed initData must NOT be sent to an absolute (possibly third-party) URL.
    expect(opts.headers['X-Telegram-Init-Data']).toBeUndefined();
  });

  test('apiJson parses JSON on success and throws on non-OK', async () => {
    global.window.Telegram = undefined;
    mockFetch({ ok: true, json: async () => ({ a: 1 }) });
    await expect(apiJson('/api/x')).resolves.toEqual({ a: 1 });

    mockFetch({ ok: false, status: 403 });
    await expect(apiJson('/api/x')).rejects.toThrow('403');
  });
});
