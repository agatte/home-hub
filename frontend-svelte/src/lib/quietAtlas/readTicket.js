/** @typedef {{generation: number, requestId: number}} Ticket */
/** @typedef {Ticket & {connected: boolean, pending: boolean}} ReadState */

/** @template {ReadState & {failed: boolean}} T
 * @param {T} state
 */
export function beginRead(state) {
  if (!state.connected || state.pending) return { state, ticket: null }
  const requestId = state.requestId + 1
  return {
    state: { ...state, requestId, pending: true, failed: false },
    ticket: { generation: state.generation, requestId },
  }
}

/** @param {ReadState} state @param {Ticket | null} ticket */
export function validTicket(state, ticket) {
  return Boolean(ticket && state.connected && state.pending &&
    state.generation === ticket.generation && state.requestId === ticket.requestId)
}
