export const statusLabel = (value) =>
  ({
    stored: 'Waiting to extract',
    queued: 'Queued',
    running: 'Processing',
    text_ready: 'Text saved · ready for AI',
    ready: 'Analyzed',
    failed: 'Needs attention',
    cancelled: 'Cancelled',
    completed_with_cancellations: 'Completed · some cancelled',
    completed: 'Completed',
    completed_with_errors: 'Completed with errors',
  })[value] || value
export const stageLabel = (value) =>
  ({
    stored: 'Stored securely',
    queued: 'Waiting for worker',
    prepare: 'Preparing CV',
    reading: 'Reading document',
    embedding_requirements: 'Preparing job vectors',
    indexing_cvs: 'Indexing and matching CVs',
    ocr: 'Reading image text',
    profile: 'Analyzing saved text',
    retry_wait: 'Waiting to retry',
    cancelled: 'Cancelled',
    saving: 'Saving data',
    complete: 'Data saved',
    failed: 'Needs attention',
  })[value] || value
export const fileSize = (value) =>
  value >= 1024 * 1024 ? (value / (1024 * 1024)).toFixed(1) + ' MB' : Math.max(1, Math.round(value / 1024)) + ' KB'
export const dateLabel = (value) =>
  value ? new Date(value).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
