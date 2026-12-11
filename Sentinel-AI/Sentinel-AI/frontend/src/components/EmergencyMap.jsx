import { useCallback, useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const SEARCH_RADIUS_METERS = 5000
const OVERPASS_URL = 'https://overpass-api.de/api/interpreter'

const SERVICE_TYPES = {
  hospital: { label: 'Hospital', color: '#e35d6a' },
  fire_station: { label: 'Fire station', color: '#f0a35b' },
  police: { label: 'Police', color: '#6e9bf5' },
  ambulance: { label: 'Ambulance', color: '#c77dff' },
  clinic: { label: 'Clinic', color: '#3ecf8e' },
  pharmacy: { label: 'Pharmacy', color: '#3dd6c6' },
}

function serviceType(tags = {}) {
  if (tags.amenity && SERVICE_TYPES[tags.amenity]) return tags.amenity
  if (tags.emergency === 'ambulance') return 'ambulance'
  return null
}

function serviceName(tags = {}) {
  return tags.name || SERVICE_TYPES[serviceType(tags)]?.label || 'Emergency service'
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;')
}

function EmergencyMap() {
  const mapElementRef = useRef(null)
  const mapRef = useRef(null)
  const markersLayerRef = useRef(null)
  const [position, setPosition] = useState(null)
  const [services, setServices] = useState([])
  const [state, setState] = useState('locating')
  const [message, setMessage] = useState('Requesting your location…')

  const loadServices = useCallback(async (nextPosition) => {
    setState('loading')
    setMessage('Finding nearby emergency services…')
    const query = `[out:json][timeout:20];
      (
        nwr(around:${SEARCH_RADIUS_METERS},${nextPosition.lat},${nextPosition.lng})["amenity"~"hospital|fire_station|police|clinic|pharmacy"];
        nwr(around:${SEARCH_RADIUS_METERS},${nextPosition.lat},${nextPosition.lng})["emergency"="ambulance"];
      );
      out center tags;`

    try {
      const response = await fetch(OVERPASS_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ data: query }),
      })
      if (!response.ok) throw new Error(`Nearby services request failed (${response.status})`)
      const data = await response.json()
      const nextServices = (data.elements ?? [])
        .map((element) => {
          const lat = element.lat ?? element.center?.lat
          const lng = element.lon ?? element.center?.lon
          const type = serviceType(element.tags)
          if (typeof lat !== 'number' || typeof lng !== 'number' || !type) return null
          return { id: `${element.type}-${element.id}`, lat, lng, type, tags: element.tags }
        })
        .filter(Boolean)
      setServices(nextServices)
      setState('ready')
      setMessage(
        nextServices.length
          ? `${nextServices.length} emergency services found within 5 km.`
          : 'No mapped emergency services were found within 5 km.',
      )
    } catch (error) {
      setServices([])
      setState('error')
      setMessage(error instanceof Error ? error.message : 'Could not load nearby services.')
    }
  }, [])

  const locate = useCallback(() => {
    if (!navigator.geolocation) {
      setState('error')
      setMessage('Location services are not available in this browser.')
      return
    }
    setState('locating')
    setMessage('Requesting your location…')
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        const nextPosition = { lat: coords.latitude, lng: coords.longitude }
        setPosition(nextPosition)
        loadServices(nextPosition)
      },
      (error) => {
        setState('error')
        setMessage(
          error.code === error.PERMISSION_DENIED
            ? 'Location permission was denied. Allow location access and try again.'
            : 'Could not determine your location. Try again.',
        )
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 300000 },
    )
  }, [loadServices])

  useEffect(() => {
    locate()
  }, [locate])

  useEffect(() => {
    if (!mapElementRef.current || !position || mapRef.current) return
    const map = L.map(mapElementRef.current).setView([position.lat, position.lng], 13)
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map)
    L.circleMarker([position.lat, position.lng], {
      radius: 9,
      color: '#ffffff',
      weight: 3,
      fillColor: '#3dd6c6',
      fillOpacity: 1,
    }).addTo(map).bindPopup('<strong>Your location</strong>')
    markersLayerRef.current = L.layerGroup().addTo(map)
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
      markersLayerRef.current = null
    }
  }, [position])

  useEffect(() => {
    if (!mapRef.current || !markersLayerRef.current) return
    markersLayerRef.current.clearLayers()
    services.forEach((service) => {
      const details = SERVICE_TYPES[service.type]
      const marker = L.circleMarker([service.lat, service.lng], {
        radius: 8,
        color: details.color,
        weight: 2,
        fillColor: details.color,
        fillOpacity: 0.85,
      })
      const address = service.tags['addr:street']
        ? `${service.tags['addr:street']} ${service.tags['addr:housenumber'] ?? ''}`.trim()
        : service.tags['addr:full']
      const popupName = escapeHtml(serviceName(service.tags))
      const popupType = escapeHtml(details.label)
      const popupAddress = address ? `<br>${escapeHtml(address)}` : ''
      marker.bindPopup(
        `<strong>${popupName}</strong><br>${popupType}${popupAddress}`,
      )
      marker.addTo(markersLayerRef.current)
    })
  }, [services])

  return (
    <div className="emergency-map-panel">
      <div className="emergency-map-toolbar">
        <div>
          <p className="map-status">{message}</p>
          <p className="map-source">OpenStreetMap data · Search radius 5 km</p>
        </div>
        <button type="button" className="map-control-button" onClick={locate} disabled={state === 'locating' || state === 'loading'}>
          {state === 'locating' ? 'Locating…' : 'Use my location'}
        </button>
      </div>
      {position ? <div ref={mapElementRef} className="emergency-map" /> : null}
      {!position ? <p className={`map-message ${state === 'error' ? 'error-message' : ''}`}>{message}</p> : null}
      <div className="map-legend" aria-label="Emergency service legend">
        {Object.entries(SERVICE_TYPES).map(([type, details]) => (
          <span key={type}><i style={{ backgroundColor: details.color }} />{details.label}</span>
        ))}
      </div>
    </div>
  )
}

export default EmergencyMap
