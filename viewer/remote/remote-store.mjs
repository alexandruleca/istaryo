// This browser's controllers, one per device it paired with, in IndexedDB.
// A record keeps its key pair as the browser made it: the private key is
// non-extractable, and IndexedDB stores it without ever exposing its bytes.
//
// {device, deviceName, relay, keys: CryptoKeyPair, hash, controller: {id, name,
//  permissions, workspaces, passkey} | null, credential: <passkey id> | null, pairedAt}

const NAME = 'istaryo-remote';
const STORE = 'controllers';

function database() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE, {keyPath: 'device'});
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run(mode, work) {
  const db = await database();
  try {
    return await new Promise((resolve, reject) => {
      const transaction = db.transaction(STORE, mode);
      const request = work(transaction.objectStore(STORE));
      transaction.oncomplete = () => resolve(request?.result);
      transaction.onerror = transaction.onabort = () => reject(transaction.error);
    });
  } finally {
    db.close();
  }
}

export const controllers = () => run('readonly', store => store.getAll());
export const controllerFor = device => run('readonly', store => store.get(device));
export const save = record => run('readwrite', store => store.put(record));
export const forget = device => run('readwrite', store => store.delete(device));
