import { deleteMockConversation, createMockConversation, getMockConversation, listMockConversations, interactMock } from './mock.js'
import { createId } from './ids.js'
import { clearSession, deviceId, readToken, saveSession, saveUser } from './auth.js'

const env = import.meta.env ?? {}
const base = env.VITE_API_BASE_URL?.trim().replace(/\/$/, '')
// 默认按后端实际导出的 openapi.json 对接；设为 legacy 时按立项 docx 的草案契约对接。
const contract = env.VITE_API_CONTRACT?.trim().toLowerCase() === 'legacy' ? 'legacy' : 'openapi'
export const usingMock = !base
export const guestDemo = !usingMock && env.DEV && env.VITE_GUEST_DEMO === 'true'
export const apiContract = contract
const path = '/api/v1/conversations'

const timeouts = {
  default: 45000,
  generate_draft: 300000,
  regenerate: 300000,
}

function authHeaders() {
  const token = guestDemo ? null : readToken()
  return { 'X-Device-Id': deviceId(), ...(token ? { Authorization: `Bearer ${token}` } : {}) }
}

// Shared transport for every endpoint; `requireConversation` keeps the conversation
// response check separate from account and community payloads.
async function send(url, method, body, timeout, requireConversation = false) {
  const headers = { ...authHeaders(), ...(body ? { 'Content-Type': 'application/json' } : {}) }
  if (body?.request_id) headers['X-Request-ID'] = body.request_id
  const response = await fetch(`${base}${url}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(timeout),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.error
    if (response.status === 401 && detail?.code === 'UNAUTHORIZED') clearSession()
    throw Object.assign(
      new Error(detail?.message || data?.message || '暂时连接不上，请稍后再试。'),
      {
        status: response.status,
        code: detail?.code,
        retryable: Boolean(detail?.retryable),
        requestId: response.headers.get('X-Request-ID') || detail?.request_id,
      },
    )
  }
  if (requireConversation && !data?.ui_state) throw new Error('暂时无法读取对话，请重试。')
  return data
}

function request(url, method = 'GET', body, timeout = timeouts.default) {
  return send(url, method, body, timeout, true)
}

function accountRequest(url, method = 'GET', body, timeout = timeouts.default) {
  return send(url, method, body, timeout)
}

// docx 草案：/interactions 统一端点 + 旧字段/旧状态名 → 归一化为 openapi 的 ConversationResponse
function normalizeLegacy(data) {
  const uiState = { end: 'complete', error: 'question' }[data.ui_state] || data.ui_state
  const raw = data.story_card
  const legacyActions = {
    edit_card: 'edit_story_card',
    confirm_card: 'confirm_story_card',
  }
  const actions = (data.actions || []).map(action =>
    typeof action === 'string'
      ? { type: legacyActions[action] || action, label: action }
      : action,
  )
  const storyCard = raw
    ? {
        title: raw.title || String(raw.event || '我的故事').slice(0, 40),
        event: raw.event || '',
        action: raw.action || (raw.details || []).join('；') || null,
        result: raw.result || null,
        feeling: raw.feeling || (raw.feelings || []).join('；') || null,
      }
    : null
  return {
    conversation_id: data.conversation_id,
    version: data.version,
    ui_state: uiState,
    message: data.message || '',
    question: data.question || null,
    story_card: storyCard,
    draft: data.draft || null,
    messages: data.messages || [],
    actions,
  }
}

const legacyCommand = {
  edit_story_card: 'edit_card',
  confirm_story_card: 'confirm_card',
  generate_draft: 'confirm_card',
}

export async function photoEnabled() {
  if (usingMock || contract === 'legacy') return false
  return (await send(path + '/photo-mode', 'GET', null, 5000)).enabled === true
}

export async function createConversation(_clientId, profile, modelConfigId = null, photo = null) {
  if (usingMock) return createMockConversation(profile, !!photo)
  if (photo && contract === 'legacy') throw new Error('当前版本请使用直接聊聊。')
  if (contract === 'legacy') {
    const data = await request(path, 'POST', { client_id: _clientId })
    return normalizeLegacy(data)
  }
  return request(path, 'POST', {
    request_id: createId(),
    profile: profile || null,
    ...(photo ? { photo_start: true, photo_jpeg: photo.jpeg || null } : {}),
    model_config_id: modelConfigId,
  })
}

export async function getConversation(id) {
  if (usingMock) return getMockConversation(id)
  const data = await request(`${path}/${encodeURIComponent(id)}`)
  return contract === 'legacy' ? normalizeLegacy(data) : data
}

export async function selectConversationModel(id, version, modelConfigId) {
  return request(`${path}/${encodeURIComponent(id)}/model`, 'PATCH', {
    request_id: createId(),
    expected_version: version,
    model_config_id: modelConfigId || null,
  })
}

function mutationBody(input) {
  return {
    request_id: input.request_id,
    expected_version: input.version,
  }
}

export async function interact(id, input) {
  if (usingMock) return interactMock(id, input)

  if (contract === 'legacy') {
    const body = {
      request_id: input.request_id,
      version: input.version,
      input_type: input.input_type,
      content: input.content ?? null,
      command: input.command ? (legacyCommand[input.command] || input.command) : null,
      payload: input.payload ?? null,
    }
    const data = await request(
      `${path}/${encodeURIComponent(id)}/interactions`,
      'POST',
      body,
      timeouts[input.command] || timeouts.default,
    )
    return normalizeLegacy(data)
  }

  const conversationPath = `${path}/${encodeURIComponent(id)}`
  const body = mutationBody(input)
  if (input.user_preferences && (input.input_type === 'text' ||
      ['skip', 'continue_chat', 'organize', 'topic_keep', 'topic_new', 'topic_merge', 'generate_draft', 'regenerate'].includes(input.command))) {
    body.user_preferences = input.user_preferences
  }
  if (input.input_type === 'text') {
    return request(`${conversationPath}/turns`, 'POST', { ...body, answer: input.content })
  }

  switch (input.command) {
    case 'skip':
      return request(`${conversationPath}/skip`, 'POST', body)
    case 'topic_keep':
    case 'topic_new':
    case 'topic_merge':
    case 'back_to_card':
    case 'continue_chat':
    case 'continue_editing':
      return request(`${conversationPath}/organize`, 'POST', { ...body, intent: input.command })
    case 'organize':
      return request(`${conversationPath}/organize`, 'POST', body)
    case 'edit_story_card':
      return request(
        `${conversationPath}/story-card`,
        'PATCH',
        { ...body, story_card: input.payload?.story_card },
      )
    case 'confirm_story_card':
      return request(`${conversationPath}/story-card/confirm`, 'POST', body)
    case 'generate_draft':
    case 'regenerate':
      return request(
        `${conversationPath}/draft`,
        'POST',
        body,
        timeouts[input.command],
      )
    case 'confirm_ai_additions':
    case 'recheck_draft':
      return request(`${conversationPath}/draft/review`, 'POST', {
        ...body,
        ...(input.command === 'confirm_ai_additions'
          ? { intent: 'confirm' }
          : { intent: 'recheck', content: input.payload.content }),
      }, 150000)
    case 'finish':
      return request(`${conversationPath}/complete`, 'POST', body)
    default:
      throw Object.assign(new Error('当前操作暂不受支持，请刷新后重试。'), { status: 409 })
  }
}

// --- account, library and community ------------------------------------------------------

export async function register(payload) {
  const session = await accountRequest('/api/v1/auth/register', 'POST', payload)
  saveSession(session)
  return session
}

export async function login(payload) {
  const session = await accountRequest('/api/v1/auth/login', 'POST', payload)
  saveSession(session)
  return session
}

export async function logout() {
  try {
    if (readToken()) await accountRequest('/api/v1/auth/logout', 'POST')
  } finally {
    clearSession()
  }
}

export async function fetchMe() {
  const user = await accountRequest('/api/v1/me')
  saveUser(user)
  return user
}

export async function updateMe(payload) {
  const user = await accountRequest('/api/v1/me', 'PATCH', payload)
  saveUser(user)
  return user
}

export async function listMyConversations() {
  if (usingMock) return { items: listMockConversations() }
  return accountRequest('/api/v1/me/conversations')
}

export async function fetchMyOverview() {
  if (usingMock) {
    return {
      stats: { stories_written: 0, material_favorites: 0, likes_received: 0 },
      recent_stories: [],
      favorite_material_ids: [],
    }
  }
  return accountRequest('/api/v1/me/overview')
}

export async function setMaterialFavorite(materialId, favorite) {
  return accountRequest(
    `/api/v1/me/material-favorites/${encodeURIComponent(materialId)}`,
    favorite ? 'POST' : 'DELETE',
  )
}

export async function deleteConversation(id) {
  if (usingMock) return deleteMockConversation(id)
  return accountRequest(`/api/v1/conversations/${encodeURIComponent(id)}`, 'DELETE')
}

export async function listCommunityStories(offset = 0, limit = 20) {
  if (usingMock) return { items: [], next_offset: null }
  return accountRequest(`/api/v1/community/stories?limit=${limit}&offset=${offset}`)
}

export async function setCommunityStoryLike(storyId, liked) {
  return accountRequest(
    `/api/v1/community/stories/${encodeURIComponent(storyId)}/like`,
    liked ? 'POST' : 'DELETE',
  )
}

export function addCommunityComment(storyId, content, parentCommentId = null) {
  return accountRequest(
    `/api/v1/community/stories/${encodeURIComponent(storyId)}/comments`,
    'POST',
    { content, parent_comment_id: parentCommentId },
  )
}

export function deleteCommunityComment(commentId) {
  return accountRequest(
    `/api/v1/community/comments/${encodeURIComponent(commentId)}`,
    'DELETE',
  )
}

export function listNotifications(limit = 50) {
  if (usingMock) return { items: [], unread: 0 }
  return accountRequest(`/api/v1/me/notifications?limit=${limit}`)
}

export function markNotificationsRead() {
  return accountRequest('/api/v1/me/notifications/read', 'POST')
}

export function getCommunityProfile(userId) {
  return accountRequest(`/api/v1/community/users/${encodeURIComponent(userId)}`)
}

export function setStoryVisibility(storyId, visibility) {
  return accountRequest(
    `/api/v1/community/stories/${encodeURIComponent(storyId)}/visibility`,
    'PATCH',
    { visibility },
  )
}

export function setCommunityUserBlock(userId, blocked) {
  return accountRequest(
    `/api/v1/community/users/${encodeURIComponent(userId)}/block`,
    blocked ? 'POST' : 'DELETE',
  )
}

export function reportCommunityStory(storyId, reason, details = '') {
  return accountRequest(
    `/api/v1/community/stories/${encodeURIComponent(storyId)}/report`,
    'POST',
    { reason, details },
  )
}

export async function publishStory(conversationId) {
  return accountRequest(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/publish`,
    'POST',
  )
}

