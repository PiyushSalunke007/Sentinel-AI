const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

export async function fetchIncidents(signal) {
  const response = await fetch(`${API_BASE_URL}/api/incidents`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    signal,
  })

  if (!response.ok) {
    throw new Error(`Incident list failed (${response.status})`)
  }

  return response.json()
}
