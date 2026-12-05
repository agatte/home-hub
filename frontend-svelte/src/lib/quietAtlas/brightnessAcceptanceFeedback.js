/**
 * Interpret the guarded brightness receipt. Legacy receipts report saved
 * targets without attributing confirmation.
 * @param {unknown} value
 * @returns {{message:string,incomplete:boolean}}
 */
export function brightnessAcceptanceFeedback(value) {
  const unknown = {message:'Brightness acceptance unconfirmed. Check saved preferences and actual lights before another action.',incomplete:true}
  if (!value || typeof value !== 'object') return unknown
  const r = /** @type {Record<string, any>} */ (value)
  if (!['ok','partial_failure'].includes(r.status)) return unknown
  const keys = ['preference_saved','preference_uncertain','preference_not_attempted','blocked','unavailable','uncertain','not_attempted']
  const notSaved = 'preference_not_saved' in r ? r.preference_not_saved : []
  const confirmed = 'preference_confirmed' in r ? r.preference_confirmed : []
  const outcomes = [...keys.map(key => r[key]), notSaved]
  if (!outcomes.every(ids => Array.isArray(ids) && ids.every(id => typeof id === 'string' && id.length > 0) && new Set(ids).size === ids.length)) return unknown
  if (!Array.isArray(r.applied_now) || !r.applied_now.every(row => row && typeof row.light_id === 'string' && Number.isInteger(row.bri) && row.bri >= 1 && row.bri <= 254)) return unknown
  const pref = [...r.preference_saved,...r.preference_uncertain,...r.preference_not_attempted,...notSaved]
  const physical = [...r.applied_now.map(row => row.light_id),...r.blocked,...r.unavailable,...r.uncertain,...r.not_attempted]
  if (!pref.length || new Set(pref).size !== pref.length || new Set(physical).size !== physical.length || physical.length !== pref.length || !physical.every(id => pref.includes(id))) return unknown
  if (!notSaved.every(id => r.not_attempted.includes(id))) return unknown
  if (!Array.isArray(confirmed) || new Set(confirmed).size !== confirmed.length ||
      !confirmed.every(id => r.preference_saved.includes(id)) ||
      (confirmed.length > 0 && confirmed.length !== r.preference_saved.length)) return unknown
  const incomplete = outcomes.slice(1).some(ids => ids.length > 0)
  if ((r.status === 'ok') === incomplete) return unknown
  const notSavedCount = notSaved.length ? `, ${notSaved.length} not saved` : ''
  const saved = confirmed.length ? 'saved and confirmed' : 'saved'
  const preference = `Preferences: ${r.preference_saved.length} ${saved}, ${r.preference_uncertain.length} uncertain, ${r.preference_not_attempted.length} not attempted${notSavedCount}.`
  const lights = `Immediate requests: ${r.applied_now.length} acknowledged, ${r.blocked.length} blocked, ${r.unavailable.length} unavailable, ${r.uncertain.length} uncertain, ${r.not_attempted.length} not attempted.`
  if (r.superseded === true) {
    return {message: preference + ' ' + lights + ' A newer request superseded this offer. Check current saved preferences and actual lights.', incomplete}
  }
  return {message: preference + ' ' + lights + ' Check actual lights' + (incomplete ? ' and saved preferences before another action.' : ' to verify the adjustment.'), incomplete}
}
