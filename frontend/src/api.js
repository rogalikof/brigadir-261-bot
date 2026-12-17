export function getTelegramWebApp() {
  if (typeof window !== 'undefined' && window.Telegram && window.Telegram.WebApp) {
    return window.Telegram.WebApp;
  }
  return null;
}

export function initTelegram() {
  const tg = getTelegramWebApp();
  if (tg) {
    try {
      tg.ready();
      tg.expand();
      if (tg.setHeaderColor) tg.setHeaderColor('#080c15');
      if (tg.setBackgroundColor) tg.setBackgroundColor('#080c15');
    } catch (e) {
      console.warn("Telegram WebApp init warning:", e);
    }
  }
}

function getAuthHeaders() {
  const tg = getTelegramWebApp();
  const headers = {};
  if (tg && tg.initData) {
    headers['X-Telegram-Init-Data'] = tg.initData;
  }
  return headers;
}

async function request(url, options = {}) {
  const mergedHeaders = { ...getAuthHeaders(), ...(options.headers || {}) };
  const response = await fetch(url, { ...options, headers: mergedHeaders });

  if (!response.ok) {
    let errorDetail = `Ошибка ${response.status}`;
    try {
      const errJson = await response.json();
      errorDetail = errJson.detail || errorDetail;
    } catch {
      // ignore
    }
    throw new Error(errorDetail);
  }

  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/vnd.openxmlformats-officedocument') || contentType.includes('application/octet-stream')) {
    return response.blob();
  }
  return response.json();
}

export const api = {
  getConfig: () => request('/api/config'),
  getMe: () => request('/api/auth/me'),
  setProfile: (full_name) => request('/api/auth/set-profile', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name })
  }),
  requestGuestAccess: () => request('/api/auth/request-guest', { method: 'POST' }),
  adminLogin: (password) => request('/api/auth/admin-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password })
  }),
  adminLogout: () => request('/api/auth/admin-logout', { method: 'POST' }),

  getUsers: (includeBlocked = false) => request(`/api/users?include_blocked=${includeBlocked}`),
  getGuests: () => request('/api/users/guests'),
  addManualStudent: (full_name) => request('/api/users/manual', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name })
  }),
  importStudents: (lines) => request('/api/users/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ lines })
  }),
  updateStudent: (userId, data) => request(`/api/users/${userId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  }),
  deleteUser: (userId) => request(`/api/users/${userId}`, { method: 'DELETE' }),
  toggleNotify: () => request('/api/users/toggle-notify', { method: 'PATCH' }),

  getAuthRequests: () => request('/api/auth-requests'),
  resolveAuthRequest: (reqId, data) => request(`/api/auth-requests/${reqId}/resolve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  }),

  getSubjects: () => request('/api/subjects'),
  createSubject: (name) => request('/api/subjects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name })
  }),

  getSchedule: (dateStr) => request(`/api/schedule${dateStr ? `?date=${encodeURIComponent(dateStr)}` : ''}`),
  createSchedule: (data) => request('/api/schedule', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  }),
  updateSchedule: (id, data) => request(`/api/schedule/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  }),
  deleteSchedule: (id) => request(`/api/schedule/${id}`, { method: 'DELETE' }),
  syncKfuSchedule: () => request('/api/schedule/sync-kfu', { method: 'POST' }),

  quickAttendance: (schedule_id, status) => request('/api/attendance/quick', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ schedule_id, status })
  }),
  getMyAudit: () => request('/api/attendance/my-audit'),
  getJournal: (params = {}) => {
    const sp = new URLSearchParams();
    if (params.date) sp.append('date', params.date);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request(`/api/attendance/journal${qs}`);
  },
  updateJournal: (items) => request('/api/attendance/journal', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(items)
  }),
  getAttendanceStats: (threshold = 5) => request(`/api/attendance/stats?threshold=${threshold}`),
  downloadExportExcel: async () => {
    const res = await fetch('/api/attendance/export', { headers: getAuthHeaders() });
    if (!res.ok) throw new Error(`Ошибка выгрузки: ${res.status}`);
    const blob = await res.blob();
    const downloadUrl = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = downloadUrl;
    a.download = `attendance_PGS261_${new Date().toISOString().slice(0, 10)}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(downloadUrl);
  },

  getMaterials: () => request('/api/materials'),
  sendMaterialToTg: (id) => request(`/api/materials/${id}/send-to-tg`, { method: 'POST' }),
  openMaterial: async (mat) => {
    const res = await fetch(mat.file_url, { headers: getAuthHeaders() });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `Ошибка ${res.status}` }));
      throw new Error(err.detail || 'Не удалось открыть файл');
    }
    const blob = await res.blob();
    const blobUrl = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.target = '_blank';
    a.rel = 'noreferrer';
    a.download = mat.title || 'file';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => window.URL.revokeObjectURL(blobUrl), 10000);
  },
  uploadMaterialsBatch: async (formData) => {
    const res = await fetch('/api/materials/upload-batch', {
      method: 'POST',
      headers: getAuthHeaders(),
      body: formData
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Ошибка загрузки' }));
      throw new Error(err.detail || 'Ошибка загрузки файлов');
    }
    return res.json();
  },
  deleteMaterial: (id) => request(`/api/materials/${id}`, { method: 'DELETE' })
};