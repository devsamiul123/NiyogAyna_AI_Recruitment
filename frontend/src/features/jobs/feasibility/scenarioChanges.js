export function appendScenarioChange(criteria, changes, criterionId, action = 'make_desirable', minimumYears = null) {
  const criterion = criteria.find(row => row.id === criterionId)
  if (!criterion?.required || criterion.locked) throw new Error('Choose an unlocked mandatory requirement.')
  if (changes.some(row => row.criterion_id === criterionId)) throw new Error('This requirement already has a change.')
  if (!['make_desirable', 'lower_experience'].includes(action)) throw new Error('Choose a supported requirement change.')
  const years = Number(minimumYears)
  if (action === 'lower_experience' && (criterion.kind !== 'experience' || minimumYears === null || minimumYears === '' || !Number.isFinite(years) || years < 0 || years >= criterion.minimum_years)) {
    throw new Error('Enter a lower experience threshold.')
  }
  const result = [...changes, { criterion_id: criterionId, action, minimum_years: action === 'lower_experience' ? years : null }]
  const desirable = new Set(result.filter(row => row.action === 'make_desirable').map(row => row.criterion_id))
  if (!criteria.some(row => row.required && !desirable.has(row.id))) throw new Error('Keep at least one mandatory requirement in the scenario.')
  return result
}
