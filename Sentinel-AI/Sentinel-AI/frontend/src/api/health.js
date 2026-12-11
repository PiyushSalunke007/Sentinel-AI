const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

export async function fetchHealth(signal) {
  const response = await fetch(`${API_BASE_URL}/api/health`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    signal,
  })

  if (!response.ok) {
    throw new Error(`Health check failed (${response.status})`)
  }

  return response.json()
}
