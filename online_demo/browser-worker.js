const runtime = new URL('./runtime/', self.location.href);
importScripts(new URL('pyodide.js', runtime).href);

const demoFile = '/demo-data/eldercare.sqlite3';

async function openStorage() {
  const database = await new Promise((resolve, reject) => {
    const opening = indexedDB.open('eldercare-demo', 1);
    opening.onupgradeneeded = () => {
      const store = opening.result.createObjectStore('tabs');
      store.createIndex('savedAt', 'savedAt');
    };
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
  });
  database.onversionchange = () => database.close();
  return database;
}

function transaction(database, mode, operation) {
  return new Promise((resolve, reject) => {
    const tx = database.transaction('tabs', mode);
    const result = operation(tx.objectStore('tabs'));
    tx.oncomplete = () => resolve(result.result);
    tx.onabort = () => reject(tx.error);
  });
}

async function start(tab) {
  const manifest = await fetch(new URL('python/manifest.json', self.location.href));
  if (!manifest.ok) throw new Error('Missing demo resource manifest.');
  const inputs = await manifest.json();
  const sourceFiles = Promise.all(inputs.map(async file => {
    const response = await fetch(new URL('python/' + file, self.location.href));
    if (!response.ok) throw new Error('Missing demo resource: ' + file);
    return [file, new Uint8Array(await response.arrayBuffer())];
  }));
  const pyodide = await loadPyodide({indexURL: runtime.href});
  await pyodide.loadPackage(['sqlite3', 'hashlib']);
  pyodide.FS.mkdir('/eldercare');
  for (const [file, data] of await sourceFiles) {
    const path = '/eldercare/' + file;
    pyodide.FS.mkdirTree(path.slice(0, path.lastIndexOf('/')));
    pyodide.FS.writeFile(path, data);
  }

  let storage, saved;
  try {
    if (!tab) throw new Error('Tab storage is disabled.');
    storage = await openStorage();
    saved = await transaction(storage, 'readwrite', store => {
      // Closed tabs lose their key. Remove abandoned snapshots on a later visit.
      const cutoff = IDBKeyRange.upperBound(Date.now() - 7 * 86400000);
      const stale = store.index('savedAt').getAllKeys(cutoff);
      stale.onsuccess = () => {
        for (const key of stale.result) if (key !== tab) store.delete(key);
      };
      return store.get(tab);
    });
  } catch (error) {
    console.warn('Demo storage is unavailable:', error);
    self.postMessage({storageWarning: true});
    storage = null;
  }
  if (saved) {
    pyodide.FS.mkdir('/demo-data');
    pyodide.FS.writeFile(demoFile, saved.contents);
  }
  const api = pyodide.runPython(
    "import sys\nsys.path.insert(0, '/eldercare')\nimport browser_api\nbrowser_api"
  );
  api.session.restore_login(saved?.login ?? '');

  async function save() {
    if (!storage) return;
    const snapshot = {
      contents: pyodide.FS.readFile(demoFile),
      login: api.session.save_login(),
      savedAt: Date.now(),
    };
    try {
      await transaction(storage, 'readwrite', store => store.put(snapshot, tab));
    } catch (error) {
      console.warn('Could not save demo progress:', error);
      self.postMessage({storageWarning: true});
    }
  }

  return async ({id, method, path, body}) => {
    const response = api.request(method, path, body);
    try {
      const [status, type, payload, expired] = response.toJs({create_proxies: false});
      if (expired || ((method === 'POST' || /^\/api\/(?:orders\/\d+|profile\/elders\/\d+)$/.test(path)) && status < 400)) await save();
      self.postMessage({id, status, type, payload});
    } finally {
      response.destroy();
    }
  };
}

// A later role change or reset must wait for all earlier writes to finish.
let ready;
let queue = Promise.resolve();
self.addEventListener('message', ({data}) => {
  if (!ready) ready = start(data.tab);
  queue = queue.then(async () => {
    const handle = await ready;
    await handle(data);
  }).catch(error => {
    console.error('Demo request failed:', error);
    self.postMessage({id: data.id, failed: true});
  });
});
