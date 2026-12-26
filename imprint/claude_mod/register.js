// Istaryo's mod for Claude Code: submits what the person confirmed with Ranyar's PIN as their own words (ADR 0629).
//
// Istaryo writes this file into ~/.claude/skills/istaryo-ranyar while a phone's "Take what I confirm on ... as my own
// words" is on, and removes it with the last one. It submits nothing but what the dashboard server on this computer
// answers: a bell file says only that something waits.
//
// Claude Code loads a module only when each function that takes `$` is declared at its top: check a change with
// `claude plugin validate`.
const PLACE = /*PLACE*/ null

const LOOK_MS = 1000
const HELPER_MS = 20000

const now = {
  working: false, // a turn of the main conversation runs
  session: null,
  folder: null,
  looking: false,
  last: Promise.resolve(), // messages go in the order they came
}

/** Asks Istaryo's server; null when it has no answer. */
async function ask($, question) {
  const run = await $.process.run(PLACE.helper, { stdin: JSON.stringify(question), timeoutMs: HELPER_MS })
  return run.exitCode === 0 ? JSON.parse(run.stdout) : null
}

async function submit($, message) {
  let sent = false
  try {
    // Without `wait: false`: that way in speaks for no person. This waits for the running turn to end.
    const entered = await $.prompt.submit({ text: message.text, asUser: true })
    sent = !!entered && entered.drop === undefined
  } finally {
    await ask($, { receipt: message.receipt, sent })
  }
}

async function look($) {
  const id = await $.session.id()
  if (!id) return
  if (id !== now.session) {
    // Tells Istaryo that this session takes them. After /clear it is another one.
    await $.fs.write(`${now.folder}/${id}.on`, '')
    now.session = id
  }
  const bell = `${now.folder}/${id}.json`
  if (!(await $.fs.exists(bell))) return
  const { ticket } = JSON.parse(await $.fs.read(bell))
  const state = (await $.session.info()).state
  const message = await ask($, { ticket, busy: now.working && state?.status !== 'idle' })
  if (message?.text) now.last = now.last.then(() => submit($, message)).catch(() => {})
}

/** The folder of the bell files: mounted, when Istaryo runs in Windows and this session in WSL. */
async function bells($) {
  if (!PLACE.windows) return PLACE.bells
  const found = await $.process.run(['wslpath', '-u', PLACE.bells])
  return found.exitCode === 0 ? found.stdout.trim() : null
}

export function register(on) {
  on('turn.start', ($, e, next) => {
    if (!e.agentId) now.working = true
    return next(e)
  })
  on('turn.complete', ($, e, next) => {
    if (!e.agentId) now.working = false
    return next(e)
  })
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    if (!PLACE) return started
    now.folder = await bells($)
    if (!now.folder) return started
    $.clock.every(LOOK_MS, async () => {
      if (now.looking) return
      now.looking = true
      try {
        await look($)
      } catch {
        // Istaryo sends the message as any other once its time is up.
      } finally {
        now.looking = false
      }
    })
    return started
  })
}
