import axios from 'axios';

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Attach JWT access token automatically
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('kf_access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Automatic token refresh on 401
let isRefreshing = false;
let failedQueue = [];

const processQueue = (error, token = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else {
      prom.resolve(token);
    }
  });
  failedQueue = [];
};

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !originalRequest.url?.includes('/api/auth/')
    ) {
      const refresh = localStorage.getItem('kf_refresh_token');
      if (!refresh) {
        localStorage.removeItem('kf_access_token');
        return Promise.reject(error);
      }
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        }).then((token) => {
          originalRequest.headers.Authorization = `Bearer ${token}`;
          return api(originalRequest);
        });
      }
      originalRequest._retry = true;
      isRefreshing = true;
      try {
        const res = await axios.post(`${API_BASE_URL}/api/auth/refresh/`, { refresh });
        const newAccess = res.data.access;
        localStorage.setItem('kf_access_token', newAccess);
        processQueue(null, newAccess);
        originalRequest.headers.Authorization = `Bearer ${newAccess}`;
        return api(originalRequest);
      } catch (refreshError) {
        processQueue(refreshError, null);
        localStorage.removeItem('kf_access_token');
        localStorage.removeItem('kf_refresh_token');
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }
    return Promise.reject(error);
  }
);

export const authApi = {
  register: (data) => api.post('/api/auth/register/', data),
  login: (data) => api.post('/api/auth/login/', data),
  demoLogin: () => api.post('/api/auth/demo/'),
  me: () => api.get('/api/auth/me/'),
  updateMe: (data) => api.patch('/api/auth/me/', data),
  searchUsers: (q) => api.get('/api/auth/users/search/', { params: { q } }),
};

export const workspacesApi = {
  list: () => api.get('/api/workspaces/'),
  create: (data) => api.post('/api/workspaces/', data),
  get: (id) => api.get(`/api/workspaces/${id}/`),
  update: (id, data) => api.patch(`/api/workspaces/${id}/`, data),
  delete: (id) => api.delete(`/api/workspaces/${id}/`),
  members: (id) => api.get(`/api/workspaces/${id}/members/`),
  updateMemberRole: (wsId, memberId, role) =>
    api.patch(`/api/workspaces/${wsId}/members/${memberId}/`, { role }),
  removeMember: (wsId, memberId) =>
    api.delete(`/api/workspaces/${wsId}/members/${memberId}/`),
  invite: (wsId, data) => api.post(`/api/workspaces/${wsId}/invite/`, data),
  invitations: (wsId) => api.get(`/api/workspaces/${wsId}/invitations/`),
  respondInvitation: (token, decision) =>
    api.post(`/api/invitations/${token}/respond/`, { decision }),
  activities: (wsId, limit = 40) =>
    api.get(`/api/workspaces/${wsId}/activities/`, { params: { limit } }),
  collections: (wsId) => api.get(`/api/workspaces/${wsId}/collections/`),
  createCollection: (wsId, data) => api.post(`/api/workspaces/${wsId}/collections/`, data),
  updateCollection: (wsId, colId, data) =>
    api.patch(`/api/workspaces/${wsId}/collections/${colId}/`, data),
  deleteCollection: (wsId, colId) =>
    api.delete(`/api/workspaces/${wsId}/collections/${colId}/`),
};

export const notificationsApi = {
  list: (params) => api.get('/api/notifications/', { params }),
  markRead: (id) => api.post(`/api/notifications/${id}/read/`),
  markAllRead: () => api.post('/api/notifications/mark-all-read/'),
};

export const aiModelsApi = {
  catalog: () => api.get('/api/ai-models/catalog/'),
  list: () => api.get('/api/ai-models/'),
  create: (data) => api.post('/api/ai-models/', data),
  update: (id, data) => api.patch(`/api/ai-models/${id}/`, data),
  delete: (id) => api.delete(`/api/ai-models/${id}/`),
  test: (id) => api.post(`/api/ai-models/${id}/test/`),
  setDefault: (id, payload) => api.post(`/api/ai-models/${id}/set-default/`, payload || {}),
};

