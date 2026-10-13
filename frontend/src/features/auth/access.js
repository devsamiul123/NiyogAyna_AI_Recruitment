export function homeFor(user) {
  if (user?.role === 'admin') return '/admin'
  return user?.role === 'candidate' ? '/candidate/jobs' : '/'
}
export function accessRedirect(user, to) {
  if (to.meta.public) return
  if (!user && !to.meta.guest) return { path: '/login', query: { next: to.fullPath || to.path } }
  if (user && (to.meta.guest || (to.meta.interviewer && user.role !== 'interviewer') || (to.meta.admin && user.role !== 'admin') || (to.meta.candidate && user.role !== 'candidate'))) return homeFor(user)
  if (to.path === '/candidate' && user && user.role !== 'candidate') return homeFor(user)
}
export function loginDestination(user, next) {
  if (user?.role === 'admin') return '/admin'
  if (user?.role === 'candidate') return candidateReturn(next) || homeFor(user)
  return user?.role === 'interviewer' && (['/', '/jobs', '/candidates', '/interviews', '/ai', '/profile'].includes(next) || /^\/interviews\/[0-9a-f-]{36}$/i.test(next)) ? next : homeFor(user)
}

export function candidateReturn(value) {
  if (typeof value !== 'string' || !value.startsWith('/candidate/') || value.startsWith('//') || /[\\\r\n]/.test(value)) return ''
  try {
    const url = new URL(value, 'https://internal.invalid')
    const uuid = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    if (url.origin !== 'https://internal.invalid' || url.hash || !new RegExp('^/candidate/(jobs|applications|interviews)(/' + uuid + ')?$', 'i').test(url.pathname)) return ''
    const keys = [...url.searchParams.keys()]
    if (keys.length && (url.pathname !== '/candidate/jobs' || keys.length !== 1 || keys[0] !== 'job' || !new RegExp('^' + uuid + '$', 'i').test(url.searchParams.get('job')))) return ''
    return url.pathname + url.search
  } catch { return '' }
}
