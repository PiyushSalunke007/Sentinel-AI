import { useCallback, useEffect, useRef, useState } from 'react'
import {
  fetchCameraConfiguration,
  saveCameraConfiguration,
  testCameraConnection,
} from './api/camera'
import { fetchHealth } from './api/health'
import { fetchIncidents } from './api/incidents'
import EmergencyMap from './components/EmergencyMap'
import StatusCard from './components/StatusCard'

const POLL_MS = 2000
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

function sortIncidents(incidentList) {
  return [...incidentList].sort(
    (first, second) => new Date(second.detected_at) - new Date(first.detected_at),
  )
}

function formatIncidentType(incidentType) {
  return incidentType?.replaceAll('_', ' ') ?? 'Unknown'
}

function formatTimestamp(timestamp) {
  if (!timestamp) return '—'

  const normalizedTimestamp = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(timestamp)
    ? timestamp
    : `${timestamp}Z`
  const parsedTimestamp = new Date(normalizedTimestamp)
  if (Number.isNaN(parsedTimestamp.getTime())) return '—'

  return new Intl.DateTimeFormat(undefined, {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZoneName: 'short',
  }).format(parsedTimestamp)
}

function formatConfidence(confidence) {
  return typeof confidence === 'number' ? `${Math.round(confidence * 100)}%` : '—'
}

function responderType(incidentType) {
  if (incidentType === 'FIRE') return 'Fire Response'
  if (incidentType === 'SMOKE') return 'Fire Response'
  return 'Observer Review'
}

function incidentClass(incidentType) {
  return `incident-${incidentType?.toLowerCase() ?? 'unknown'}`
}

