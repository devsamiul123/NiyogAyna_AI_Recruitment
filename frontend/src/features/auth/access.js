export function homeFor(user) {
  return user?.role === 'candidate' ? '/candidate' : '/'
}
export function accessRedirect(user, to) {
  if (!user && !to.meta.guest) return { path: '/login', query: { next: to.path } }
  if (user && (to.meta.guest || (to.meta.interviewer && user.role !== 'interviewer'))) return homeFor(user)
  if (to.path === '/candidate' && user?.role === 'interviewer') return '/'
}
export function loginDestination(user, next) {
  return user?.role === 'interviewer' && ['/', '/jobs', '/candidates', '/interviews'].includes(next) ? next : homeFor(user)
}
