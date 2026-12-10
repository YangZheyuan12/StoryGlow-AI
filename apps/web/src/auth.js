const tokenKey = 'storyglow.token.v1'
const userKey = 'storyglow.user.v1'

function read(key) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

const deviceKey = 'storyglow.device.v1'
let memoryDeviceId = ''

// A random per-browser identifier used only to count free generations. It is not a login.
export function deviceId() {
  const stored = read(deviceKey)
  if (stored) return stored
  const fresh = memoryDeviceId || (globalThis.crypto?.randomUUID?.()
    ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`)
  memoryDeviceId = fresh
  try {
    localStorage.setItem(deviceKey, fresh)
  } catch {
    // Private mode: the id lives for this page session only.
  }
  return fresh
}

export function readToken() {
  return read(tokenKey) || ''
}

export function readUser() {
  try {
    return JSON.parse(read(userKey)) || null
  } catch {
    return null
  }
}

export function saveSession(session) {
  try {
    localStorage.setItem(tokenKey, session.token)
    localStorage.setItem(userKey, JSON.stringify(session.user))
  } catch {
    // Private mode can block local storage; the in-memory copy still works this session.
  }
}

export function saveUser(user) {
  try {
    localStorage.setItem(userKey, JSON.stringify(user))
  } catch {
    // Ignore storage failures.
  }
}

export function clearSession() {
  try {
    localStorage.removeItem(tokenKey)
    localStorage.removeItem(userKey)
    sessionStorage.removeItem('story-ai.conversation.v1')
  } catch {
    // Ignore storage failures.
  }
}
