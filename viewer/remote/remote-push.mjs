// One subscription per registration. A browser paired with two devices
// needs two scopes because they sign with different VAPID keys (ADR 0516).
import {b64, unb64} from './remote-channel.mjs';

const choices = [['needs_you', 'Needs your answer'], ['finished', 'Finished its turn']];

async function registration(device) {
  const worker = await navigator.serviceWorker.register('/remote-sw.js', {scope: '/push/' + device + '/'});
  if (worker.active) return worker;
  const pending = worker.installing || worker.waiting;
  if (!pending) throw Error('Worker installation failed');
  await new Promise((resolve, reject) => {
    // Checked once the listener is on too: the worker may have activated in between.
    const settled = () => {
      if (pending.state === 'activated') resolve();
      else if (pending.state === 'redundant') reject(Error('Worker installation failed'));
    };
    pending.addEventListener('statechange', settled);
    settled();
  });
  return worker;
}

async function subscribe(device, vapid) {
  if (Notification.permission !== 'granted' && await Notification.requestPermission() !== 'granted') return null;
  const {pushManager} = await registration(device);
  const previous = await pushManager.getSubscription();
  if (previous) {
    if (b64(previous.options.applicationServerKey) === vapid) return previous;
    await previous.unsubscribe();
  }
  return pushManager.subscribe({userVisibleOnly: true, applicationServerKey: unb64(vapid, 65)});
}

export async function loadNotifications(entry, ask, render) {
  if (!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window)) return;
  const join = entry.join;
  let settings = await ask(entry, 'push', {});
  if (entry.join !== join) return;
  if (settings.events.length && Notification.permission === 'denied') {
    settings = await ask(entry, 'push', {events: []});
  }
  if (entry.join !== join) return;
  entry.notifications = settings;
  render();
}

export function notificationControls(entry, h, ask, render, say) {
  const settings = entry.notifications;
  if (!settings || entry.status !== 'online' || !entry.record.controller.permissions.includes('see')) return null;
  async function toggle(kind, on) {
    const events = on ? [...settings.events, kind] : settings.events.filter(event => event !== kind);
    settings.busy = true;
    render();
    try {
      const body = {events};
      if (events.length) {
        const subscription = await subscribe(entry.record.device, settings.vapid);
        if (!subscription) {
          say('Allow notifications in this browser to receive session updates.', 'error');
          return;
        }
        body.subscription = subscription.toJSON();
      }
      entry.notifications = await ask(entry, 'push', body);
      if (!events.length) {
        const worker = await registration(entry.record.device);
        await (await worker.pushManager.getSubscription())?.unsubscribe();
      }
    } catch {
      say('Could not update notifications. Check browser permissions and the device connection.', 'error');
    } finally {
      settings.busy = false;
      render();
    }
  }
  return h('div', {class: 'row wrap small', role: 'group', 'aria-label': 'Notifications'},
    h('span', {class: 'muted'}, 'Notify me'),
    choices.map(([kind, label]) => h('label', {class: 'row'},
      h('input', {type: 'checkbox', id: entry.record.controller.id + '-' + kind,
        checked: settings.events.includes(kind), disabled: settings.busy,
        onchange: event => toggle(kind, event.target.checked)}), label)));
}
