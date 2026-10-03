const baseUrl = '/api/v1'

async function request(path, options = {}) {
  const response = await fetch(`${baseUrl}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
    signal: AbortSignal.timeout(15000),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    const message = Array.isArray(detail)
      ? detail.map((item) => `${item.field}: ${item.message}`).join('; ')
      : typeof detail === 'string' ? detail : `Request failed (${response.status})`
    throw new Error(message)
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
