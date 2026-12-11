const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

async function cameraRequest(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}/api/camera${path}`, {
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    ...options,
  })
  const body = await response.json().catch(() => ({}))

  if (!response.ok) {
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item) => item.msg).join(', ')
      : body.detail
    throw new Error(detail || `Camera request failed (${response.status})`)
  }
  return body
}

export function fetchCameraConfiguration() {
  return cameraRequest('')
}

export function saveCameraConfiguration(streamUrl) {
  return cameraRequest('', {
    method: 'PUT',
    body: JSON.stringify({ stream_url: streamUrl }),
  })
}

export function testCameraConnection(streamUrl) {
  return cameraRequest('/test', {
    method: 'POST',
    body: JSON.stringify({ stream_url: streamUrl }),
  })
}
