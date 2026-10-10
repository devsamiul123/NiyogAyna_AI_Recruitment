<script setup>
import './cvs.css'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { request } from '../../services/api.js'
const jobs = ref([])
const jobId = ref('')
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const result = ref(null)
const generatedJobId = ref('')
const sections = ['personal_info', 'skills', 'education', 'experience', 'projects', 'certifications', 'extracurricular', 'others']
const settings = ref({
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
})
const unrelated = computed(() => 100 - settings.value.matched_percent - settings.value.close_percent)
const valid = computed(
  () => jobId.value && settings.value.sections.length && unrelated.value >= 0 && settings.value.min_years <= settings.value.max_years,
)
let stopped = false
onMounted(async () => {
  try {
    for (let offset = 0; ; offset += 100) {
      const page = await request('/cvs/jobs?limit=100&offset=' + offset)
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
  const id = jobId.value
  try {
    const response = await request('/cvs/jobs/' + id + '/synthetic', {
      method: 'POST',
      body: JSON.stringify(settings.value),
      timeoutMs: 120000,
    })
    if (!stopped) {
      result.value = response
      generatedJobId.value = id
    }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped) busy.value = false
  }
}
</script>
<template>
  <div class="cv-page cv-synthetic-page">
    <div class="page-header">
      <div>
        <p class="cv-eyebrow">Interviewer / Testing tools</p>
        <h1>Synthetic CVs</h1>
        <p>Create fictional CVs to test collection, text extraction, OCR and AI analysis.</p>
      </div>
    </div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="loading" class="cv-caption">Loading your jobs…</p>
    <form v-else class="cv-synthetic-layout" @submit.prevent="generate">
      <fieldset class="panel cv-generator-form" :disabled="busy">
        <div class="cv-section-heading">
          <span class="cv-section-number">01</span>
          <div>
            <h2>Choose the dataset</h2>
            <p class="cv-caption">Generated CVs are saved to the selected job, waiting for extraction.</p>
          </div>
        </div>
        <label for="synthetic-job">Job description</label>
        <select id="synthetic-job" v-model="jobId" required>
          <option value="">Choose your job</option>
          <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
        </select>
        <div class="cv-model-fields">
          <div>
            <label for="synthetic-count">Number of CVs</label>
            <input id="synthetic-count" v-model.number="settings.count" type="number" min="1" max="50" step="1" required />
          </div>
          <div>
            <label for="synthetic-format">File format</label>
            <select id="synthetic-format" v-model="settings.file_type">
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
            </select>
          </div>
        </div>
        <div class="cv-model-fields">
          <div>
            <label for="synthetic-matching">Matching (%)</label>
            <input id="synthetic-matching" v-model.number="settings.matched_percent" type="number" min="0" max="100" step="1" required />
          </div>
          <div>
            <label for="synthetic-close">Close match (%)</label>
            <input id="synthetic-close" v-model.number="settings.close_percent" type="number" min="0" max="100" step="1" required />
          </div>
        </div>
        <div class="cv-mix-bar" aria-hidden="true">
          <span :style="{ width: settings.matched_percent + '%' }"></span>
          <span :style="{ width: settings.close_percent + '%' }"></span>
          <span :style="{ width: Math.max(0, unrelated) + '%' }"></span>
        </div>
        <p class="cv-caption">
          {{ settings.matched_percent }}% matching · {{ settings.close_percent }}% close · {{ unrelated }}% unrelated. Counts are rounded to
          the requested total.
        </p>
        <label for="synthetic-skills">Job-relevant skills (optional)</label>
        <textarea
          id="synthetic-skills"
          v-model="settings.relevant_skills"
          maxlength="1500"
          rows="2"
          placeholder="Python, FastAPI, PostgreSQL — leave blank to use terms from the JD"
        ></textarea>
        <label for="synthetic-unrelated-role">Unrelated role</label>
        <input id="synthetic-unrelated-role" v-model="settings.unrelated_role" maxlength="120" required />
        <label for="synthetic-unrelated-skills">Unrelated skills</label>
        <textarea id="synthetic-unrelated-skills" v-model="settings.unrelated_skills" maxlength="1500" rows="2" required></textarea>
      </fieldset>
      <div>
        <fieldset class="panel cv-generator-form" :disabled="busy">
          <div class="cv-section-heading">
            <span class="cv-section-number">02</span>
            <div>
              <h2>Customize the content</h2>
              <p class="cv-caption">Include only the sections you want to test.</p>
            </div>
          </div>
          <div class="cv-section-options">
            <label v-for="section in sections" :key="section">
              <input v-model="settings.sections" type="checkbox" :value="section" />
              <span>{{ section.replace('_', ' ').replace(/^./, (value) => value.toUpperCase()) }}</span>
            </label>
          </div>
          <div class="cv-model-fields">
            <div>
              <label for="synthetic-min-years">Minimum experience (years)</label>
              <input id="synthetic-min-years" v-model.number="settings.min_years" type="number" min="0" max="40" step="1" required />
            </div>
            <div>
              <label for="synthetic-max-years">Maximum experience (years)</label>
              <input id="synthetic-max-years" v-model.number="settings.max_years" type="number" min="0" max="40" step="1" required />
            </div>
          </div>
          <div class="cv-model-fields">
            <div>
              <label for="synthetic-images">Image-based CVs (%)</label>
              <input id="synthetic-images" v-model.number="settings.scanned_percent" type="number" min="0" max="100" step="1" required />
            </div>
            <div>
              <label for="synthetic-seed">Random seed</label>
              <input id="synthetic-seed" v-model.number="settings.seed" type="number" min="0" max="2147483647" step="1" required />
            </div>
          </div>
          <p class="cv-caption">
            Image-based files exercise OCR in either format. A seed reproduces the same fictional content. Close matches use fewer relevant
            skills and up to two years of experience.
          </p>
          <label for="synthetic-email">Email address for all generated CVs (optional)</label>
          <input id="synthetic-email" v-model.trim="settings.email" type="email" maxlength="320" placeholder="demo@example.com" aria-describedby="synthetic-email-help" />
          <p id="synthetic-email-help" class="cv-caption">Use one demo inbox for every CV in this generation. Leave blank for separate fictional email addresses.</p>
          <label for="synthetic-notes">Additional content</label>
          <textarea
            id="synthetic-notes"
            v-model="settings.notes"
            maxlength="2000"
            rows="4"
            placeholder="Extra details to include in each fictional CV"
          ></textarea>
          <p class="cv-caption">
            Template-based generation runs locally. Match labels describe the intended test mix; they are not candidate scores. All CVs use
            fictional identities. Email addresses use example.invalid unless you provide a shared demo address.
          </p>
          <button class="cv-extract-button" :disabled="busy || !valid" type="submit">
            {{ busy ? 'Generating and saving…' : 'Generate ' + settings.count + ' test CVs' }}
          </button>
        </fieldset>
      </div>
    </form>
    <section v-if="result" class="panel cv-generated-results" aria-live="polite">
      <div class="cv-section-heading">
        <div>
          <h2>{{ result.stored }} test CVs saved</h2>
          <p class="cv-caption">
            {{ result.distribution.matching }} matching · {{ result.distribution.close }} close ·
            {{ result.distribution.unrelated }} unrelated · {{ result.image_based }} image-based
          </p>
        </div>
        <div class="actions">
          <a class="button secondary" :href="'/api/v1/cvs/jobs/' + generatedJobId + '/synthetic/' + result.set_id + '/download'">
            Download ZIP + manifest
          </a>
          <RouterLink class="button" :to="'/cv-library/' + generatedJobId">Open CV library →</RouterLink>
        </div>
      </div>
      <p class="cv-caption">Next: extract text in the CV library, review the saved content, then run AI analysis when ready.</p>
      <details class="cv-batch-files">
        <summary>View generated files</summary>
        <ul>
          <li v-for="file in result.files" :key="file.id">
            <div>
              <strong>{{ file.filename }}</strong>
              <span>
                {{ file.synthetic_details.intended_match }} · {{ file.synthetic_details.image_based ? 'image-based' : 'native text' }}
              </span>
            </div>
            <a :href="'/api/v1/cvs/jobs/' + generatedJobId + '/files/' + file.id + '/download'">Download</a>
          </li>
        </ul>
      </details>
    </section>
  </div>
</template>
