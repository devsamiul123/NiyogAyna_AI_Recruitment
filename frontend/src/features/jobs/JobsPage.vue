<script setup>
import { onMounted, reactive, ref } from 'vue'
import RequestState from '../../components/RequestState.vue'
import { useFoundation } from '../../composables/useFoundation'
import { useAuth } from '../../composables/useAuth'
import { request } from '../../services/api'

const { jobs, loading, saving, error, load, save } = useFoundation()
const form = reactive({ title: '', description: '' })
const { user } = useAuth()
const editing = ref(null)
const editForm = reactive({ title: '', description: '' })
const updating = ref(false)
const editError = ref('')

function edit(job) {
  editing.value = job.id
  Object.assign(editForm, { title: job.title, description: job.description })
  editError.value = ''
}

async function updateJob() {
  if (updating.value) return
  updating.value = true
  editError.value = ''
  try {
    await request(`/jobs/${editing.value}`, { method: 'PATCH', body: JSON.stringify(editForm) })
    editing.value = null
    await load()
  } catch (exception) {
    editError.value = exception.message || 'Could not update the job'
  } finally {
    updating.value = false
  }
}

async function submit() {
  if (await save('jobs', { ...form })) Object.assign(form, { title: '', description: '' })
}

onMounted(load)
</script>

<template>
  <header class="page-header"><p class="eyebrow">JOBS</p><h1>Job records</h1><p class="muted">Start with a title and a short description.</p></header>
  <RequestState :loading="loading" :error="error" @retry="load" />
  <div class="workspace-grid">
    <section class="panel"><h2>Add a job</h2><form @submit.prevent="submit"><fieldset :disabled="saving || loading">
      <label for="job-title">Job title</label><input id="job-title" v-model="form.title" required maxlength="200" placeholder="Frontend developer" />
      <label for="job-description">Description</label><textarea id="job-description" v-model="form.description" required maxlength="10000" rows="5" placeholder="Briefly describe the role"></textarea>
      <button type="submit">{{ saving ? 'Saving…' : 'Save job' }}</button>
    </fieldset></form></section>
    <section class="panel"><h2>All jobs <span class="count">{{ jobs.length }}</span></h2>
      <p v-if="!loading && !jobs.length" class="empty">No jobs yet. Add one to get started.</p>
      <article v-for="job in jobs" :key="job.id" class="record">
        <form v-if="editing === job.id" @submit.prevent="updateJob">
          <p v-if="editError" class="notice error" role="alert">{{ editError }}</p>
          <fieldset :disabled="updating">
            <label :for="`edit-title-${job.id}`">Job title</label><input :id="`edit-title-${job.id}`" v-model="editForm.title" required maxlength="200" />
            <label :for="`edit-description-${job.id}`">Description</label><textarea :id="`edit-description-${job.id}`" v-model="editForm.description" required maxlength="10000" rows="5" />
            <div class="actions"><button type="submit">{{ updating ? 'Saving…' : 'Save changes' }}</button><button type="button" class="secondary" @click="editing = null">Cancel</button></div>
          </fieldset>
        </form>
        <template v-else><h3>{{ job.title }}</h3><p class="record-description">{{ job.description }}</p><button v-if="job.owner_id === user?.id" type="button" @click="edit(job)">Edit job</button></template>
      </article>
    </section>
  </div>
</template>