export const documentsApi = {
  upload: (formData) =>
    api.post('/api/documents/upload/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  list: (params) => api.get('/api/documents/', { params }),
  get: (id) => api.get(`/api/documents/${id}/`),
  update: (id, data) => api.patch(`/api/documents/${id}/`, data),
  delete: (id) => api.delete(`/api/documents/${id}/`),
  reprocess: (id, force = false) =>
    api.post(`/api/documents/${id}/reprocess/`, { force }),
  content: (id) => api.get(`/api/documents/${id}/content/`),
  versions: (id) => api.get(`/api/documents/${id}/versions/`),
  uploadVersion: (id, formData) =>
    api.post(`/api/documents/${id}/versions/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  compareVersions: (id, v1, v2) =>
    api.get(`/api/documents/${id}/versions/compare/`, { params: { v1, v2 } }),
  comments: (id) => api.get(`/api/documents/${id}/comments/`),
  addComment: (id, data) => api.post(`/api/documents/${id}/comments/`, data),
  updateComment: (commentId, data) => api.patch(`/api/documents/comments/${commentId}/`, data),
  deleteComment: (commentId) => api.delete(`/api/documents/comments/${commentId}/`),
  utility: (id, action) => api.post(`/api/documents/${id}/utility/`, { action }),
  listTags: (params) => api.get('/api/documents/tags/', { params }),
  createTag: (data) => api.post('/api/documents/tags/', data),
  deleteTag: (id) => api.delete(`/api/documents/tags/${id}/`),
};

export const chatApi = {
  createSession: (data) => api.post('/api/chat/sessions/', data),
  listSessions: (params) => api.get('/api/chat/sessions/', { params }),
  getSession: (id) => api.get(`/api/chat/sessions/${id}/`),
  updateSession: (id, data) => api.patch(`/api/chat/sessions/${id}/`, data),
  deleteSession: (id) => api.delete(`/api/chat/sessions/${id}/`),
  getMessages: (sessionId) => api.get(`/api/chat/sessions/${sessionId}/messages/`),
  sendMessage: (sessionId, payload) =>
    api.post(
      `/api/chat/sessions/${sessionId}/messages/`,
      typeof payload === 'string' ? { content: payload } : payload
    ),
  streamMessage: async (sessionId, payload, { signal, onEvent } = {}) => {
    const body = JSON.stringify(typeof payload === 'string' ? { content: payload } : payload);
    const doFetch = (token) =>
      fetch(`${API_BASE_URL}/api/chat/sessions/${sessionId}/messages/stream/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body,
        signal,
      });

    let res = await doFetch(localStorage.getItem('kf_access_token'));
    if (res.status === 401) {
      const refresh = localStorage.getItem('kf_refresh_token');
      if (refresh) {
        try {
          const refreshRes = await axios.post(`${API_BASE_URL}/api/auth/refresh/`, { refresh });
          const newAccess = refreshRes.data.access;
          localStorage.setItem('kf_access_token', newAccess);
          res = await doFetch(newAccess);
        } catch {
          localStorage.removeItem('kf_access_token');
          localStorage.removeItem('kf_refresh_token');
        }
      }
    }

    if (!res.ok) {
      let errData = null;
      try {
        errData = await res.json();
      } catch {
        errData = null;
      }
      const err = new Error(errData?.error || `HTTP ${res.status}`);
      err.response = { status: res.status, data: errData };
      throw err;
    }

    const reader = res.body?.getReader();
    if (!reader) {
      throw new Error('Streaming response body unavailable.');
    }

    const decoder = new TextDecoder();
    let buffer = '';
    let donePayload = null;

    const processBlock = (block) => {
      const lines = block.split('\n');
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const jsonStr = line.slice(6).trim();
        if (!jsonStr) continue;
        try {
          const parsed = JSON.parse(jsonStr);
          if (parsed.type === 'done') {
            donePayload = parsed;
          }
          if (onEvent) onEvent(parsed);
        } catch {
          // Ignore malformed keepalive frames
        }
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
      let sepIdx = buffer.indexOf('\n\n');
      while (sepIdx !== -1) {
        const block = buffer.slice(0, sepIdx);
        buffer = buffer.slice(sepIdx + 2);
        processBlock(block);
        sepIdx = buffer.indexOf('\n\n');
      }
    }
    if (buffer.trim()) {
      processBlock(buffer);
    }
    return donePayload;
  },
  clearMessages: (sessionId) => api.delete(`/api/chat/sessions/${sessionId}/clear/`),
  shareSession: (sessionId, is_shared = true) =>
    api.post(`/api/chat/sessions/${sessionId}/share/`, { is_shared }),
  getSharedSession: (shareToken) => api.get(`/api/chat/shared/${shareToken}/`),
  sendFeedback: (messageId, data) =>
    api.post(`/api/chat/messages/${messageId}/feedback/`, data),
  saveMessageAsNote: (messageId, data) =>
    api.post(`/api/chat/messages/${messageId}/save-note/`, data || {}),
};