function evidenceImageUrl(evidenceImage) {
  if (!evidenceImage) return null
  if (/^https?:\/\//i.test(evidenceImage)) return evidenceImage
  if (evidenceImage.startsWith('/')) return `${API_BASE_URL}${evidenceImage}`
  return null
}

async function postIncidentAction(incidentId, action, payload) {
  const response = await fetch(`${API_BASE_URL}/api/incidents/${incidentId}/${action}`, {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok) {
    let detail = ''
    try {
      const errorBody = await response.json()
      detail = typeof errorBody.detail === 'string' ? errorBody.detail : ''
    } catch {
      detail = ''
    }
    throw new Error(detail || `Incident ${action} failed (${response.status})`)
  }

  return response.json()
}

function IncidentDetails({ incident }) {
  const imageUrl = evidenceImageUrl(incident.evidence_image)

  return (
    <>
      <dl className="incident-details">
      <div>
        <dt>Incident ID</dt>
        <dd>{incident.incident_id}</dd>
      </div>
      <div>
        <dt>Camera</dt>
        <dd>{incident.camera_id ?? '—'}</dd>
      </div>
      <div>
        <dt>Location</dt>
        <dd>{incident.location ?? '—'}</dd>
      </div>
      <div>
        <dt>Confidence</dt>
        <dd>{formatConfidence(incident.confidence)}</dd>
      </div>
      <div>
        <dt>Detected</dt>
        <dd>{formatTimestamp(incident.detected_at)}</dd>
      </div>
      <div>
        <dt>Status</dt>
        <dd>{incident.status}</dd>
      </div>
      </dl>
      {incident.evidence_image ? (
        <div className="evidence-block">
          <p className="evidence-label">Evidence image</p>
          {imageUrl ? (
            <img className="evidence-image" src={imageUrl} alt={`${incident.incident_type} evidence`} />
          ) : (
            <p className="evidence-path">
              Stored at <span>{incident.evidence_image}</span>. The backend does not currently serve evidence files as HTTP assets.
            </p>
          )}
        </div>
      ) : null}
    </>
  )
}

function App() {
  const [theme, setTheme] = useState(() => {
    const savedTheme = window.localStorage.getItem('sentinel-theme')
    if (savedTheme === 'light' || savedTheme === 'dark') return savedTheme
    return window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
  })
  const [backend, setBackend] = useState({
    state: 'checking',
    service: null,
    error: null,
    checkedAt: null,
    database: null,
  })
  const [incidents, setIncidents] = useState([])
  const [incidentsLoaded, setIncidentsLoaded] = useState(false)
  const [incidentError, setIncidentError] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [actionState, setActionState] = useState(null)
  const [soundEnabled, setSoundEnabled] = useState(false)
  const [cameraUrl, setCameraUrl] = useState('')
  const [savedCameraUrl, setSavedCameraUrl] = useState('')
  const [cameraLoadState, setCameraLoadState] = useState('loading')
  const [cameraAction, setCameraAction] = useState(null)
  const [cameraMessage, setCameraMessage] = useState(null)
  const [previewVersion, setPreviewVersion] = useState(0)
  const [previewLoaded, setPreviewLoaded] = useState(false)
  const [previewError, setPreviewError] = useState(false)
  const [databaseOpen, setDatabaseOpen] = useState(false)
  const audioContextRef = useRef(null)
  const alertTimerRef = useRef(null)
  const alertingIncidentRef = useRef(null)

  const stopAlertSound = useCallback(() => {
    if (alertTimerRef.current !== null) {
      clearInterval(alertTimerRef.current)
      alertTimerRef.current = null
    }
    alertingIncidentRef.current = null
  }, [])

  useEffect(() => {
    let active = true
    fetchCameraConfiguration()
      .then(({ stream_url: streamUrl }) => {
        if (!active) return
        setCameraUrl(streamUrl)
        setSavedCameraUrl(streamUrl)
        setCameraLoadState('ready')
      })
      .catch((error) => {
        if (!active) return
        setCameraLoadState('error')
        setCameraMessage({
          type: 'error',
          text: error instanceof Error ? error.message : 'Could not load camera configuration',
        })
      })
    return () => {
      active = false
    }
  }, [])

  const handleCameraTest = useCallback(async () => {
    setCameraAction('testing')
    setCameraMessage(null)
    try {
      const result = await testCameraConnection(cameraUrl)
      setCameraMessage({
        type: result.reachable ? 'success' : 'error',
        text: result.message,
      })
    } catch (error) {
      setCameraMessage({
        type: 'error',
        text: error instanceof Error ? error.message : 'Camera connection test failed',
      })
    } finally {
      setCameraAction(null)
    }
  }, [cameraUrl])

  const handleCameraSave = useCallback(async () => {
    setCameraAction('saving')
    setCameraMessage(null)
    try {
      const result = await saveCameraConfiguration(cameraUrl)
      setCameraUrl(result.stream_url)
      setSavedCameraUrl(result.stream_url)
      setPreviewLoaded(false)
      setPreviewError(false)
      setPreviewVersion((version) => version + 1)
      setCameraMessage({
        type: 'success',
        text: 'Camera URL saved. Restart any detector that is already running to use the new stream.',
      })
    } catch (error) {
      setCameraMessage({
        type: 'error',
        text: error instanceof Error ? error.message : 'Could not save camera configuration',
      })
    } finally {
      setCameraAction(null)
    }
  }, [cameraUrl])

  const refreshCameraPreview = useCallback(() => {
    setPreviewLoaded(false)
    setPreviewError(false)
    setCameraAction('refreshing')
    setCameraMessage({ type: 'loading', text: 'Refreshing camera preview…' })
    setPreviewVersion((version) => version + 1)
  }, [])

  const playAlertTone = useCallback(() => {
    const audioContext = audioContextRef.current
    if (!audioContext || audioContext.state !== 'running') return

    const now = audioContext.currentTime
    const oscillator = audioContext.createOscillator()
    const gain = audioContext.createGain()
    oscillator.type = 'square'
    oscillator.frequency.setValueAtTime(880, now)
    gain.gain.setValueAtTime(0.0001, now)
    gain.gain.exponentialRampToValueAtTime(0.12, now + 0.03)
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.28)
    oscillator.connect(gain)
    gain.connect(audioContext.destination)
    oscillator.start(now)
    oscillator.stop(now + 0.3)
  }, [])

  const startAlertSound = useCallback(
    (incidentId) => {
      if (!soundEnabled || alertingIncidentRef.current === incidentId) return
      stopAlertSound()
      alertingIncidentRef.current = incidentId
      playAlertTone()
      alertTimerRef.current = setInterval(playAlertTone, 900)
    },
    [playAlertTone, soundEnabled, stopAlertSound],
  )

  const loadIncidents = useCallback(async (signal) => {
    const data = await fetchIncidents(signal)
    const nextIncidents = sortIncidents(Array.isArray(data) ? data : [])
    setIncidents(nextIncidents)
    setIncidentsLoaded(true)
    setIncidentError(null)
  }, [])

  const checkBackend = useCallback(async () => {
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 4000)

    try {
      const data = await fetchHealth(controller.signal)
      const backendOnline = data?.status === 'online' || data?.status === 'degraded'
      setBackend({
        state: backendOnline ? 'online' : 'offline',
        service: data.service ?? 'Sentinel AI',
        error: backendOnline ? null : 'Backend reported an unavailable status',
        checkedAt: new Date(),
        database: data.database ?? 'disconnected',
      })

      try {
        await loadIncidents(controller.signal)
      } catch (error) {
        setIncidentError(error instanceof Error ? error.message : 'Could not load incidents')
        setIncidentsLoaded(true)
      }
    } catch {
      setBackend({
        state: 'offline',
        service: null,
        error: 'No response from GET /api/health',
        checkedAt: new Date(),
        database: null,
      })
    } finally {
      clearTimeout(timeout)
    }
  }, [loadIncidents])

  const enableAlertSound = useCallback(async () => {
    try {
      const AudioContext = window.AudioContext || window.webkitAudioContext
      if (!AudioContext) throw new Error('Web Audio is not supported by this browser')
      if (!audioContextRef.current) audioContextRef.current = new AudioContext()
      await audioContextRef.current.resume()
      setSoundEnabled(true)
      setActionError(null)
    } catch (error) {
      setActionError(error instanceof Error ? error.message : 'Could not enable alert sound')
    }
  }, [])

  const handleVerification = useCallback(
    async (incidentId, decision) => {
      setActionState({ incidentId, action: 'verify' })
      setActionError(null)
      try {
        await postIncidentAction(incidentId, 'verify', {
          decision,
          verified_by: 'Observer',
        })
        await checkBackend()
      } catch (error) {
        setActionError(error instanceof Error ? error.message : 'Verification failed')
      } finally {
        setActionState(null)
      }
    },
    [checkBackend],
  )

  const handleEscalation = useCallback(
    async (incidentId, severity) => {
      setActionState({ incidentId, action: 'escalate' })
      setActionError(null)
      try {
        await postIncidentAction(incidentId, 'escalate', { severity })
        await checkBackend()
      } catch (error) {
        setActionError(error instanceof Error ? error.message : 'Escalation failed')
      } finally {
        setActionState(null)
      }
    },
    [checkBackend],
  )

  useEffect(() => {
    checkBackend()
    const timer = setInterval(checkBackend, POLL_MS)
    return () => clearInterval(timer)
  }, [checkBackend])

  useEffect(() => {
    const detectedIncidents = incidents.filter((incident) => incident.status === 'DETECTED')
    const firstDetected = detectedIncidents[0]
    if (firstDetected && soundEnabled) {
      startAlertSound(firstDetected.incident_id)
    } else if (!firstDetected) {
      stopAlertSound()
    }
  }, [incidents, soundEnabled, startAlertSound, stopAlertSound])

  useEffect(
    () => () => {
      stopAlertSound()
      if (audioContextRef.current) audioContextRef.current.close()
    },
    [stopAlertSound],
  )

  const backendCard =
    backend.state === 'checking'
      ? {
          value: 'Checking…',
          tone: 'pending',
          detail: 'Requesting GET /api/health',
        }
      : backend.state === 'online'
        ? {
            value: 'Backend Online',
            tone: 'online',
            detail: `Service: ${backend.service}`,
          }
        : {
            value: 'Backend Offline',
            tone: 'offline',
            detail: backend.error,
          }

  const databaseCard =
    backend.state === 'checking'
      ? {
          value: 'Checking…',
          tone: 'pending',
          detail: 'Waiting for GET /api/health',
        }
      : backend.database === 'connected'
        ? {
            value: 'Connected',
            tone: 'online',
            detail: 'SQLite responded to a live connectivity check',
          }
        : {
            value: 'Disconnected',
            tone: 'offline',
            detail: 'Database connectivity check failed',
          }

  const incidentCard =
    !incidentsLoaded
      ? {
          value: backend.state === 'checking' ? 'Checking…' : '0',
          tone: backend.state === 'checking' ? 'pending' : 'idle',
          detail:
            backend.state === 'checking'
              ? 'Loading GET /api/incidents'
              : 'No incident data available from the API',
        }
      : {
          value: String(incidents.length),
          tone: 'idle',
          detail:
            incidents.length === 0
              ? 'No incidents in the database'
              : 'Count from GET /api/incidents',
        }

  const detectedIncidents = incidents.filter((incident) => incident.status === 'DETECTED')
  const historyIncidents = incidents.filter((incident) => incident.status !== 'DETECTED')
  const actionInProgress = actionState !== null

  const closeDatabase = useCallback(() => setDatabaseOpen(false), [])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    window.localStorage.setItem('sentinel-theme', theme)
  }, [theme])

  useEffect(() => {
    if (!databaseOpen) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') closeDatabase()
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [closeDatabase, databaseOpen])

  const checkedLabel = backend.checkedAt
    ? backend.checkedAt.toLocaleTimeString()
    : '—'

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <div>
            <p className="brand-kicker">Operations console</p>
            <h1>SENTINEL AI</h1>
            <p className="brand-subtitle">
              Intelligent Smart City Surveillance &amp; Emergency Response Platform
            </p>
          </div>
        </div>
        <div className="header-meta">
          <p className="meta-label">Last health check</p>
          <p className="meta-value">{checkedLabel}</p>
          <button type="button" className="refresh-button" onClick={checkBackend}>
            Refresh status
          </button>
          <button
            type="button"
            className={`sound-button${soundEnabled ? ' sound-enabled' : ''}`}
            onClick={enableAlertSound}
            disabled={soundEnabled}
          >
            {soundEnabled ? 'Alert sound enabled' : 'ENABLE ALERT SOUND'}
          </button>
          <button
            type="button"
            className="theme-button"
            onClick={() => setTheme((currentTheme) => (currentTheme === 'dark' ? 'light' : 'dark'))}
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
          >
            <span aria-hidden="true">{theme === 'dark' ? '☀' : '☾'}</span>
            {theme === 'dark' ? 'Light mode' : 'Dark mode'}
          </button>
        </div>
      </header>

      <main>
        <section className="section camera-section" aria-labelledby="live-camera-heading">
          <div className="section-heading">
            <h2 id="live-camera-heading">Live camera</h2>
            <p>Phone IP Webcam stream</p>
          </div>

          <article className="camera-panel">
            <div className="camera-panel-header">
              <h3>LIVE CAMERA</h3>
              <span className={`live-indicator${previewLoaded ? ' is-live' : ''}`}>
                <span className="live-indicator-dot" aria-hidden="true" />
                {previewLoaded ? 'LIVE' : previewError ? 'OFFLINE' : 'CONNECTING'}
              </span>
            </div>
            <div className="camera-feed">
              {savedCameraUrl && !previewError ? (
                <img
                  key={previewVersion}
                  src={savedCameraUrl}
                  alt="Live phone camera feed"
                  referrerPolicy="no-referrer"
                  onLoad={() => {
                    setPreviewLoaded(true)
                    setCameraAction((action) => (action === 'refreshing' ? null : action))
                    setCameraMessage((message) =>
                      message?.type === 'loading'
                        ? { type: 'success', text: 'Camera preview refreshed.' }
                        : message,
                    )
                  }}
                  onError={() => {
                    setPreviewLoaded(false)
                    setPreviewError(true)
                    setCameraAction((action) => (action === 'refreshing' ? null : action))
                    setCameraMessage((message) =>
                      message?.type === 'loading'
                        ? { type: 'error', text: 'Could not load the saved camera stream preview.' }
                        : message,
                    )
                  }}
                />
              ) : (
                <p className="camera-preview-message">
                  {cameraLoadState === 'loading'
                    ? 'Loading saved camera configuration…'
                    : previewError
                      ? 'Preview unavailable. Check the saved stream URL and camera connection.'
                      : 'No saved camera stream URL is available.'}
                </p>
              )}
            </div>
          </article>
        </section>

        <section className="section camera-settings-section" aria-labelledby="camera-settings-heading">
          <div className="section-heading">
            <h2 id="camera-settings-heading">Camera Settings</h2>
            <p>
              Configure the full video stream endpoint. For IP Webcam, use the video URL ending
              in <code>/videofeed</code>, not the app homepage.
            </p>
          </div>
          <form
            className="camera-settings-panel"
            onSubmit={(event) => {
              event.preventDefault()
              handleCameraSave()
            }}
          >
            <label htmlFor="camera-stream-url">Camera stream URL</label>
            <input
              id="camera-stream-url"
              type="url"
              value={cameraUrl}
              onChange={(event) => setCameraUrl(event.target.value)}
              placeholder="http://192.168.0.105:8080/videofeed"
              maxLength={2048}
              required
              disabled={cameraLoadState === 'loading' || cameraAction !== null}
              aria-describedby="camera-url-help"
            />
            <p id="camera-url-help" className="camera-settings-help">
              Use a reachable HTTP/HTTPS stream URL. Changing this setting affects future detector
              starts; restart detectors that are already running.
            </p>
            <div className="camera-settings-actions">
              <button
                type="button"
                className="camera-action-button"
                onClick={handleCameraTest}
                disabled={cameraLoadState === 'loading' || cameraAction !== null}
              >
                {cameraAction === 'testing' ? 'Testing…' : 'Test Connection'}
              </button>
              <button
                type="submit"
                className="camera-action-button primary-camera-action"
                disabled={cameraLoadState === 'loading' || cameraAction !== null}
              >
                {cameraAction === 'saving' ? 'Saving…' : 'Save Camera'}
              </button>
              <button
                type="button"
                className="camera-action-button"
                onClick={refreshCameraPreview}
                disabled={!savedCameraUrl || cameraAction !== null}
              >
                {cameraAction === 'refreshing' ? 'Refreshing…' : 'Refresh Preview'}
              </button>
            </div>
            {cameraMessage ? (
              <p
                className={`camera-settings-message ${cameraMessage.type}`}
                role={cameraMessage.type === 'error' ? 'alert' : 'status'}
              >
                {cameraMessage.text}
              </p>
            ) : null}
          </form>
        </section>

        <section className="section emergency-services-section" aria-labelledby="emergency-services-heading">
          <div className="section-heading">
            <h2 id="emergency-services-heading">Nearby emergency services</h2>
            <p>
              Use your current browser location to find hospitals, fire stations, police,
              ambulance services, clinics, and pharmacies near the incident area.
            </p>
          </div>
          <EmergencyMap />
        </section>

        <section className="section incident-section" aria-labelledby="incident-alert-heading">
          <div className="section-heading">
            <h2 id="incident-alert-heading">Incident alerts</h2>
            <p>Human review is required before a detected incident can be escalated.</p>
          </div>

          {incidentError ? <p className="panel-message error-message">{incidentError}</p> : null}
          {actionError ? <p className="panel-message error-message">{actionError}</p> : null}

          {detectedIncidents.length > 0 ? (
            <div className="active-incident-list">
              {detectedIncidents.map((incident) => (
                <article
                  className={`incident-alert-panel ${incidentClass(incident.incident_type)}`}
                  key={incident.incident_id}
                >
                  <div className="incident-panel-header">
                    <div>
                      <p className="incident-eyebrow">REQUIRES HUMAN VERIFICATION</p>
                      <h3>{formatIncidentType(incident.incident_type)}</h3>
                    </div>
                    <span className="incident-status status-detected">DETECTED</span>
                  </div>
                  <IncidentDetails incident={incident} />
                  <div className="incident-actions">
                    <button
                      type="button"
                      className="action-button verify-true"
                      onClick={() => handleVerification(incident.incident_id, 'TRUE')}
                      disabled={actionInProgress}
                    >
                      {actionState?.incidentId === incident.incident_id && actionState.action === 'verify'
                        ? 'Working…'
                        : 'TRUE'}
                    </button>
                    <button
                      type="button"
                      className="action-button verify-false"
                      onClick={() => handleVerification(incident.incident_id, 'FALSE')}
                      disabled={actionInProgress}
                    >
                      {actionState?.incidentId === incident.incident_id && actionState.action === 'verify'
                        ? 'Working…'
                        : 'FALSE'}
                    </button>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="panel-message">
              {incidentsLoaded ? 'No incidents are awaiting verification.' : 'Loading incidents…'}
            </div>
          )}
        </section>

        <section className="section incident-history-section" aria-labelledby="incident-history-heading">
          <div className="section-heading">
            <h2 id="incident-history-heading">Incident history</h2>
            <p>Recorded incidents and their current lifecycle status.</p>
          </div>
          <div className="incident-history">
            {historyIncidents.length === 0 && incidentsLoaded ? (
              <div className="panel-message">No incident history available.</div>
            ) : (
              historyIncidents.map((incident) => (
                <article
                  className={`history-item ${incidentClass(incident.incident_type)}`}
                  key={incident.incident_id}
                >
                  <div className="history-item-heading">
                    <div>
                      <p className="history-type">{formatIncidentType(incident.incident_type)}</p>
                      <p className="history-id">{incident.incident_id}</p>
                    </div>
                    <span className={`incident-status status-${incident.status.toLowerCase()}`}>
                      {incident.status}
                    </span>
                  </div>
                  <p className="history-meta">
                    <span>Location: {incident.location ?? 'Unknown location'}</span>
                    <span>Camera: {incident.camera_id ?? '—'}</span>
                    <span>Detected: {formatTimestamp(incident.detected_at)}</span>
                    <span>Confidence: {formatConfidence(incident.confidence)}</span>
                    {incident.severity ? <span>Severity: {incident.severity}</span> : null}
                  </p>
                  {incident.status === 'VERIFIED' ? (
                    <p className="responder-label">Responder type: {responderType(incident.incident_type)}</p>
                  ) : null}
                  {incident.status === 'VERIFIED' ? (
                    <div className="severity-controls">
                      <span>Severity</span>
                      {['LOW', 'MEDIUM', 'HIGH'].map((severity) => (
                        <button
                          type="button"
                          className={`severity-button severity-${severity.toLowerCase()}`}
                          key={severity}
                          onClick={() => handleEscalation(incident.incident_id, severity)}
                          disabled={actionInProgress}
                        >
                          {actionState?.incidentId === incident.incident_id &&
                          actionState.action === 'escalate'
                            ? 'Working…'
                            : severity}
                        </button>
                      ))}
                    </div>
                  ) : null}
                </article>
              ))
            )}
          </div>
        </section>

        <section className="section" aria-labelledby="system-status-heading">
          <div className="section-heading">
            <h2 id="system-status-heading">System status</h2>
            <p>
              Live values come from the backend health and incident endpoints. Modules that
              are not implemented yet are shown as the current system state, not as sample
              data.
            </p>
          </div>

          <div className="status-grid">
            <StatusCard
              label="Backend connection"
              value={backendCard.value}
              tone={backendCard.tone}
              detail={backendCard.detail}
            />
            <StatusCard
              label="Database"
              value={databaseCard.value}
              tone={databaseCard.tone}
              detail={databaseCard.detail}
              onClick={() => setDatabaseOpen(true)}
              actionLabel="Open recent incidents from the database"
            />
            <StatusCard
              label="AI engine"
              value="Not Started"
              tone="idle"
              detail="Current system state — detection modules are not implemented yet"
            />
            <StatusCard
              label="Cameras"
              value="0"
              tone="idle"
              detail="Current system state — no camera sources registered"
            />
            <StatusCard
              label="Active incidents"
              value={incidentCard.value}
              tone={incidentCard.tone}
              detail={incidentCard.detail}
            />
          </div>
        </section>
      </main>

      {databaseOpen ? (
        <div className="database-modal-backdrop" role="presentation" onMouseDown={closeDatabase}>
          <section
            className="database-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="database-modal-heading"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <div className="database-modal-header">
              <div>
                <p className="brand-kicker">SQLite incident records</p>
                <h2 id="database-modal-heading">Recent incidents</h2>
              </div>
              <button type="button" className="modal-close-button" onClick={closeDatabase} aria-label="Close database">
                Close
              </button>
            </div>
            {backend.state === 'offline' || backend.database !== 'connected' ? (
              <p className="database-modal-message error-message">
                The backend is not currently connected to SQLite. Start or restart the backend,
                then click <strong>Refresh status</strong>. The database file itself is not
                displayed directly in the browser for safety.
              </p>
            ) : incidents.length === 0 ? (
              <p className="database-modal-message">No incidents have been recorded yet.</p>
            ) : (
              <div className="database-table-wrapper">
                <table className="database-table">
                  <thead>
                    <tr>
                      <th>Incident</th>
                      <th>Type</th>
                      <th>Status</th>
                      <th>Location</th>
                      <th>Detected</th>
                      <th>Severity</th>
                    </tr>
                  </thead>
                  <tbody>
                    {incidents.slice(0, 25).map((incident) => (
                      <tr key={incident.incident_id}>
                        <td>{incident.incident_id}</td>
                        <td>{formatIncidentType(incident.incident_type)}</td>
                        <td><span className={`incident-status status-${incident.status.toLowerCase()}`}>{incident.status}</span></td>
                        <td>{incident.location ?? 'Unknown location'}</td>
                        <td>{formatTimestamp(incident.detected_at)}</td>
                        <td>{incident.severity ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      ) : null}
    </div>
  )
}

export default App
