export const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'

export async function api(path, body, token) {
  const res = await fetch(BASE + '/api' + path, {
    method: body ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) },
    body: body && JSON.stringify(body),
  }).catch(() => { throw new Error('Cannot reach the server. Check your connection.') })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : 'Check what you entered and try again.')
    error.status = res.status
    throw error
  }
  return data
}
