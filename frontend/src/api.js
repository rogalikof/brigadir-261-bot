/**
 * API клиент для Telegram Mini App "Староста"
 */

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
  } else {
    headers['X-Dev-Telegram-Id'] = '100000002';
  }
  return headers;
}

async function request(url, options = {}) {
  const defaultHeaders = getAuthHeaders();
  const mergedHeaders = {
    ...defaultHeaders,
    ...(options.headers || {})
  };

  const response = await fetch(url, {
    ...options,
    headers: mergedHeaders
  });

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
  adminLogin: (password) => request('/api/auth/admin-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password })
  }),
  adminLogout: () => request('/api/auth/admin-logout', {
    method: 'POST'
  }),

  getUsers: () => request('/api/users'),
  addManualStudent: (full_name) => request('/api/users/manual', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name })
  }),
  deleteUser: (userId) => request(`/api/users/${userId}`, {
    method: 'DELETE'
  }),
  toggleNotify: () => request('/api/users/toggle-notify', { method: 'PATCH' }),

  getSubjects: () => request('/api/subjects'),
  createSubject: (name) => request('/api/subjects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name })
  }),

  getSchedule: (dateStr) => {
    const q = dateStr ? `?date=${encodeURIComponent(dateStr)}` : '';
    return request(`/api/schedule${q}`);
  },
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
  deleteSchedule: (id) => request(`/api/schedule/${id}`, {
    method: 'DELETE'
  }),
  syncKfuSchedule: () => request('/api/schedule/sync-kfu', {
    method: 'POST'
  }),

  quickAttendance: (schedule_id, status) => request('/api/attendance/quick', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ schedule_id, status })
  }),
  getJournal: (params = {}) => {
    const sp = new URLSearchParams();
    if (params.date) sp.append('date', params.date);
    if (params.schedule_id) sp.append('schedule_id', params.schedule_id);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request(`/api/attendance/journal${qs}`);
  },
  updateJournal: (items) => request('/api/attendance/journal', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(items)
  }),
  getAttendanceStats: (threshold = 5) => request(`/api/attendance/stats?threshold=${threshold}`),
  downloadExportExcel: async (dateFrom, dateTo) => {
    const sp = new URLSearchParams();
    if (dateFrom) sp.append('date_from', dateFrom);
    if (dateTo) sp.append('date_to', dateTo);
    const qs = sp.toString() ? `?${sp.toString()}` : '';

    const headers = getAuthHeaders();
    const res = await fetch(`/api/attendance/export${qs}`, { headers });
    if (!res.ok) {
      throw new Error(`Ошибка выгрузки: ${res.status}`);
    }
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

  getMaterials: (params = {}) => {
    const sp = new URLSearchParams();
    if (params.subject_id) sp.append('subject_id', params.subject_id);
    if (params.schedule_id) sp.append('schedule_id', params.schedule_id);
    if (params.category) sp.append('category', params.category);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request(`/api/materials${qs}`);
  },
  uploadMaterial: async (formData) => {
    const headers = getAuthHeaders();
    const res = await fetch('/api/materials/upload', {
      method: 'POST',
      headers,
      body: formData
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Ошибка загрузки' }));
      throw new Error(err.detail || 'Ошибка загрузки файла');
    }
    return res.json();
  },
  deleteMaterial: (id) => request(`/api/materials/${id}`, {
    method: 'DELETE'
  })
};