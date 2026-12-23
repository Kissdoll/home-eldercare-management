const runtime = new URL('./runtime/', self.location.href);
importScripts(new URL('pyodide.js', runtime).href);

const inputs = [
  'app.py', 'order_chat.py', 'browser_api.py', 'schema.sql', 'seed.sql',
  'feedback.sql', 'chat.sql', 'profile.sql', 'service_catalog.sql',
];

async function start() {
  const sourceFiles = Promise.all(inputs.map(async file => {
    const response = await fetch(new URL('python/' + file, self.location.href));
    if (!response.ok) throw new Error('Missing demo resource: ' + file);
    return [file, new Uint8Array(await response.arrayBuffer())];
  }));
  const pyodide = await loadPyodide({indexURL: runtime.href});
  await pyodide.loadPackage(['sqlite3', 'hashlib']);
  pyodide.FS.mkdir('/eldercare');
  for (const [file, data] of await sourceFiles) {
    pyodide.FS.writeFile('/eldercare/' + file, data);
  }
  return pyodide.runPython(
    "import sys\nsys.path.insert(0, '/eldercare')\nfrom browser_api import request\nrequest"
  );
}

const api = start();
api.catch(error => console.error('Demo runtime failed to start:', error));

self.addEventListener('message', async ({data: {id, method, path, body}}) => {
  try {
    const request = await api;
    const response = request(method, path, body);
    try {
      const [status, type, payload] = response.toJs({create_proxies: false});
      self.postMessage({id, status, type, payload});
    } finally {
      response.destroy();
    }
  } catch (error) {
    console.error('Demo request failed:', error);
    self.postMessage({id, failed: true});
  }
});
