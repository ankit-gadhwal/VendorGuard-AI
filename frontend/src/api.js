const rawUrl = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '');
const API_BASE = rawUrl && !rawUrl.startsWith('http') ? `https://${rawUrl}` : rawUrl;

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed (${res.status})`);
  }
  return res.json();
}

export function fetchMetrics() {
  return request('/api/metrics');
}

export function fetchSubmissions({ status = 'all', search = '', edgeCase = 'all' } = {}) {
  const params = new URLSearchParams();
  if (status && status !== 'all') params.set('status', status);
  if (search) params.set('search', search);
  if (edgeCase && edgeCase !== 'all') params.set('edge_case', edgeCase);
  const qs = params.toString();
  return request(`/api/submissions${qs ? `?${qs}` : ''}`);
}

export function fetchSubmissionDetail(id) {
  return request(`/api/submissions/${id}`);
}

export function createSubmission(formObj, fileItems, sync = false) {
  const fd = new FormData();
  fd.append('payload_json', JSON.stringify(formObj));
  const slots = [];
  for (const item of fileItems) {
    if (item.file) {
      fd.append('files', item.file);
      slots.push(item.slot);
    }
  }
  fd.append('slot_types_json', JSON.stringify(slots));
  return request(`/api/submissions?sync=${sync}`, {
    method: 'POST',
    body: fd,
  });
}

export function resubmitDocuments(id, fileItems, updatesObj = {}) {
  const fd = new FormData();
  const slots = [];
  for (const item of fileItems) {
    if (item.file) {
      fd.append('files', item.file);
      slots.push(item.slot);
    }
  }
  fd.append('slot_types_json', JSON.stringify(slots));
  fd.append('payload_updates_json', JSON.stringify(updatesObj));
  return request(`/api/submissions/${id}/resubmit?sync=true`, {
    method: 'POST',
    body: fd,
  });
}

export function submitReviewerOverride(id, payload) {
  return request(`/api/submissions/${id}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function fetchEdgeCases() {
  return request('/api/demo/edge-cases');
}

export function fetchPresets() {
  return request('/api/demo/presets');
}

export function resetDemoData() {
  return request('/api/demo/seed?reset=true', { method: 'POST' });
}

export function getDocumentDownloadUrl(submissionId, docId) {
  return `${API_BASE}/api/submissions/${submissionId}/documents/${docId}/download`;
}
