<script setup>
import { onMounted, onUnmounted, ref, watch } from "vue";
const props = defineProps({
  candidate: { type: Object, required: true },
  jobId: { type: String, required: true },
  busy: Boolean,
  error: String,
});
const emit = defineEmits(["close", "save-contact"]);
const drawer = ref(null);
const previousFocus = document.activeElement;
const previousOverflow = document.body.style.overflow;
const editing = ref(false);
const contact = ref({ name: "", email: "", phone: "", address: "" });
const titles = {
  technical_skills: "Technical skills",
  relevant_experience: "Relevant experience",
  qualifications: "Qualifications",
};
const categories = {
  personal_info: "Personal information",
  skills: "Skills",
  education: "Education",
  experience: "Experience",
  projects: "Projects",
  certifications: "Certifications",
  extracurricular: "Extracurricular activities",
  others: "Other information",
};
watch(
  () => props.candidate.contact,
  (value) => {
    contact.value = Object.fromEntries(
      Object.keys(contact.value).map((key) => [key, value[key] || ""]),
    );
    editing.value = false;
  },
  { immediate: true },
);
function closeOnEscape(event) {
  if (event.key === "Escape") emit("close");
}
function trapFocus(event) {
  if (event.key !== "Tab") return;
  const elements = [
    ...drawer.value.querySelectorAll(
      'button, a[href], input, summary, [tabindex="0"]',
    ),
  ].filter((element) => !element.disabled && element.getClientRects().length);
  const first = elements[0];
  const last = elements.at(-1);
  if (
    event.shiftKey &&
    (document.activeElement === first ||
      document.activeElement === drawer.value)
  ) {
    event.preventDefault();
    last?.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first?.focus();
  }
}
onMounted(() => {
  window.addEventListener("keydown", closeOnEscape);
  document.body.style.overflow = "hidden";
  drawer.value.focus();
});
onUnmounted(() => {
  window.removeEventListener("keydown", closeOnEscape);
  document.body.style.overflow = previousOverflow;
  previousFocus?.focus();
});
</script>
<template>
  <div class="scr-detail-overlay">
    <button
      class="scr-detail-scrim"
      aria-label="Close candidate details"
      @click="emit('close')"
    ></button>
    <section
      ref="drawer"
      class="scr-detail-drawer"
      @keydown="trapFocus"
      role="dialog"
      aria-modal="true"
      aria-labelledby="candidate-detail-title"
      tabindex="-1"
    >
      <header class="scr-detail-header">
        <div>
          <p class="eyebrow">CANDIDATE REVIEW</p>
          <h2 id="candidate-detail-title">
            {{ candidate.contact.name || candidate.filename }}
          </h2>
          <span class="scr-caption"
            >{{ candidate.filename }} · Job version
            {{ candidate.job_version }}</span
          >
        </div>
        <button class="secondary" @click="emit('close')">Close</button>
      </header>
      <div class="scr-detail-body">
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
        <p v-if="candidate.stale" class="notice">
          This result refers to older job or CV content. Re-run matching and
          scoring for a current assessment.
        </p>
        <div class="scr-score-hero">
          <div>
            <span>Weighted job score</span>
            <strong>
              {{ candidate.result.total_score.toFixed(1) }}
              <small>/100</small>
            </strong>
          </div>
          <span class="scr-badge" :class="'scr-' + candidate.match.label">
            {{
              candidate.match.label === "matching"
                ? "Semantic match"
                : "Close semantic match"
            }}
          </span>
        </div>
        <div class="scr-standout">
          <span class="scr-caption">STANDOUT EVIDENCE</span>
          <p>{{ candidate.result.exceptional_highlight }}</p>
          <details v-if="candidate.result.exceptional_evidence">
            <summary>View source</summary>
            <blockquote>
              {{ candidate.result.exceptional_evidence.quote }}
            </blockquote>
            <span class="scr-caption">{{
              candidate.result.exceptional_evidence.location
            }}</span>
          </details>
        </div>
        <section class="scr-detail-section">
          <div class="scr-section-heading">
            <h3>Contact information</h3>
            <button class="scr-link-button" @click="editing = !editing">
              {{ editing ? "Cancel edit" : "Review / edit" }}
            </button>
          </div>
          <form
            v-if="editing"
            @submit.prevent="emit('save-contact', candidate.cv_id, contact)"
          >
            <label for="candidate-name">Full name</label>
            <input id="candidate-name" v-model="contact.name" maxlength="200" />
            <label for="candidate-email">Email</label>
            <input
              id="candidate-email"
              v-model="contact.email"
              type="email"
              maxlength="320"
            />
            <label for="candidate-phone">Phone</label>
            <input
              id="candidate-phone"
              v-model="contact.phone"
              maxlength="80"
            />
            <label for="candidate-address">Address</label>
            <input
              id="candidate-address"
              v-model="contact.address"
              maxlength="500"
            />
            <button :disabled="busy">Save reviewed contact details</button>
          </form>
          <dl v-else class="scr-contact-grid">
            <div>
              <dt>Name</dt>
              <dd>{{ candidate.contact.name || "Not found · review CV" }}</dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd>
                {{ candidate.contact.email || "Missing · add before emailing" }}
              </dd>
            </div>
            <div>
              <dt>Phone</dt>
              <dd>{{ candidate.contact.phone || "Not provided" }}</dd>
            </div>
            <div>
              <dt>Address</dt>
              <dd>{{ candidate.contact.address || "Not provided" }}</dd>
            </div>
          </dl>
          <p class="scr-caption">
            {{
              candidate.contact.confirmed
                ? "Contact details reviewed by the interviewer."
                : "Review contact details against the original CV before emailing."
            }}
            Contact details do not affect scoring.
          </p>
        </section>
        <section class="scr-detail-section">
          <h3>Score breakdown</h3>
          <article
            v-for="(dimension, key) in candidate.result.dimensions"
            :key="key"
            class="scr-dimension"
          >
            <div class="scr-section-heading">
              <strong>{{ titles[key] }}</strong>
              <span>
                <strong>{{ dimension.score }}</strong>
                /100 · {{ dimension.weight }}% weight
              </span>
            </div>
            <div class="scr-mini-track">
              <span :style="{ width: dimension.score + '%' }"></span>
            </div>
            <p>{{ dimension.reason }}</p>
            <small class="scr-caption"
              >{{ dimension.contribution.toFixed(2) }} points contributed to the
              total</small
            >
            <details v-if="dimension.evidence">
              <summary>Supporting CV evidence</summary>
              <blockquote>{{ dimension.evidence.quote }}</blockquote>
              <span class="scr-caption">{{ dimension.evidence.location }}</span>
            </details>
          </article>
        </section>
        <section class="scr-detail-section">
          <h3>Extracted CV information</h3>
          <details
            v-for="(label, key) in categories"
            :key="key"
            class="scr-profile-section"
            :open="['skills', 'experience'].includes(key)"
          >
            <summary>{{ label }}</summary>
            <p>
              {{
                candidate.result.profile[key] || "Not found in the supplied CV."
              }}
            </p>
          </details>
        </section>
        <section class="scr-detail-section">
          <div class="scr-section-heading">
            <h3>Original evidence</h3>
            <a
              class="button secondary"
              :href="
                '/api/v1/cvs/jobs/' +
                jobId +
                '/files/' +
                candidate.cv_id +
                '/download'
              "
              >Download CV</a
            >
          </div>
          <details class="scr-profile-section">
            <summary>
              Full saved text · {{ candidate.sections?.length || 0 }} sections
            </summary>
            <article
              v-for="(section, index) in candidate.sections"
              :key="index"
            >
              <h4>{{ section.location }}</h4>
              <p>{{ section.text }}</p>
            </article>
          </details>
        </section>
        <p class="scr-caption">
          AI-assisted assessment of supplied evidence. Review scores and gaps
          before making a decision.
        </p>
      </div>
    </section>
  </div>
</template>
