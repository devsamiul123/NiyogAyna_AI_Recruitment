export function homeFor(user) {
  if (user?.role === 'admin') return '/admin'
  return user?.role === 'candidate' ? '/candidate' : '/'
}
export function accessRedirect(user, to) {
  if (!user && !to.meta.guest) return { path: '/login', query: { next: to.path } }
  if (user && (to.meta.guest || (to.meta.interviewer && user.role !== 'interviewer') || (to.meta.admin && user.role !== 'admin'))) return homeFor(user)
  if (to.path === '/candidate' && user && user.role !== 'candidate') return homeFor(user)
}
export function loginDestination(user, next) {
  if (user?.role === 'admin') return '/admin'
  return user?.role === 'interviewer' && ['/', '/jobs', '/candidates', '/interviews', '/ai', '/profile'].includes(next) ? next : homeFor(user)
}