export async function unpublishStory(conversationId) {
  return accountRequest(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/publish`,
    'DELETE',
  )
}

export async function fetchQuota() {
  if (usingMock) return null
  return accountRequest('/api/v1/me/quota')
}

export async function exportMyData() {
  return accountRequest('/api/v1/me/export')
}

export async function deleteAccount(password) {
  // Only a successful deletion ends the session; a wrong password must keep the user signed in.
  await accountRequest('/api/v1/me/delete', 'POST', { password })
  clearSession()
}

// --- user model configuration and usage ------------------------------------------------

export async function listModels() {
  if (usingMock) return { items: [] }
  return accountRequest('/api/v1/me/models')
}

export function createModel(payload) {
  return accountRequest('/api/v1/me/models', 'POST', payload)
}

export function updateModel(modelConfigId, payload) {
  return accountRequest(
    `/api/v1/me/models/${encodeURIComponent(modelConfigId)}`,
    'PATCH',
    payload,
  )
}

export function deleteModel(modelConfigId) {
  return accountRequest(`/api/v1/me/models/${encodeURIComponent(modelConfigId)}`, 'DELETE')
}

export function setDefaultModel(modelConfigId) {
  return accountRequest(
    `/api/v1/me/models/${encodeURIComponent(modelConfigId)}/default`,
    'POST',
  )
}

export function testModel(modelConfigId) {
  return accountRequest(
    `/api/v1/me/models/${encodeURIComponent(modelConfigId)}/test`,
    'POST',
    undefined,
    190000,
  )
}

export function fetchModelUsage(conversationId = null, limit = 20) {
  if (usingMock) return Promise.resolve(null)
  const query = new URLSearchParams({ limit: String(limit) })
  if (conversationId) query.set('conversation_id', conversationId)
  return accountRequest(`/api/v1/me/model-usage?${query}`)
}
