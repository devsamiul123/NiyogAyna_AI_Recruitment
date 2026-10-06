export const activeStatuses = new Set(['queued', 'running', 'retry_wait'])
export function statusLabel(status) {
  return { queued: 'Queued', running: 'Running', retry_wait: 'Retry scheduled', succeeded: 'Completed', failed: 'Failed' }[status] || status
}
export function canRetry(job) {
  return job?.status === 'failed'
}
