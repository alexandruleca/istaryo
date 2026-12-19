// The person's other devices, as a controller reaches them through the
// device it paired with (ADR 0518). That device lists, in `devices` of its
// Live answer and pushes, each device it keeps a live link with in the
// controller's workspaces, offline ones too, with the switched-on sessions
// of each that lets it answer there; a request naming one in `device` goes
// on to it. Both devices check every request again: this decides only what
// the page shows.
import {ago} from './remote-conversation.mjs';

/** How a linked device shows, and why it shows no sessions: `online`,
 * `offline`, or `closed` when it does not let the paired device answer its
 * agents (ADR 0252). `via` names the paired device and `viaOnline` says
 * whether this page reaches it now. */
export function linkedStatus(linked, via, viaOnline, now = Date.now() / 1000) {
  const name = linked.name || 'That device';
  if (!viaOnline) return {status: 'offline', reason: `Reached through ${via}, which is not reachable now.`};
  if (!linked.online) {
    const heard = linked.seen_at ? ago(linked.seen_at, now) : null;
    return {status: 'offline', reason: `${name} is off, asleep or not linked with ${via} now` +
      (heard ? ` (last heard ${heard === 'now' ? 'just now' : `${heard} ago`}).` : '.')};
  }
  if (!linked.granted) {
    return {status: 'closed', reason: `${name} doesn't let ${via} answer its agents in this controller's workspaces: ` +
      `turn on “Let ${via} answer my agents” on ${name}’s Devices page.`};
  }
  if (linked.error) return {status: 'offline', reason: `${name} did not answer through ${via}: ${linked.error}`};
  return {status: 'online', reason: ''};
}

/** The devices linked with a paired device, from its report, but those this
 * browser reaches directly now (`direct`: their fingerprints), which show
 * once, as paired devices of their own. */
export function linkedDevices(report, direct = new Set()) {
  return (Array.isArray(report?.devices) ? report.devices : [])
    .filter(linked => linked && typeof linked.fingerprint === 'string' && !direct.has(linked.fingerprint));
}
