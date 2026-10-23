export const defaultBody = 'Hello {{candidate_name}},\n\nYou are invited to interview for {{job_title}}.\n\nInterview time: {{interview_time}}\nMeeting link: {{meeting_url}}\n\nPlease use the meeting link at the scheduled time.\n\nRecruitment team'
const fields = ['candidate_name', 'job_title', 'interview_time', 'meeting_url']
export function templateError(value) {
  const tokens = [...value.matchAll(/\{\{\s*([a-z_]+)\s*\}\}/g)].map(match => match[1])
  const rest = value.replace(/\{\{\s*([a-z_]+)\s*\}\}/g, '')
  if (rest.includes('{{') || rest.includes('}}') || tokens.some(token => !fields.includes(token))) return 'Use candidate_name, job_title, interview_time or meeting_url placeholders.'
  if (!tokens.includes('candidate_name') || !tokens.includes('meeting_url')) return 'Keep {{candidate_name}} and {{meeting_url}} in the email body.'
  if (tokens.length > 32 || value.length > 6000 || /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(value)) return 'Use a shorter email body without unsupported characters.'
  return ''
}
export const renderBody = (template, values) => template.replace(/\{\{\s*([a-z_]+)\s*\}\}/g, (_, key) => values[key] ?? '')
export function formatMailTime(value) {
  const date = new Date(value)
  if (!value || !Number.isFinite(date.getTime())) return ''
  const pad = value => String(value).padStart(2, '0')
  const month = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][date.getUTCMonth()]
  return `${pad(date.getUTCDate())} ${month} ${date.getUTCFullYear()} at ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())} UTC`
}
