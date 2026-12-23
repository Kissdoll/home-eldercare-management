(() => {
  const workerURL = new URL('browser-worker.js', document.currentScript.src);
  const worker = new Worker(workerURL);
  const awaiting = new Map();
  const message = '在线演示暂时无法加载，请刷新页面后重试。';
  let sequence = 0;
  let unavailable = false;

  worker.addEventListener('message', ({data}) => {
    const request = awaiting.get(data.id);
    if (!request) return;
    request.clear();
    if (data.failed) {
      request.reject(new Error(message));
    } else {
      request.resolve(new Response(data.payload, {
        status: data.status,
        headers: {'Content-Type': data.type},
      }));
    }
  });

  worker.addEventListener('error', () => {
    unavailable = true;
    for (const request of awaiting.values()) {
      request.clear();
      request.reject(new Error(message));
    }
  });

  globalThis.elderDemoRequest = (path, options = {}) => {
    if (unavailable) return Promise.reject(new Error(message));
    return new Promise((resolve, reject) => {
      const id = ++sequence;
      const timer = setTimeout(() => {
        awaiting.delete(id);
        reject(new Error(message));
      }, 60000);
      awaiting.set(id, {resolve, reject, clear() {
        clearTimeout(timer);
        awaiting.delete(id);
      }});
      worker.postMessage({id, path, method: options.method ?? 'GET', body: options.body ?? ''});
    });
  };

  globalThis.elderDemoImage = async path => {
    const response = await globalThis.elderDemoRequest(path);
    if (!response.ok) throw new Error('图片暂时无法加载。');
    const blob = await response.blob();
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
  };
})();
