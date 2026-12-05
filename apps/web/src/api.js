import { createMockConversation, getMockConversation, interactMock } from './mock.js'

const base = import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/$/, '')
export const usingMock = !base
const path = '/api/v1/conversations'

async function request(url, method = 'GET', body) {
  const response = await fetch(`${base}${url}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(30000),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw Object.assign(new Error(data?.message || data?.error?.message || '暂时连接不上，请稍后再试。'), { status: response.status })
  }
  if (!data?.ui_state) throw new Error('暂时无法读取对话，请重试。')
  return data
}

export async function createConversation(clientId, profile) {
  return usingMock ? createMockConversation(profile) : request(path, 'POST', { client_id: clientId })
}

export async function getConversation(id) {
  return usingMock ? getMockConversation(id) : request(`${path}/${encodeURIComponent(id)}`)
}

export async function interact(id, input) {
  return usingMock
    ? interactMock(id, input)
    : request(`${path}/${encodeURIComponent(id)}/interactions`, 'POST', input)
}
