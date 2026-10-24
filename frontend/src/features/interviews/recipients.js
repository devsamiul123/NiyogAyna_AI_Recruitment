export function recipientRows(applicants, scores, reserved = [], sessions = []) {
  const sessionCandidates = new Map(sessions.filter(session => session.cv_id).map(session => [session.cv_id, session.candidate_id]))
  scores = scores.map(score => ({ ...score, candidate_id: score.candidate_id || sessionCandidates.get(score.cv_id) }))
  const used = new Set()
  const row = (applicant, score) => ({
    id: applicant?.id || score.id,
    candidate_id: applicant?.id || score?.candidate_id,
    score_id: score?.id,
    cv_id: score?.cv_id,
    contact: score?.contact || { name: applicant?.full_name || score?.filename, email: applicant?.email || '' },
    filename: score?.filename || '',
    name: applicant?.full_name || score?.contact?.name || score?.filename,
    result: score?.result,
    match: score?.match,
    stale: Boolean(score?.stale),
    reserved: reserved.includes(score?.cv_id),
  })
  const rows = applicants.map(applicant => {
    const score = scores.find(score => score.candidate_id === applicant.id) || scores.find(score => !score.candidate_id &&
      applicant.email && score.contact?.email?.toLowerCase() === applicant.email.toLowerCase() && !used.has(score.id))
    if (score) {
      used.add(score.id)
      for (const other of scores) if (other.candidate_id === applicant.id) used.add(other.id)
    }
    return row(applicant, score)
  })
  return [...rows.filter(row => row.score_id), ...scores.filter(score => !used.has(score.id)).map(score => row(null, score))]
}
