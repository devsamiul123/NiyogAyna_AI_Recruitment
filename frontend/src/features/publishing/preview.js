export function isFormEditLink(value) {
  return /^https:\/\/docs\.google\.com\/forms\/(?:u\/\d+\/)?d\/[A-Za-z0-9_-]+\/edit\/?(?:[?#][^\s\\]*)?$/.test(value.trim())
}

export function postingText(job, platform, applicationUrl, formUrl = '') {
  let title = job.title.trim().replace(/\s+/g, ' ')
  const links = applicationUrl + (formUrl ? '\n' + formUrl : '')
  if (platform === 'bluesky') {
    const available = 300 - Array.from(links).length - 2
    if (available < 1) return { text: title + '\n\n' + links, tooLong: true }
    const characters = Array.from(title)
    if (characters.length > available) title = characters.slice(0, available - 1).join('').trimEnd() + '…'
    return { text: title + '\n\n' + links, tooLong: false }
  }
  return { text: title + '\n\n' + job.description + '\n\n' + applicationUrl + (formUrl ? '\nGoogle Form: ' + formUrl : ''), tooLong: false }
}
