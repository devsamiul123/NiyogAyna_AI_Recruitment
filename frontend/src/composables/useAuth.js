import { computed, readonly, ref } from 'vue'
import { request } from '../services/api.js'
import { homeFor } from '../features/auth/access.js'

const user = ref(null)
const sessionError = ref('')
const home = computed(() => homeFor(user.value))
let initialized = false
let pending = null

export function clearSession() {
  user.value = null
  initialized = true
}

async function restore() {
  if (initialized) return
  if (pending) return pending
  pending = (async () => {
    try {
      user.value = await request('/auth/me')
      sessionError.value = ''
      initialized = true
    } catch (error) {
      user.value = null
      if (error.status === 401) {
        sessionError.value = ''
        initialized = true
      }
      else {
        sessionError.value = error.message || 'Could not check your session'
        throw error
      }
    } finally {
      pending = null
    }
  })()
  return pending
}

async function login(payload) {
  user.value = await request('/auth/login', { method: 'POST', body: JSON.stringify(payload) })
  sessionError.value = ''
  initialized = true
}

async function logout() {
  await request('/auth/logout', { method: 'POST' })
  clearSession()
}

async function updateProfile(payload) {
  user.value = await request('/auth/me', { method: 'PATCH', body: JSON.stringify(payload) })
}

async function deleteAccount(password) {
  await request('/auth/me', { method: 'DELETE', body: JSON.stringify({ password }) })
  clearSession()
}

export function useAuth() {
  return { user: readonly(user), sessionError: readonly(sessionError), home, restore, login, logout, updateProfile, deleteAccount }
}
