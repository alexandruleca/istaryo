// Istaryo's mod for Claude Code: submits what the person confirmed with Ranyar's PIN as their own words (ADR 0624).
//
// Istaryo writes this file into ~/.claude/skills/istaryo-ranyar while a phone's "Take what I confirm on ... as my own
// words" is on, and removes it with the last one. It submits nothing but what the dashboard server on this computer
// answers: a bell file says only that something waits.
const PLACE = /*PLACE*/ null

const LOOK_MS = 1000
const HELPER_MS = 20000

export function register(on) {
  let working = false // a turn of the main conversation runs
  let session = null
  let folder = null
  let looking = false
  let last = Promise.resolve() // messages go in the order they came

  on('turn.start', ($, e, next) => {
    if (!e.agentId) working = true
    return next(e)
  })
  on('turn.complete', ($, e, next) => {
    if (!e.agentId) working = false
    return next(e)
  })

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
    if (id !== session) {
      // Tells Istaryo that this session takes them. After /clear it is another one.
      await $.fs.write(`${folder}/${id}.on`, '')
      session = id
    }
    const bell = `${folder}/${id}.json`
    if (!(await $.fs.exists(bell))) return
    const { ticket } = JSON.parse(await $.fs.read(bell))
    const state = (await $.session.info()).state
    const message = await ask($, { ticket, busy: working && state?.status !== 'idle' })
    if (message?.text) last = last.then(() => submit($, message)).catch(() => {})
  }

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    if (!PLACE) return started
    folder = PLACE.data
    if (PLACE.windows) {
      // Istaryo runs in Windows, this session in WSL: where its data folder is mounted here.
      const found = await $.process.run(['wslpath', '-u', PLACE.data])
      if (found.exitCode !== 0) return started
      folder = found.stdout.trim()
    }
    $.clock.every(LOOK_MS, async () => {
      if (looking) return
      looking = true
      try {
        await look($)
      } catch {
        // Istaryo sends the message as any other once its time is up.
      } finally {
        looking = false
      }
    })
    return started
  })
}
