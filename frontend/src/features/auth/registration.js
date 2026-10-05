export function accountPayload(form, roles = []) {
  if (form.password !== form.confirm_password) throw new Error('Passwords do not match')
  const payload = { full_name: form.full_name, email: form.email, password: form.password }
  if (roles.length) {
    if (!roles.includes(form.role)) throw new Error('Select a valid role')
    payload.role = form.role
  }
  return payload
}
