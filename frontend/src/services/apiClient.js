// GeoInsight API client — talks to the FastAPI backend.
//
// Dev default targets the local backend. On deployment set VITE_API_BASE_URL
// to the backend's public URL (no trailing slash).

const API_BASE_URL = (import.meta.env && import.meta.env.VITE_API_BASE_URL) || 'http://localhost:8000';

async function request(path) {
  const response = await fetch(`${API_BASE_URL}${path}`);
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    let code = null;
    try {
      const payload = await response.json();
      if (payload && payload.error) {
        code = payload.error.code;
        message = payload.error.message || `HTTP ${response.status}`;
      } else if (Array.isArray(payload && payload.detail)) {
        message = payload.detail.map((d) => d.msg).join('; ');
      } else if (payload && payload.detail) {
        message = payload.detail;
      }
    } catch { /* non-JSON error body */ }
    const error = new Error(message);
    error.status = response.status;
    error.code = code;
    throw error;
  }
  return response.json();
}

let districtsCache = null;

/**
 * List of supported districts: [{ id, display_name, state }].
 */
export async function fetchDistricts(force = false) {
  if (districtsCache && !force) return districtsCache;
  const json = await request('/api/v1/districts');
  districtsCache = Array.isArray(json.districts) ? json.districts : [];
  return districtsCache;
}

export async function fetchStates(query = '') {
  const params = new URLSearchParams({ limit: '100', offset: '0' });
  if (query) params.set('q', query);
  const json = await request(`/api/v1/regions/states?${params}`);
  return Array.isArray(json.items) ? json.items : [];
}

export async function fetchDistrictsByState(stateId, query = '') {
  const params = new URLSearchParams({ limit: '1000', offset: '0' });
  if (stateId) params.set('state_id', stateId);
  if (query) params.set('q', query);
  const json = await request(`/api/v1/regions/districts?${params}`);
  return Array.isArray(json.items) ? json.items : [];
}

export async function fetchStateBoundary(stateId) {
  return request(`/api/v1/regions/states/${encodeURIComponent(stateId)}/boundary`);
}

export async function fetchDistrictBoundaryByRegion(districtId) {
  return request(`/api/v1/regions/districts/${encodeURIComponent(districtId)}/boundary`);
}

/**
 * Resolves a district display name (e.g. "Kamrup") to the backend id
 * (e.g. "kamrup") used in every API path/query.
 */
export async function getDistrictId(displayName, stateName = null) {
  try {
    const districts = await fetchDistricts();
    let match = districts.find((d) => d.display_name === displayName && (!stateName || d.state === stateName));
    if (!match) match = districts.find((d) => d.display_name === displayName);
    if (match) return match.id;
  } catch { /* fall through to slug */ }
  return String(displayName).trim().toLowerCase();
}

/**
 * Raw GeoJSON Feature for a district boundary.
 */
export async function fetchBoundary(districtId) {
  return request(`/api/v1/districts/${encodeURIComponent(districtId)}/boundary`);
}

/**
 * Environment indicators for a district + YYYY-MM month.
 * Returns the full EnvironmentResponse payload:
 * { district, state, month, vegetation, rainfall, surface_water, metadata, warnings }
 */
export async function fetchEnvironmentData(districtId, month) {
  return request(
    `/api/v1/environment?district=${encodeURIComponent(districtId)}&month=${encodeURIComponent(month)}`,
  );
}

/**
 * Raster layer as a PNG overlay:
 * { layer_type, image: "data:image/png;base64,...", bounds: [[lat,lon],[lat,lon]] }
 * layerType must be one of: ndvi, rainfall, water.
 */
export async function fetchLayer(layerType, districtId, month) {
  return request(
    `/api/v1/layers/${encodeURIComponent(layerType)}?district=${encodeURIComponent(districtId)}&month=${encodeURIComponent(month)}`,
  );
}

/**
 * Natural-language insight:
 * { district, month, insight }
 */
export async function fetchInsight(districtId, month) {
  return request(
    `/api/v1/insight?district=${encodeURIComponent(districtId)}&month=${encodeURIComponent(month)}`,
  );
}

export async function fetchMlStatus() {
  return request('/api/v1/ml/status');
}

export async function fetchMlAnomalies() {
  return request('/api/v1/ml/anomalies');
}

export async function fetchRainfallModel() {
  return request('/api/v1/ml/models/rainfall');
}

export async function askAssistant(question, context = {}) {
  const response = await fetch(`${API_BASE_URL}/api/v1/assistant/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, ...context }),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(payload?.error?.message || payload?.detail?.message || `HTTP ${response.status}`);
  }
  return response.json();
}

export async function trainMlModels() {
  const response = await fetch(`${API_BASE_URL}/api/v1/ml/train`, { method: 'POST' });
  if (!response.ok) throw new Error(`ML training HTTP ${response.status}`);
  return response.json();
}