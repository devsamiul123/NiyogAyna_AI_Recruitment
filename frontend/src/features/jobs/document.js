export function documentBlocks(text = '') {
  const blocks = []
  let paragraph = []
  function flush() {
    if (paragraph.length) blocks.push({ type: 'paragraph', text: paragraph.join('\n') })
    paragraph = []
  }
  const legacyHeadings = new Set(['Company overview', 'Responsibilities', 'Skills', 'Qualifications', 'Experience', 'Job details'])
  for (const line of text.split('\n')) {
    const heading = line.match(/^(#{1,6})\s+(.+?)\s*#*$/)
    const bullet = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.+)$/)
    if (heading || legacyHeadings.has(line.trim())) {
      flush()
      blocks.push({ type: 'heading', level: heading ? Math.min(4, Math.max(2, heading[1].length)) : 2, text: heading ? heading[2] : line.trim() })
    } else if (bullet) {
      flush()
      const previous = blocks.at(-1)
      if (previous?.type === 'list') previous.items.push(bullet[1])
      else blocks.push({ type: 'list', items: [bullet[1]] })
    } else if (!line.trim()) flush()
    else paragraph.push(line)
  }
  flush()
  return blocks
}

export function inlineText(text) {
  return text.split(/(\*\*[^*]+\*\*)/g).filter(Boolean).map(value => ({ bold: value.startsWith('**') && value.endsWith('**'), text: value.startsWith('**') && value.endsWith('**') ? value.slice(2, -2) : value }))
}

export function executionEvents(events, generationId) {
  return events.filter(event => !generationId || event.job_id === generationId)
    .sort((left, right) => new Date(left.created_at) - new Date(right.created_at) || left.id.localeCompare(right.id))
    .map((event, index) => ({ ...event, sequence: event.sequence ?? index + 1 }))
    .reverse()
}
