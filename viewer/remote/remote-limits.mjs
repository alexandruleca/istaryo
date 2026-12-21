// What a controller can do for one session, and why a control is off:
// A-h26zc's matrix ("What the phone can do, per client"), the controller's
// own permissions (ADR 0528) and the passkey every Allow needs. The device
// checks every request again; this decides only what the page offers.

// As Live names clients (imprint/ui/src/components/agents/format.ts).
const NAMES = {
  'claude-code': 'Claude Code', codex: 'Codex', cursor: 'Cursor', grok: 'Grok', opencode: 'OpenCode',
  'claude-code-hosted': 'Claude Code (hosted)', 'codex-hosted': 'Codex (hosted)', 'cursor-hosted': 'Cursor (hosted)',
  'grok-hosted': 'Grok (hosted)', 'opencode-hosted': 'OpenCode (hosted)', copilot: 'GitHub Copilot', cline: 'Cline',
  'claude-desktop': 'Claude Desktop',
};

export const clientName = client => (client ? NAMES[client] ?? client : 'Unknown client');

/** The client without "-hosted", as the matrix's rows name it. */
export const baseClient = client => (client || '').replace(/-hosted$/, '');

export const isHosted = agent => !!agent.hosted || !!agent.client?.endsWith('-hosted');

/** Whether Stop stops this session's running turn (``cancel``) rather than a
 * Dispatched run (``stop``): a hosted session that is not one (ADR 0530). */
export const stopsTurn = agent => isHosted(agent) && !agent.dispatched?.run;

// How the message box's text reaches a hosted session, and why its Stop is off (ADR 0530).
const PROMPTS = 'It goes as a prompt: it starts its next turn now, or when the current one ends.';
const NO_TURN = 'No turn is running now, so there is none to stop.';

/** Live's states as the page shows them (ADR 0246's Needs you takes both
 * a question and a finished turn waiting for the person). */
export function stateOf(agent) {
  if (agent.state === 'needs_answer' || agent.state === 'waiting') return {key: 'needs', label: 'Needs you'};
  if (agent.state === 'working') return {key: 'working', label: 'Working'};
  return {key: 'idle', label: 'Idle'};
}

// A session started in a terminal and attached gets what its client's hooks
// allow (A-h26zc, "Pornită în terminal, apoi atașată").
const TERMINAL = {
  'claude-code': {
    message: 'Claude Code gets it in its inbox as a message from another session, and an idle session wakes for it.',
    stop: 'Claude Code in a terminal has no documented way to stop a turn from elsewhere: stop it in its terminal.',
  },
  codex: {
    message: 'Codex reads it after its next tool call; an idle Codex does not wake for it.',
    always: "Allow always stays in Codex's terminal: Codex takes only Allow or Deny from here (ADR 0533).",
    question: 'Codex asks its questions in its terminal: answer it there.',
    stop: 'Codex in a terminal cannot stop a turn from elsewhere: stop it in its terminal.',
  },
  cursor: {
    message: 'Cursor reads it after its next tool call; an idle Cursor does not wake for it.',
    allow: 'Cursor takes Allow only in its terminal: Deny is the one answer from here (ADR 0277).',
    question: 'Cursor asks its questions in its terminal: answer it there.',
    stop: 'Cursor in a terminal cannot stop a turn from elsewhere: stop it in its terminal.',
  },
  grok: {
    message: 'Grok reads it after its next call to Istaryo; an idle Grok does not wake for it.',
    answer: 'Grok in a terminal asks in its terminal and sends nothing here to answer: answer it there.',
    stop: 'Grok in a terminal cannot stop a turn from elsewhere: stop it in its terminal.',
  },
  opencode: {
    message: 'OpenCode reads it after its next call to Istaryo; an idle OpenCode does not wake for it.',
    answer: 'OpenCode in a terminal asks in its terminal and sends nothing here to answer: answer it there.',
    stop: 'OpenCode in a terminal cannot stop a turn from elsewhere: stop it in its terminal.',
  },
};

const OTHER = {
  message: 'It reads it after its next call to Istaryo.',
  answer: 'Istaryo cannot answer this client from elsewhere: answer it where it runs.',
  stop: 'Istaryo cannot stop this client from elsewhere: stop it where it runs.',
};

const PERMISSION_WORDS = {write: 'write', approve: 'approve', stop: 'stop'};

const on = (note = undefined) => ({ok: true, ...(note ? {note} : {})});
const off = reason => ({ok: false, reason});

