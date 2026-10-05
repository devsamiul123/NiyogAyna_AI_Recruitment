<script setup>
import { reactive, ref } from 'vue'
import { accountPayload } from '../features/auth/registration'
const props = defineProps({ roles: { type: Array, default: () => [] }, submitAccount: { type: Function, required: true }, submitLabel: { type: String, default: 'Create account' } })
const form = reactive({ full_name: '', email: '', password: '', confirm_password: '', role: props.roles[0] || '' })
const saving = ref(false)
const error = ref('')
async function submit() {
  if (saving.value) return
  error.value = ''
  try {
    const payload = accountPayload(form, props.roles)
    saving.value = true
    await props.submitAccount(payload)
    Object.assign(form, { full_name: '', email: '', password: '', confirm_password: '' })
  } catch (exception) {
    error.value = exception.message || 'Could not create the account'
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <form @submit.prevent="submit"><fieldset :disabled="saving">
    <label for="account-name">Full name</label><input id="account-name" v-model="form.full_name" autocomplete="name" required maxlength="200" />
    <label for="account-email">Email</label><input id="account-email" v-model="form.email" type="email" autocomplete="username" required maxlength="254" />
    <template v-if="roles.length"><label for="account-role">Role</label><select id="account-role" v-model="form.role" required><option v-for="role in roles" :key="role" :value="role">{{ role === 'admin' ? 'Admin' : 'Interviewer' }}</option></select></template>
    <label for="account-password">Password</label><input id="account-password" v-model="form.password" type="password" autocomplete="new-password" required minlength="12" maxlength="128" aria-describedby="password-help" />
    <small id="password-help" class="muted">Use 12–128 characters.</small>
    <label for="account-confirm">Confirm password</label><input id="account-confirm" v-model="form.confirm_password" type="password" autocomplete="new-password" required minlength="12" maxlength="128" />
    <button type="submit">{{ saving ? 'Creating account…' : submitLabel }}</button>
  </fieldset></form>
</template>
