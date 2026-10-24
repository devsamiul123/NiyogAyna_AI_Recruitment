<script setup>
import './cvs.css'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { request } from '../../../shared/services/api.js'
const props = defineProps({ jobId: { type: String, default: '' } })
const jobs = ref([]),
  jobId = ref(props.jobId),
  generatedJobId = ref('')
const loading = ref(true),
  busy = ref(false),
  error = ref(''),
  result = ref(null)
const sections = [
  'personal_info',
  'skills',
  'education',
  'experience',
  'projects',
  'certifications',
  'extracurricular',
  'others'
]
const defaults = () => ({
  count: 12,
  file_type: 'pdf',
  matched_percent: 40,
  close_percent: 40,
  scanned_percent: 0,
  min_years: 0,
  max_years: 8,
  relevant_skills: '',
  unrelated_role: 'Bakery assistant',
  unrelated_skills: 'Baking, food preparation, inventory, customer service',
  notes: '',
  email: '',
  sections: [...sections],
  seed: 42,
  create_accounts: true
})
const settings = ref(defaults())
const unrelated = computed(() => 100 - settings.value.matched_percent - settings.value.close_percent)
const valid = computed(
  () =>
    jobId.value &&
    settings.value.count >= 1 &&
    settings.value.count <= 50 &&
    settings.value.sections.length &&
    unrelated.value >= 0 &&
    settings.value.min_years <= settings.value.max_years
)
let stopped = false
onMounted(async () => {
  try {
    for (let offset = 0; ; offset += 100) {
      const page = await request('/cv-workspace/jobs?limit=100&offset=' + offset)
      if (stopped) return
      jobs.value.push(...page)
      if (page.length < 100) break
    }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped) loading.value = false
  }
})
onUnmounted(() => {
  stopped = true
})
async function generate() {
  if (busy.value || !valid.value) return
  busy.value = true
  error.value = ''
  const id = jobId.value,
    payload = { ...settings.value, sections: [...settings.value.sections] }
  jobId.value = props.jobId
  settings.value = defaults()
  settings.value.count = null
  try {
    const response = await request('/cv-workspace/jobs/' + id + '/synthetic', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 120000
    })
    if (!stopped && (!props.jobId || props.jobId === id)) {
      result.value = response
      generatedJobId.value = id
    }
  } catch (exception) {
    if (!stopped && (!props.jobId || props.jobId === id)) error.value = exception.message
  } finally {
    if (!stopped) busy.value = false
  }
}
watch(() => props.jobId, (id) => {
  jobId.value = id
  result.value = null
  error.value = ''
  settings.value = defaults()
})
</script>
<template>
  <div class="cv-page dummy-page">
    <header class="page-header">
      <RouterLink v-if="props.jobId" :to="'/cv-workspace/' + props.jobId" class="cv-back">Back to Applied Jobs collection</RouterLink>
      <h1>Generate dummy applications</h1>
      <p>Create fictional CVs and candidate accounts for this job to test the application workflow.</p>
    </header>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status">Loading jobs...</p>
    <form v-else class="panel" @submit.prevent="generate">
      <fieldset :disabled="busy">
        <h2>Create dummy applications</h2>
        <div class="compact-fields">
          <div>
            <label for="synthetic-job">Job</label
            ><select id="synthetic-job" v-model="jobId" required :disabled="!!props.jobId">
              <option value="">Choose a job</option>
              <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
            </select>
          </div>
          <div>
            <label for="synthetic-count">CV count</label
            ><input id="synthetic-count" v-model.number="settings.count" type="number" min="1" max="50" required />
          </div>
          <div>
            <label for="synthetic-format">Format</label
            ><select id="synthetic-format" v-model="settings.file_type">
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
            </select>
          </div>
        </div>
        <div class="compact-fields">
          <div>
            <label for="synthetic-matching">Matching (%)</label
            ><input id="synthetic-matching" v-model.number="settings.matched_percent" type="number" min="0" max="100" />
          </div>
          <div>
            <label for="synthetic-close">Close (%)</label
            ><input id="synthetic-close" v-model.number="settings.close_percent" type="number" min="0" max="100" />
          </div>
          <div>
            <label>Unrelated (%)</label><output class="compact-output">{{ unrelated }}</output>
          </div>
        </div>
        <label class="compact-check"
          ><input v-model="settings.create_accounts" type="checkbox" /> Create candidate accounts and submitted
          applications</label
        >
        <details class="dummy-customization">
          <summary>Customize content, OCR and experience</summary>
          <div class="compact-fields">
            <div>
              <label for="synthetic-skills">Relevant skills</label
              ><input
                id="synthetic-skills"
                v-model="settings.relevant_skills"
                maxlength="1500"
                placeholder="Leave empty to use job wording"
              />
            </div>
            <div>
              <label for="synthetic-role">Unrelated role</label
              ><input id="synthetic-role" v-model="settings.unrelated_role" required maxlength="120" />
            </div>
            <div>
              <label for="synthetic-unrelated">Unrelated skills</label
              ><input id="synthetic-unrelated" v-model="settings.unrelated_skills" required maxlength="1500" />
            </div>
          </div>
          <div class="compact-fields">
            <div>
              <label for="synthetic-min-years">Minimum years</label
              ><input id="synthetic-min-years" v-model.number="settings.min_years" type="number" min="0" max="40" />
            </div>
            <div>
              <label for="synthetic-max-years">Maximum years</label
              ><input id="synthetic-max-years" v-model.number="settings.max_years" type="number" min="0" max="40" />
            </div>
            <div>
              <label for="synthetic-images">Image-based CVs (%)</label
              ><input id="synthetic-images" v-model.number="settings.scanned_percent" type="number" min="0" max="100" />
            </div>
            <div>
              <label for="synthetic-seed">Seed</label
              ><input id="synthetic-seed" v-model.number="settings.seed" type="number" min="0" max="2147483647" />
            </div>
          </div>
          <div class="cv-section-options">
            <label v-for="section in sections" :key="section"
              ><input v-model="settings.sections" type="checkbox" :value="section" />{{
                section.replace('_', ' ')
              }}</label
            >
          </div>
          <label for="synthetic-email">Shared CV contact email (optional)</label
          ><input
            id="synthetic-email"
            v-model.trim="settings.email"
            type="email"
            maxlength="320"
            placeholder="demo@example.com"
          />
          <p class="cv-caption">
            Account login emails remain unique. This address changes only the fictional CV contact.
          </p>
          <label for="synthetic-notes">Additional content</label
          ><textarea id="synthetic-notes" v-model="settings.notes" rows="2" maxlength="2000"></textarea>
        </details>
        <div class="actions">
          <button :disabled="busy || !valid">{{ busy ? 'Generating...' : 'Generate dummy applications' }}</button
          ><span class="cv-caption">Local templates. New files await extraction; no email is sent.</span>
        </div>
      </fieldset>
    </form>
    <section v-if="result" class="panel" aria-live="polite">
      <div class="compact-heading">
        <h2>{{ result.stored }} dummy CVs saved</h2>
        <a
          class="button secondary"
          :href="'/api/v1/cv-workspace/jobs/' + generatedJobId + '/synthetic/' + result.set_id + '/download'"
          >Download ZIP</a
        ><RouterLink class="button secondary" :to="'/cv-workspace/' + generatedJobId">Open Applied Jobs collection</RouterLink>
      </div>
      <p class="cv-caption">
        {{ result.distribution.matching }} matching - {{ result.distribution.close }} close -
        {{ result.distribution.unrelated }} unrelated. Extract > analyze > semantic match > score.
      </p>
      <details v-if="result.credentials?.length" open>
        <summary>Candidate login credentials - save these now</summary>
        <p class="cv-caption">
          Passwords are displayed once and stored only as hashes. They are not included in the CV ZIP.
        </p>
        <div class="compact-table-wrap">
          <table class="compact-table">
            <thead>
              <tr>
                <th>Username / email</th>
                <th>Password</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="account in result.credentials" :key="account.cv_id">
                <td>{{ account.username }}</td>
                <td>
                  <code>{{ account.password }}</code>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </section>
  </div>
</template>