/**
 * What the page offers for ``agent``, a card of the device's Live report as
 * a controller sees it: ``{message, allow, always, deny, question, answer, stop}``,
 * each ``{ok, reason?, note?}``. ``answer`` is for a session that waits for
 * an answer with no prompt the page can take; ``allow`` and ``always`` are
 * for Allow and Allow always, which each need the passkey.
 * ``controller``: ``{permissions, passkey}`` as the device's whoami gives it.
 * ``device``: the device's name, for reasons that send the person there.
 */
export function controls(agent, controller, device = 'the device') {
  const hosted = isHosted(agent);
  const client = baseClient(agent.client);
  const dispatched = !!agent.dispatched?.run;
  const row = hosted ? {} : TERMINAL[client] ?? OTHER;
  const permissions = new Set(controller?.permissions ?? []);
  const lacks = permission => !permissions.has(permission) &&
    off(`This controller may not ${PERMISSION_WORDS[permission]}: change its permissions on ${device}'s Devices page.`);

  let message = lacks('write');
  if (!message) {
    message = agent.served_by
      ? off(`${clientName(agent.client)} has one connection to Istaryo for several open conversations, and nothing tells it ` +
        'yet which one is meant, so a message could reach another one.')
      : on(hosted ? PROMPTS : row.message);
  }

  // A client that sends nothing here to answer takes no answer at all (Grok and OpenCode in a terminal).
  const answering = lacks('approve') || (!hosted && row.answer ? off(row.answer) : null);
  const passkey = controller?.passkey ? null
    : off('Allow needs the passkey this browser registers when it pairs, and it has none: pair it again to allow from here.');
  const allow = answering || (!hosted && row.allow ? off(row.allow) : passkey || on());
  const always = answering || (!hosted && row.always ? off(row.always) : !hosted && row.allow ? off(row.allow) : passkey || on());
  const deny = answering || on();
  const question = answering || (!hosted && row.question ? off(row.question) : on());
  const answer = lacks('approve') || off(hosted ? `Answer it on ${device}.` : row.answer || row.question ||
    `${clientName(agent.client)} waits for an answer in its terminal: answer it there.`);

  let stop = lacks('stop');
  if (!stop) {
    if (dispatched) stop = on('The Dispatcher stops the run and keeps its worktree.');
    else if (hosted) stop = agent.state === 'working' || agent.state === 'needs_answer'
      ? on('It stops the running turn and answers the requests it waits on as cancelled; the session stays open.')
      : off(NO_TURN);
    else stop = off(row.stop);
  }
  return {message, allow, always, deny, question, answer, stop};
}

/** What each answer a prompt offers needs, by the prompt's own kind
 * (imprint/ui's PromptAnswer): a hosted session's own choices, Cursor's Deny
 * with its terminal, Codex's Allow or Deny, or Claude Code's Allow, Allow
 * always and Deny; a question's options. */
export function promptChoices(prompt, can) {
  if (prompt.kind === 'question') {
    return {question: can.question, typed: !prompt.hosted, skip: !!prompt.hosted, decline: !prompt.hosted};
  }
  if (prompt.hosted) {
    const offered = kind => (prompt.options ?? []).find(option => option.kind === kind);
    const reject = offered('reject_once') ?? offered('reject_always');
    const always = offered('allow_always') && (prompt.always || (prompt.allowlist ?? []).length) ? offered('allow_always') : null;
    return {
      allow: offered('allow_once') ? {...can.allow, label: offered('allow_once').name} : null,
      always: always ? {...can.always, label: prompt.always || `Always allow ${prompt.allowlist.join(', ')}`} : null,
      deny: reject ? {...can.deny, label: reject.name} : null,
    };
  }
  if (prompt.terminal_allow) {
    return {allow: {...off(TERMINAL.cursor.allow), label: 'Allow'}, deny: {...can.deny, label: 'Deny'},
      terminal: {...can.deny, label: 'Ask in the terminal now'}};
  }
  if (prompt.client === 'codex') {
    return {allow: {...can.allow, label: 'Allow'}, always: {...off(TERMINAL.codex.always), label: 'Allow always'},
      deny: {...can.deny, label: 'Deny'}};
  }
  return {
    allow: {...can.allow, label: 'Allow'},
    always: (prompt.suggestions ?? []).length ? {...can.always, label: 'Allow always'} : null,
    deny: {...can.deny, label: 'Deny'},
  };
}
