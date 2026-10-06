<script setup>
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAuth } from '../composables/useAuth'

const props = defineProps({ allowDelete: Boolean })
const { user, updateProfile, deleteAccount } = useAuth()
const router = useRouter()
const form = reactive({ full_name: '', email: '' })
const saving = ref(false)
const error = ref('')
const success = ref('')
const confirming = ref(false)
const password = ref('')

watch(user, (account) => {
  if (account) Object.assign(form, { full_name: account.full_name, email: account.email })
}, { immediate: true })

async function save() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  success.value = ''
  try {
    await updateProfile({ ...form })
    success.value = 'Profile updated.'
  } catch (exception) {
    error.value = exception.message || 'Could not update your profile'
  } finally {
    saving.value = false
  }
}

async function remove() {
  if (saving.value || !props.allowDelete || user.value?.role !== 'candidate') return
  saving.value = true
  error.value = ''
  success.value = ''
  try {
    await deleteAccount(password.value)
    await router.replace('/login')
  } catch (exception) {
    error.value = exception.message || 'Could not delete your account'
  } finally {
    password.value = ''
    saving.value = false
  }
}
</script>

<template>
  <section class="panel">
    <h2>Edit your profile</h2>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="success" class="notice" role="status">{{ success }}</p>
    <form @submit.prevent="save">
      <fieldset :disabled="saving">
        <label for="profile-name">Full name</label><input id="profile-name" v-model="form.full_name" autocomplete="name" required maxlength="200" />
        <label for="profile-email">Email</label><input id="profile-email" v-model="form.email" type="email" autocomplete="email" required maxlength="254" />
        <button type="submit">{{ saving ? 'Saving…' : 'Save profile' }}</button>
      </fieldset>
    </form>
    <section v-if="allowDelete && user?.role === 'candidate'" class="delete-account">
      <h2>Delete your account</h2>
      <p class="muted">Your account, linked candidate records, and related interviews will be permanently deleted.</p>
      <button v-if="!confirming" type="button" class="danger" :disabled="saving" @click="confirming = true">Delete account</button>
      <form v-else @submit.prevent="remove">
        <fieldset :disabled="saving">
          <label for="delete-password">Confirm your current password</label><input id="delete-password" v-model="password" type="password" autocomplete="current-password" required maxlength="128" />
          <div class="actions"><button type="submit" class="danger">{{ saving ? 'Deleting…' : 'Permanently delete account' }}</button><button type="button" class="secondary" @click="confirming = false; password = ''">Cancel</button></div>
        </fieldset>
      </form>
    </section>
  </section>
</template>
