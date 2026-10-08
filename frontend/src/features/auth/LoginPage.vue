<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth } from '../../composables/useAuth'
import { candidateReturn, loginDestination } from './access'
const { user, sessionError, login } = useAuth()
const route = useRoute()
const router = useRouter()
const form = reactive({ email: '', password: '' })
const saving = ref(false)
const error = ref('')
async function submit() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await login({ email: form.email, password: form.password })
    await router.replace(loginDestination(user.value, route.query.next))
  } catch (exception) {
    error.value = exception.message || 'Could not sign in'
  } finally {
    form.password = ''
    saving.value = false
  }
}
</script>
<template>
  <section class="panel login-panel">
    <header class="page-header"><p class="eyebrow">NIYOGAYNA</p><h1>Sign in</h1><p class="muted">Sign in to your account.</p></header>
    <p v-if="route.query.registered === '1'" class="notice" role="status">Your candidate account is ready. Sign in to continue.</p>
    <p v-if="error || sessionError" class="notice error" role="alert">{{ error || sessionError }}</p>
    <form @submit.prevent="submit"><fieldset :disabled="saving">
      <label for="login-email">Email</label><input id="login-email" v-model="form.email" type="email" autocomplete="username" required maxlength="254" />
      <label for="login-password">Password</label><input id="login-password" v-model="form.password" type="password" autocomplete="current-password" required maxlength="128" />
      <button type="submit">{{ saving ? 'Signing in…' : 'Sign in' }}</button>
    </fieldset></form>
    <p class="candidate-note">New candidate? <RouterLink :to="{ path: '/register', query: candidateReturn(route.query.next) ? { next: candidateReturn(route.query.next) } : {} }">Create an account</RouterLink></p>
  </section>
</template>