export const dashboardApi = {
  summary: (workspaceId) =>
    api.get('/api/knowledge/dashboard/', { params: { workspace_id: workspaceId } }),
};

export const searchApi = {
  search: (params) => api.get('/api/knowledge/search/', { params }),
};

export const knowledgeApi = {
  entries: (params) => api.get('/api/knowledge/entries/', { params }),
  extract: (data) => api.post('/api/knowledge/extract/', data),
  entryToNote: (id) => api.post(`/api/knowledge/entries/${id}/to-note/`),
  deleteEntry: (id) => api.delete(`/api/knowledge/entries/${id}/`),
  graph: (workspaceId) =>
    api.get('/api/knowledge/graph/', { params: { workspace_id: workspaceId } }),
};

export const comparisonsApi = {
  list: (params) => api.get('/api/knowledge/comparisons/', { params }),
  get: (id) => api.get(`/api/knowledge/comparisons/${id}/`),
  create: (data) => api.post('/api/knowledge/comparisons/', data),
  delete: (id) => api.delete(`/api/knowledge/comparisons/${id}/`),
};

export const researchApi = {
  list: (params) => api.get('/api/knowledge/research/', { params }),
  get: (id) => api.get(`/api/knowledge/research/${id}/`),
  run: (data) => api.post('/api/knowledge/research/run/', data),
  delete: (id) => api.delete(`/api/knowledge/research/${id}/`),
};

export const learningApi = {
  list: (params) => api.get('/api/knowledge/learning/', { params }),
  get: (id) => api.get(`/api/knowledge/learning/${id}/`),
  generate: (data) => api.post('/api/knowledge/learning/generate/', data),
  submitQuiz: (id, answers) =>
    api.post(`/api/knowledge/learning/${id}/submit-quiz/`, { answers }),
  updateFlashcard: (id, card_id, mastered) =>
    api.patch(`/api/knowledge/learning/${id}/flashcards/`, { card_id, mastered }),
  delete: (id) => api.delete(`/api/knowledge/learning/${id}/`),
};

export const notesApi = {
  list: (params) => api.get('/api/knowledge/notes/', { params }),
  get: (id) => api.get(`/api/knowledge/notes/${id}/`),
  create: (data) => api.post('/api/knowledge/notes/', data),
  update: (id, data) => api.patch(`/api/knowledge/notes/${id}/`, data),
  delete: (id) => api.delete(`/api/knowledge/notes/${id}/`),
  linkNote: (id, target_note_id, unlink = false) =>
    api.post(`/api/knowledge/notes/${id}/link-note/`, { target_note_id, unlink }),
};

export const analyticsApi = {
  summary: (workspaceId) =>
    api.get('/api/knowledge/analytics/', { params: { workspace_id: workspaceId } }),
};

export const evaluationApi = {
  listQueries: (params) => api.get('/api/evaluation/test-queries/', { params }),
  createQuery: (data) => api.post('/api/evaluation/test-queries/', data),
  deleteQuery: (id) => api.delete(`/api/evaluation/test-queries/${id}/`),
  runEvaluation: (data) => api.post('/api/evaluation/runs/run/', data),
  listRuns: (params) => api.get('/api/evaluation/runs/', { params }),
  getRun: (id) => api.get(`/api/evaluation/runs/${id}/`),
  compareRuns: (run_a, run_b) =>
    api.get('/api/evaluation/runs/compare/', { params: { run_a, run_b } }),
  liveMetrics: (workspaceId) =>
    api.get('/api/evaluation/runs/live-metrics/', { params: { workspace_id: workspaceId } }),
};

export default api;
