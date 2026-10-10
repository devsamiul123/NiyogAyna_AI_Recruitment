const baseUrl = '/api/v1'

export async function request(path, options = {}) {
  const { timeoutMs = 15000, ...init } = options
  const response = await fetch(`${baseUrl}${path}`, {
    ...init,
    cache: 'no-store',
    credentials: 'same-origin',
    headers: { ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), 'X-Requested-With': 'NiyogAyna', ...options.headers },
    signal: AbortSignal.timeout(timeoutMs),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    const message = Array.isArray(detail)
      ? detail.map((item) => `${item.field}: ${item.message}`).join('; ')
      : typeof detail === 'string' ? detail : `Request failed (${response.status})`
    if (response.status === 401 && !['/auth/login', '/auth/register'].includes(path) && !(path === '/auth/me' && !options.method)) window.dispatchEvent(new Event('session-expired'))
    const error = new Error(message)
    error.status = response.status
    throw error
  }
  return data
}

export async function listRecords(resource) {
  const records = []
  for (let offset = 0; ; offset += 100) {
    const page = await request(`/${resource}?offset=${offset}&limit=100`)
    records.push(...page)
    if (page.length < 100) return records
  }
}

export function createRecord(resource, payload) {
  return request(`/${resource}`, { method: 'POST', body: JSON.stringify(payload) })
}
