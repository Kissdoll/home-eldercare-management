(() => {
  const workerURL = new URL('browser-worker.js', document.currentScript.src);
  const worker = new Worker(workerURL);
  const awaiting = new Map();
  const message = '在线演示暂时无法加载，请刷新页面后重试。';
  let sequence = 0;
  let unavailable = false;

  const android = new URLSearchParams(location.search).get('app') === 'android';
  const controls = document.createElement('div');
  controls.className = 'demo-tools';
  controls.hidden = true;
  controls.innerHTML =
    '<div class="demo-roles" role="group" aria-label="切换演示角色">' +
      '<button type="button" data-demo="elder">老人端</button>' +
      '<button type="button" data-demo="family">家属端</button>' +
      (android ? '' : '<button type="button" data-demo="admin">社区管理端</button>') +
      '<button type="button" data-demo="worker">服务人员端</button>' +
    '</div>' +
    '<button type="button" id="demo-reset" aria-haspopup="dialog">' +
      '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" ' +
      'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M3 10a9 9 0 1 1 2 8M3 4v6h6"/></svg>重置演示数据</button>';
  document.getElementById('demo-bar').append(controls);
  const roleGroup = controls.querySelector('.demo-roles');
  const resetButton = controls.querySelector('#demo-reset');
  const storageKey = 'elder-demo-tab:' + workerURL.pathname;
  let tab;
  try {
    // Opening from another tab can copy its sessionStorage.
    const openedFromTab = window.opener && performance.getEntriesByType('navigation')[0]?.type === 'navigate';
    const storage = android ? localStorage : sessionStorage;
    tab = openedFromTab ? crypto.randomUUID() : storage.getItem(storageKey) || crypto.randomUUID();
    storage.setItem(storageKey, tab);
  } catch {
    tab = null;
  }

  function warnAboutStorage() {
    if (document.querySelector('.demo-storage-warning')) return;
    const warning = document.createElement('p');
    warning.className = 'demo-storage-warning';
    warning.setAttribute('role', 'alert');
    warning.textContent = '浏览器存储受限，刷新后可能丢失本次操作。请允许此网站保存数据。';
    document.querySelector('.top').after(warning);
  }

  let changing = false;
  async function changeDemo(action, role, dialog) {
    if (changing || (android && role === 'admin')) return;
    changing = true;
    controls.inert = true;
    app.inert = true;
    try {
      const next = await api('demo/' + action, {role});
      ++viewRequest;
      dialog?.close();
      user = next;
      if (user) await enter();
      else login();
      if (action === 'reset') { bookingDraft.clearDemo(); publicCache = null; toast('演示数据已重置。'); }
    } finally {
      controls.inert = false;
      app.inert = false;
      changing = false;
    }
  }

  resetButton.onclick = () => {
    const form = openProfileDialog(resetButton, {
      title:'重置演示数据',
      formId:'demo-reset-form',
      description:'将清除当前标签页中的预约、聊天、评价和资料修改，恢复初始示例数据。确认重置吗？',
      confirm:'确认重置',
      danger:true,
    });
    form.onsubmit = async event => {
      event.preventDefault();
      event.stopPropagation();
      const dialog = form.closest('dialog');
      const buttons = dialog.querySelectorAll('button');
      for (const button of buttons) button.disabled = true;
      try {
        await changeDemo('reset', user?.role ?? null, dialog);
      } catch (error) {
        showError(form, error.message);
      } finally {
        for (const button of buttons) button.disabled = false;
      }
    };
  };

  globalThis.elderDemo = {
    render(currentUser) {
      controls.hidden = false;
      roleGroup.hidden = !currentUser;
      for (const button of roleGroup.querySelectorAll('button')) {
        const selected = button.dataset.demo === currentUser?.role;
        button.setAttribute('aria-pressed', String(selected));
        button.disabled = selected;
      }
    },
    select(role) {
      return changeDemo('role', role);
    },
  };

  worker.addEventListener('message', ({data}) => {
    if (data.storageWarning) {
      warnAboutStorage();
      return;
    }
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
      worker.postMessage({id, tab, path, method: options.method ?? 'GET', body: options.body ?? ''});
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
