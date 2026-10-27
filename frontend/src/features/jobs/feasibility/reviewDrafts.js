const notes = new Map()

export function storeRequirementReview(job, scenario) {
  const text = scenario.description + '. In the analyzed pool, ' + scenario.baseline.evidence_supported + ' CVs supported all mandatory requirements; this scenario supports ' + scenario.counts.evidence_supported + '. Review whether the changed criteria are essential before editing the JD.'
  notes.set(job.id, { ownerId: job.owner_id, version: job.current_version, text })
  if (notes.size > 20) notes.delete(notes.keys().next().value)
}

export function takeRequirementReview(job) {
  const note = notes.get(job.id)
  notes.delete(job.id)
  return note?.ownerId === job.owner_id && note?.version === job.current_version ? note.text : ''
}
