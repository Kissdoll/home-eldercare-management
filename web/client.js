const app = document.querySelector('#app');
const androidClient = new URLSearchParams(location.search).get('app') === 'android';
if (androidClient) document.documentElement.dataset.androidClient = 'true';
const account = document.querySelector('#account');
const notice = document.querySelector('#notice');
const roleLabels = { elder: '老人端', family: '家属端', admin: '社区管理端', worker: '服务人员端' };
const eventLabels = {
  create: '提交申请', approve: '审核通过', reject: '审核驳回', assign: '派单',
  offer: '发布到派单工作群', claim: '从工作群自愿接单',
  reassign: '改派', accept: '接单', decline: '服务人员退单', elder_decline: '老人当日不便退回',
  expire: '超时未履约', start: '开始服务', visit: '提交履约记录', confirm: '确认完成',
  cancel: '取消申请', reschedule: '调整预约时间', reopen: '复核重开续办'
};
const outcomes = { completed: '全部完成', partial: '部分完成（留有待办）', failed: '未完成服务' };
let user, catalog, current, action, noticeTimer;
let feedbackFilters = {}, feedbackPage = 1, detailReturn = 'orders';
let closeCalendar = () => {};
let viewRequest = 0;
let visitDeadlineTimer;
let stopOrderChat = () => {};
const html = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function withoutDemoLabel(value) {
  return String(value ?? '').replace(/^【(?:新版)?体验】/, '').replace(/（(?:新版)?体验）$/, '');
}
function elderDisplayName(elder) {
  const full = elder.full_name || elder.elder_full_name || '';
  const short = elder.name || elder.elder_name || '';
  return withoutDemoLabel(full || short);
}
const option = (value, text) => '<option value="' + html(value) + '">' + html(text) + '</option>';
const code = id => 'YL-' + String(id).padStart(4, '0');
const localSlot = value => html(value?.replace('T', ' ') ?? '');
const recordSlot = localSlot;
const timeStamp = value => value ? new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(value)) : '';
const statusPill = (state, outcome) => '<span class="pill ' + html(state) + '">' + html(outcome === 'failed' ? '未履约' : (user.role==='worker' && workerStates[state]) || catalog.status[state] || state) + '</span>';
const lineIcon = shapes => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
  'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + shapes + '</svg>';

async function api(path, payload) {
  const request = globalThis.elderDemoRequest ?? fetch;
  const response = await request('/api/' + path, payload === undefined ? {} :
    { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(androidClient && path === 'login' ? {...payload, client: 'android'} : payload) });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || '服务暂不可用。');
  return body;
}
function toast(message) {
  clearTimeout(noticeTimer);
  notice.textContent = message;
  noticeTimer = setTimeout(() => notice.textContent = '', 3400);
}
function showError(form, message) {
  const output = form.querySelector('.error');
  output.textContent = message;
  output.hidden = false;
}

// Local demo role switching uses the same real login endpoint and cookie isolation.
// No reset control or authentication bypass is exposed on the main database.
const localDemoAccounts = {elder:['elder','elder2'], family:['resident','resident2','family','family2'], admin:['admin'], worker:['worker','worker2']};
const localDemoTargets = {elder:'elder', family:'family', admin:'admin', worker:'worker'};
let roleSwitchBusy = false;
function renderLocalDemoRoles(currentUser) {
  const box = document.getElementById('local-demo-roles');
  if (!box) return;
  const enabled = !globalThis.elderDemo && currentUser && localDemoAccounts[currentUser.role]?.includes(currentUser.username);
  box.hidden = !enabled;
  box.replaceChildren();
  if (!enabled) return;
  box.innerHTML = Object.keys(localDemoTargets).filter(role => !androidClient || role !== 'admin').map(role =>
    '<button type="button" class="quiet" data-ui="local-demo-switch" data-role="'+role+'" aria-pressed="'+(currentUser.role===role)+'"'+(currentUser.role===role?' disabled':'')+'>'+html(roleLabels[role])+'</button>'
  ).join('');
}
async function switchLocalDemo(role) {
  if ((androidClient && role === 'admin') || roleSwitchBusy || !Object.hasOwn(localDemoTargets, role) || !localDemoAccounts[user?.role]?.includes(user.username)) return;
  roleSwitchBusy = true;
  const box = document.getElementById('local-demo-roles');
  box.querySelectorAll('button').forEach(b=>b.disabled=true);
  try {
    const next = await api('login',{username:localDemoTargets[role],password:'Demo2027!'});
    ++viewRequest; resetContent(); closeCalendar();
    user = next; await enter();
    toast('已切换至'+roleLabels[user.role]);
  } catch (error) {
    toast(error.message + '。如演示密码已修改，请通过个人中心手动切换。');
  } finally {
    roleSwitchBusy=false; renderLocalDemoRoles(user);
  }
}

function login(username = '') {
  resetContent();
  elderSpeech.stop();
  careMode.initForRole('guest');
  account.replaceChildren();
  app.classList.remove('workspace-shell');
  document.querySelector('.top [data-global="emergency"]').hidden = true;
  document.querySelector('#sidebar-open').hidden = true;
  globalThis.elderDemo?.render(null);
  renderLocalDemoRoles(null);
  const demoNotice = globalThis.elderDemoRequest ? '<p class="muted">' + (androidClient ?
    '当前为课程演示。真实服务请连接社区服务地址。' : '点击演示按钮直接进入服务台，可在顶部切换四端，刷新保留本标签页操作。') + '</p>' : '';
  app.innerHTML = '<div class="login-page-wrap"><div class="login-layout"><div class="login-visual" aria-hidden="true"></div>' +
    '<section class="login"><h1>欢迎来到长青社区居家养老服务台</h1><form id="login-form" novalidate>' +
    '<label>账号<input name="username" autocomplete="username" required maxlength="48" value="' + html(username) + '"></label>' +
    '<label>密码<input name="password" type="password" autocomplete="current-password" required maxlength="96"></label>' +
    '<p class="error" role="alert" hidden></p><div class="login-account-actions">' +
    '<button type="button" class="text-button" data-ui="forgot-password" aria-haspopup="dialog">忘记密码</button></div>' +
    '<div class="login-submit-row"><button type="submit" class="primary">登录</button>' +
    '<button type="button" class="quiet" data-ui="register" aria-haspopup="dialog">注册</button></div></form>' +
    '<div class="demo-buttons">' +
    '<button class="quiet" data-demo="elder">老人演示（陈秀兰）</button>' +
    '<button class="quiet" data-demo="family">家属演示（陈宁）</button>' +
    (androidClient ? '' : '<button class="quiet" data-demo="admin">管理员演示（林岚）</button>') +
    '<button class="quiet" data-demo="worker">服务人员演示（周敏）</button>' +
    '</div>' + demoNotice + '</section></div>' +
    '<section class="public-strip" aria-label="免登录社区服务公示">' +
    '<article class="public-card"><h2>社区服务目录</h2><p>查看社区服务范围和社区热线示例（课程演示）。</p>' +
    '<button type="button" class="quiet" data-global="public-guide" aria-haspopup="dialog">查看服务公示</button></article>' +
    '<article class="public-card"><h2>上门人员 6 位核验码查询</h2><p>开门前无需登录，输入当前服务单展示的 6 位动态核验码即可核实上门人员身份。</p>' +
    '<button type="button" class="quiet" data-global="public-verify" aria-haspopup="dialog">立即核验来访身份</button></article>' +
    '<article class="public-card sos-card"><h2>突发急症与夜间紧急求助</h2><p>跌倒、胸痛或独居失联切勿填普通预约，点此查看真实紧急求助电话和社区联系流程示例。</p>' +
    '<button type="button" class="sos-button" data-global="emergency" aria-haspopup="dialog">打开紧急求助通道</button></article>' +
    '</section></div>';
}

function openLoginAccountDialog(opener, register) {
  const username = profileField('账号', 'username', app.querySelector('#login-form [name="username"]').value,
    48, 'text', 'username', true);
  if (register) {
    const form = openProfileDialog(opener, {
      title: '注册账号', formId: 'register-form', confirm: '完成注册',
      description: '密码至少 8 个字符。注册成功后请妥善保存密码恢复码。',
      fields: '<label>注册身份<select name="role" required>' +
        option('user', '用户') + option('worker', '服务人员') + '</select></label>' +
        profileField('姓名', 'name', '', 40, 'text', 'name', true) + username +
        profileField('联系电话（选填）', 'phone', '', 24, 'tel', 'tel') +
        '<fieldset data-user-reg-fields><legend>用户身份识别</legend>' +
        '<label>年龄<input name="age" type="number" min="0" max="150" step="1" required></label>' +
        '<label>身份证正面照片<input name="id_photo" type="file" accept="image/jpeg,image/png,image/webp" required></label>' +
        '<p class="hint">照片在此浏览器内识别。演示请使用虚构证件照片。</p>' +
        '<p data-identity-result role="status"></p><input type="hidden" name="birth_date"></fieldset>' +
        '<fieldset data-elder-reg-fields><legend>上门服务地址</legend>' +
        profileField('居住服务地址（老人必填）', 'address', '', 160, 'text', 'street-address', true) +
        profileField('所在片区', 'zone', '长青片区', 40, 'text', 'off') + '</fieldset>' +
        newPasswordFields
    });
    mountRegistrationIdentity(form);
  } else {
    openProfileDialog(opener, {
      title: '忘记密码', formId: 'reset-password-form', confirm: '重置密码',
      description: '输入之前保存的密码恢复码，并设置新密码。',
      fields: username + '<label>密码恢复码<input name="recovery_code" required maxlength="64" ' +
        'autocomplete="off" autocapitalize="none" spellcheck="false"></label>' + newPasswordFields
    });
  }
}

function showRecoveryCode(dialog, title, recovery) {
  const loginForm = app.querySelector('#login-form');
  if (loginForm) {
    loginForm.elements.username.value = recovery.username;
    loginForm.elements.password.value = '';
  }
  dialog.setAttribute('aria-labelledby', 'recovery-code-title');
  dialog.innerHTML = '<h2 id="recovery-code-title">' + html(title) + '</h2>' +
    '<p class="muted">请保存下面的恢复码。它只在此处显示，成功重置密码后将自动失效。</p>' +
    '<label>密码恢复码<textarea class="recovery-code" rows="2" readonly spellcheck="false">' + html(recovery.recovery_code) + '</textarea></label>' +
    '<p class="hint" role="status"></p><div class="form-actions">' +
    '<button type="button" class="primary" data-copy-recovery>复制恢复码</button>' +
    '<button type="button" class="care-layer-close" aria-label="关闭" title="关闭" data-finish-recovery>×</button></div>';
  frameCareDialog(dialog);
  const codeField = dialog.querySelector('.recovery-code');
  const copy = dialog.querySelector('[data-copy-recovery]');
  copy.onclick = async () => {
    const status = dialog.querySelector('[role="status"]');
    try {
      await navigator.clipboard.writeText(codeField.value);
      status.textContent = '恢复码已复制。';
    } catch {
      codeField.select();
      status.textContent = '恢复码已选中，可手动复制。';
    }
  };
  dialog.querySelector('[data-finish-recovery]').onclick = () => dialog.close();
  copy.focus();
}

function formCreate(elders, selectedService) {
  const hours = Array.from({ length: 10 }, (_, i) => String(i + 8).padStart(2, '0') + ':00');
  const elderPicker = user.role === 'elder'
    ? '<input type="hidden" name="elder_id" value="' + html(user.elder_id || elders[0]?.id || '') + '">' +
      '<div class="span transparency-card m0"><strong>服务对象：</strong>' + html(user.name) +
      '（本人） · ' + html(user.address || '') + '</div>'
    : '<label>服务对象<select name="elder_id" required>' + elders.map(elder =>
        option(elder.id, elderDisplayName(elder) + (elder.consent_status === 'pending_verify' ? '（待社区核验）' : ''))
      ).join('') + '</select></label>';

  return '<form id="create-form">' +
    '<div id="booking-transparency"></div>' +
    '<div class="fields">' + elderPicker +
    '<label>服务项目<select name="service_id" required>' + catalog.services.map(x => option(x.id, x.name)).join('') + '</select></label>' +
    '<fieldset class="span custom-service-fields" hidden><legend>自定义服务</legend>' +
    '<label>服务名称<input name="custom_service_name" required maxlength="40" placeholder="例如：整理家庭相册"></label>' +
    '<label>具体需求<textarea name="custom_service_detail" rows="2" maxlength="240" placeholder="可以补充希望工作人员协助的事项"></textarea></label></fieldset>' +
    '<label>服务日期<input name="date" type="date" required></label>' +
    '<label>开始时间<select name="hour">' + hours.map(x => option(x, x)).join('') + '</select></label>' +
    '<label>服务时长<select name="duration_hours" required>' + [1, 2, 3].map(h => option(h, h + ' 小时')).join('') + '</select></label>' +
    '<label class="span"><span>备注<span class="required-field" data-note-required hidden>（必填）</span></span>' +
    '<textarea name="note" rows="2" maxlength="180" placeholder="可填写申请说明（系统自动暂存草稿，不怕误关丢失）"></textarea></label></div>' +
    '<p class="hint">预约时间按北京时间。如遇突发不适或急救，请点击顶部红色「紧急求助」。</p>' +
    '<p class="error" role="alert" hidden></p><div class="form-actions">' +
    '<button type="button" class="speak-btn" id="booking-speak-preview">🔊 语音复述核对</button>' +
    '<button class="primary">确认提交申请</button></div></form>';
}

function serviceDialog(opener, className) {
  const dialog = document.createElement('dialog');
  dialog.className = 'profile-editor service-dialog ' + className;
  dialog.setAttribute('aria-labelledby', className + '-title');
  dialog.addEventListener('cancel', event => {
    if (dialog.hasAttribute('aria-busy')) event.preventDefault();
  });
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (opener && opener.isConnected) opener.focus({ preventScroll: true });
  }, { once: true });
  (opener.closest('.workspace-main') || app).append(dialog);
  return dialog;
}

const closeServiceDialogButton = '<button type="button" class="care-layer-close" aria-label="关闭" title="关闭" data-ui="close-service-dialog" data-dialog-cancel autofocus>×</button>';

async function openBooking(opener, { service_id, elder_id, custom_service_name = '', custom_service_detail = '', previousOrder = null }) {
  const dialog = serviceDialog(opener, 'booking-dialog');
  dialog.innerHTML = '<header class="detail-head"><h2 id="booking-dialog-title">' + (previousOrder ? '修改未履约服务单' : '新的服务申请') + '</h2>' +
    closeServiceDialogButton + '</header><div class="booking-content"><p class="muted" role="status">正在加载…</p></div>';
  showCareDialog(dialog);
  const content = dialog.querySelector('.booking-content');
  try {
    let elders;
    if (user.role === 'elder') {
      elders = [{ id: user.elder_id, name: user.name, full_name: user.name }];
    } else {
      const all = await api('profile/elders');
      elders = all.filter(e => (e.consent_status === 'active' || e.consent_status === 'pending_verify') && e.can_book);
    }
    if (!dialog.open || !dialog.isConnected) return;
    if (!elders.length) {
      content.innerHTML = '<p class="muted">当前暂无可代约的已授权老人，请先添加家人或等待老人确认授权。</p>' +
        '<div class="form-actions"><button type="button" class="primary" data-ui="elders-view">管理家人与授权</button></div>';
      return;
    }
    content.innerHTML = formCreate(elders);
    const form = content.querySelector('form');
    if (previousOrder) {
      form.dataset.previousOrder = previousOrder.id;
      form.prepend(Object.assign(document.createElement('p'), {
        className:'hint', textContent:'原服务单保留在预约记录。本次修改会提交一张新的预约单。'
      }));
    }
    const fields = form.elements;
    const custom = form.querySelector('.custom-service-fields');
    const requiredNote = form.querySelector('[data-note-required]');
    const transBox = form.querySelector('#booking-transparency');

    const updateServiceInfo = () => {
      const selected = catalog.services.find(service => service.id === Number(fields.service_id.value));
      const isCustom = Boolean(selected?.custom);
      custom.hidden = custom.disabled = !isCustom;
      fields.note.required = isCustom;
      requiredNote.hidden = !isCustom;
      fields.note.placeholder = isCustom ? '请填写备注' : '可填写申请说明';
      if (selected) {
        transBox.innerHTML = '<div class="transparency-card">' +
          '<p><strong>包含事项：</strong>' + scopeList(selected.scope_included || selected.description) + '</p>' +
          '<p class="muted"><strong>服务边界（不含）：</strong>' + html(selected.scope_excluded || '以社区审核为准') + '</p></div>';
      }
    };
    const draft = previousOrder ? { note: previousOrder.note, duration_hours: previousOrder.duration_hours } : bookingDraft.load();
    fields.service_id.value = String(service_id || draft?.service_id || catalog.services[0].id);
    if (user.role === 'family') {
      const targetElder = elder_id || draft?.elder_id;
      if (targetElder && elders.some(e => e.id === Number(targetElder))) fields.elder_id.value = String(targetElder);
    }
    if (draft?.date && !fields.date.value) fields.date.value = draft.date;
    if (draft?.hour) fields.hour.value = draft.hour;
    if (draft?.duration_hours) fields.duration_hours.value = draft.duration_hours;
    if (draft?.note && !fields.note.value) fields.note.value = draft.note;
    fields.custom_service_name.value = custom_service_name || draft?.custom_service_name || '';
    fields.custom_service_detail.value = custom_service_detail || draft?.custom_service_detail || '';
    fields.service_id.addEventListener('change', updateServiceInfo);
    form.addEventListener('input', () => {
      if (!previousOrder) bookingDraft.save(Object.fromEntries(new FormData(form)));
    });
    form.querySelector('#booking-speak-preview').onclick = () => {
      const selected = catalog.services.find(s => s.id === Number(fields.service_id.value));
      const text = '请核对您的预约：项目为' + (selected?.name || '') +
        '，预约日期' + (fields.date.value || '未选择') + '，时间' + (fields.hour.value || '') + '，服务时长' + fields.duration_hours.value + '小时' +
        (fields.note.value ? '，备注' + fields.note.value : '') + '。确认无误请点提交申请。';
      elderSpeech.speak(text);
    };
    updateServiceInfo();
    mountSlots(form);
  } catch (error) {
    if (dialog.open && dialog.isConnected) content.querySelector('p').textContent = error.message;
  }
}

function queryPage(path, filters, number) {
  const params = new URLSearchParams({ page: number });
  for (const [key, value] of Object.entries(filters)) {
    if (value && key !== 'date_preset') params.set(key, value);
  }
  return api(path + '?' + params.toString());
}

function filterSelect(label, name, options) {
  return '<label>' + html(label) + '<select name="' + name + '" aria-label="' + html(label) + '">' + options.join('') + '</select></label>';
}

function catalogOptions(items) {
  return items.map(item => option(item.id, item.name));
}

function filterFooter(reset, label = '筛选') {
  return '<p class="error span" role="alert" hidden></p><div class="filter-actions span">' +
    '<button type="button" class="quiet" data-ui="' + reset + '">重置</button>' +
    '<button class="primary">' + label + '</button></div>';
}

function updateUnread(button, count) {
  const badge = button.querySelector('.chat-badge');
  badge.hidden = !count;
  badge.textContent = count ? count + ' 条未读' : '';
  button.setAttribute('aria-label', '沟通 ' + code(Number(button.dataset.oid)) + (count ? ' ' + badge.textContent : ''));
}

function watchOrderMessages(request, filters, number) {
  const buttons = Array.from(app.querySelectorAll('[data-ui="order-inbox"]'));
  if (!buttons.length) return;
  let pending = false;
  const timer = setInterval(async () => {
    if (request !== viewRequest || !buttons[0].isConnected) {
      clearInterval(timer);
      return;
    }
    if (pending || document.visibilityState !== 'visible') return;
    pending = true;
    try {
      const data = await queryPage('orders', filters, number);
      if (request !== viewRequest || !buttons[0].isConnected) return;
      const unread = new Map(data.orders.map(order => [order.id, order.contact_unread_messages]));
      for (const button of buttons) updateUnread(button, unread.get(Number(button.dataset.oid)) || 0);
    } catch {} finally {
      pending = false;
    }
  }, 7000);
}

function orderFilterForm(mode, timeLabel) {
  const records = mode === 'records';
  return '<form id="filter-form" class="filter-grid order-filter" aria-label="服务单筛选">' +
    '<div class="order-filter-fields"><div class="appointment-filter" data-calendar>' +
    '<span class="filter-label" id="appointment-label">' + timeLabel + '</span>' +
    '<button class="quiet calendar-trigger" type="button" aria-haspopup="dialog" aria-expanded="false" aria-labelledby="appointment-label appointment-range">' +
    '<span class="calendar-size" aria-hidden="true">0000-00-00 至 0000-00-00</span>' +
    '<span id="appointment-range">全部时间</span><span class="calendar-chevron">' +
    lineIcon('<path d="m4 9 8 8 8-8"/>') + '</span></button>' +
    '<input name="start_date" type="hidden"><input name="end_date" type="hidden">' +
    '<input name="date_preset" type="hidden"><div class="calendar-panel" role="dialog" aria-label="选择' + timeLabel + '范围" hidden></div></div>' +
    '<div class="order-filter-selects">' +
    filterSelect('服务项目', 'service_id', [option('', '全部项目'), ...catalogOptions(catalog.services)]) +
    (user.role==='worker'?'':filterSelect('服务人员安排', 'worker_id', [option('', '全部安排'), option('unassigned', '待安排'), ...catalogOptions(catalog.workers)])) +
    filterSelect('状态', 'status', [option('', '全部状态'), ...(records ? [option('active', '办理中'), option('unfulfilled','未履约')] : []),
      ...Object.entries(user.role==='worker'?workerStates:catalog.status)
        .filter(([key]) => user.role==='worker'||records || !terminalStatuses.includes(key)).map(([key, label]) => option(key, label))]) +
    '</div></div>' +
    '<div class="order-filter-search"><label>搜索服务单<input name="keyword" maxlength="60" placeholder="输入单号、服务对象或项目"></label>' +
    filterFooter('reset-orders', records ? '搜索' : '筛选') + '</div></form>';
}

function fillFilters(id, values) {
  const form = document.getElementById(id);
  for (const field of form.querySelectorAll('select,input[name="keyword"]')) field.value = values[field.name] || '';
}

async function applyOrderFilters(form) {
  const mode = orderMode;
  const filters = Object.fromEntries(new FormData(form));
  const previous = orderLists[mode].filters;
  if (mode === 'records') {
    if (filters.status === 'active') {
      filters.bucket = 'active';
      delete filters.status;
    }
    if (filters.status === 'closed' && previous.outcome === 'failed') filters.outcome = 'failed';
  }
  const state = orderLists[mode] = { filters, page: 1 };
  form.querySelector('.error').hidden = true;
  try {
    await list(mode);
  } catch (error) {
    if (form.isConnected && orderLists[mode] === state) showError(form, error.message);
  }
}

async function list(mode = orderMode) {
  const records = mode === 'records';
  const residentRecords = records && isResidentRole(user.role);
  const timeLabel = residentRecords ? "服务时间" : "预约时间";
  orderMode = mode;
  const state = orderLists[mode];
  const { filters, page: number } = state;
  const previousForm = records ? app.querySelector('[data-view="records"] #filter-form') : null;
  const params = records || user.role==='worker' ? filters : { ...filters, bucket: 'active' };
  const request = ++viewRequest;
  const data = await queryPage('orders', params, number);
  if (request !== viewRequest) return;
  resetContent();
  if (number > 1 && !data.orders.length) {
    state.page--;
    return list(mode);
  }
  const title = records ? recordsLabel() : user.role === 'worker' ? '我的任务' : '服务办理';
  const subtitle = user.role==='worker' ? (records?'核对本人服务时间、履约结果和交接记录。':'查看分配给我的任务，接单后按约定时间上门。') : records ? (filters.outcome === 'failed' ? '查看未履约的服务单。' : '查看预约进度、来访核验码和服务详情。') :
    '查看仍在办理的服务单，高优先级与紧急单自动置顶。';
  const tools = residentRecords ? profileBack() + '<button class="primary" data-ui="services-view">预约服务</button>' :
    (user.role === 'admin' ? '<button class="primary" data-ui="proxy-view">电话 / 窗口代录</button>' : '');
  const tabs = user.role==='worker' ? [['','全部任务'],...Object.entries(workerStates)] : [['', '全部办理中'], ...Object.entries(catalog.status).filter(([key]) => !terminalStatuses.includes(key))];
  const quick = records ? '' : '<div class="queue-tabs" role="group" aria-label="按状态快速筛选">' +
    tabs.map(([value, label]) => '<button class="quiet" data-ui="quick-status" data-status="' + value +
      '" aria-pressed="' + ((filters.status || '') === value) + '">' + html(label) + '</button>').join('') + '</div>';
  const table = '<div class="scroll order-table"><table><thead><tr><th scope="col">服务单</th><th scope="col">服务对象</th>' +
    '<th scope="col">' + timeLabel + '</th><th scope="col">状态</th>' + (user.role==='worker'?'':'<th scope="col">服务人员 / 核验码</th>') + '' +
    '<th scope="col">操作</th></tr></thead><tbody>' +
    (data.orders.length ? data.orders.map(o => '<tr><td data-column="服务单"><strong>' + html(o.service_name) + '</strong>' +
      (o.priority && o.priority !== 'normal' ? ' <span class="tag-chip warn">' + html(o.priority_label) + '</span>' : '') +
      '<div class="muted row-code">' + code(o.id) + ' · ' + html(o.source_channel_label || '') + '</div></td><td data-column="服务对象">' +
      html(user.role === 'admin' && records ? withoutDemoLabel(o.elder_full_name) || '未登记姓名' :
        residentRecords ? elderDisplayName(o) : withoutDemoLabel(o.elder_name)) +
      '</td><td data-column="' + timeLabel + '">' + (residentRecords ? recordSlot(o.slot) : localSlot(o.slot)) + '</td><td data-column="状态">' + statusPill(o.status, o.outcome) +
      (o.dispatch_due ? '<div class="muted small-meta">待人工派单</div>' : '') +
      (o.latest_admin ? '<div class="muted small-meta">最近经办：' + html(o.latest_admin) + '</div>' : '') +
      (user.role==='worker'?'':'</td><td data-column="服务人员">' + html(o.worker_name || '待安排') +
      (o.visit_code ? '<div class="muted small-meta">核验码：<strong>' + html(o.visit_code) + '</strong></div>' : '')) +
      '</td><td data-column="操作"><div class="order-row-actions">' + orderLink(o, mode) +
      (!records && user.role === 'admin' && serviceChatAvailable(o) ? chatLink(o) : '') + '</div></td></tr>').join('') :
      '<tr><td colspan="6" class="muted">当前没有符合条件的服务单。</td></tr>') + '</tbody></table></div>';
  const pager = data.pages<=1 ? '<div class="pager">共 '+data.total+' 条</div>' : '<div class="pager"><span>第 ' + data.page + ' / ' + data.pages + ' 页 · 共 ' + data.total + ' 条</span><button class="quiet" data-ui="prev" ' +
    (number <= 1 ? 'disabled' : '') + '>上一页</button><button class="quiet" data-ui="next" ' +
    (number * data.page_size >= data.total ? 'disabled' : '') + '>下一页</button></div>';
  const focused = previousForm?.contains(document.activeElement) ? document.activeElement : null;
  workspaceFrame(mode, title, subtitle, '<section class="panel">' + quick + orderFilterForm(mode, timeLabel) + table + pager + '</section>', tools);
  const unread = new Map(data.orders.map(order => [order.id, order.contact_unread_messages]));
  for (const button of app.querySelectorAll('[data-ui="order-inbox"]')) updateUnread(button, unread.get(Number(button.dataset.oid)));
  watchOrderMessages(request, params, number);
  fillFilters('filter-form', records && filters.bucket === 'active' ? { ...filters, status: 'active' } : filters);
  const form = app.querySelector('#filter-form');
  const calendar = form.querySelector('[data-calendar]');
  const apply = () => applyOrderFilters(form);
  closeCalendar = appointmentCalendar.mount(calendar, filters, records ? apply : undefined);
  if (records) form.addEventListener('change', event => {
    if (event.target.matches('select')) apply();
  });
  refreshAtVisitDeadline(data.orders, () => list(mode));
  if (focused?.name) form.elements[focused.name]?.focus({ preventScroll: true });
  else if (focused?.matches('.calendar-trigger')) calendar.querySelector('.calendar-trigger').focus({ preventScroll: true });
}

function score(rating) {
  return '<span class="review-score"><span aria-hidden="true">' +
    '★'.repeat(rating) + '<span class="empty-stars">' + '★'.repeat(5 - rating) + '</span></span>' +
    '<strong>' + rating + ' / 5 分</strong></span>';
}

function residentReview(order) {
  if (order.review) {
    const review = order.review;
    const srcTag = review.source === 'phone_followup' ? '<span class="tag-chip info">电话回访代录</span>' : '<span class="tag-chip">线上评价</span>';
    const roleTag = review.reviewer_role ? '<span class="tag-chip">' + (review.reviewer_role === 'elder' ? '老人本人' : '家属') + '</span>' : '';
    return '<section class="panel"><h2>服务评价</h2><div class="badge-row">' + srcTag + roleTag + '</div>' + score(review.rating) +
      '<p class="review-comment">' + html(review.comment || '仅提交了评分。') + '</p>' +
      '<time class="muted" datetime="' + html(review.created_at) + '">' + timeStamp(review.created_at) + '</time></section>';
  }
  if (!order.can_review) return '';
  return '<section class="panel"><h2>评价本次服务</h2><form id="review-form">' +
    '<fieldset class="rating-field"><legend>满意度</legend><div class="rating-options">' +
    [1, 2, 3, 4, 5].map(value => '<label><input type="radio" name="rating" value="' + value + '" required>' +
      '<span>' + value + ' 分</span></label>').join('') +
    '</div></fieldset><label>评价与建议（选填）<textarea name="comment" rows="3" maxlength="500" ' +
    'placeholder="可以说说服务做得好的地方，或你希望改进的事项"></textarea></label>' +
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">提交评价</button></div></form></section>';
}

function feedbackCard(review) {
  const states = Object.entries(catalog.followup_status);
  const followup = states.map(([key, label]) => '<option value="' + key + '"' +
    (key === review.followup_status ? ' selected' : '') + '>' + label + '</option>').join('');
  return '<article class="feedback-card"><div class="feedback-card-head"><div>' +
    '<h3>' + html(review.service_name) + '</h3><p class="muted">' + code(review.order_id) + ' · ' +
    html(review.worker_name) + ' · 预约 ' + localSlot(review.slot) + '</p></div>' +
    '<span class="pill ' + (review.followup_status === 'pending' ? 'pending' : '') + '">' +
    html(catalog.followup_status[review.followup_status]) + '</span></div>' +
    '<div class="badge-row"><span class="tag-chip ' + (review.source === 'phone_followup' ? 'info' : '') + '">' +
    (review.source === 'phone_followup' ? '电话回访代录' : '线上提交') + '</span>' +
    '<span class="tag-chip">' + (review.reviewer_role === 'elder' ? '老人本人' : '家属') + '</span></div>' +
    score(review.rating) + '<p class="review-comment">' + html(review.comment || '仅提交了评分。') + '</p>' +
    '<div class="feedback-card-meta"><time class="muted" datetime="' + html(review.created_at) + '">' +
    timeStamp(review.created_at) + '</time><button class="text-button" data-order="' + review.order_id +
    '" data-from="feedback">查看服务单</button></div>' +
    (review.recorder_name ? '<p class="muted small-meta">代录：' + html(review.recorder_name) + '</p>' : '') +
    (review.followup_by ? '<p class="muted small-meta">最近跟进：' + html(review.followup_by) + '</p>' : '') +
    '<details><summary>跟进记录</summary>' +
    '<form class="followup-form" data-order-id="' + review.order_id + '">' +
    '<label>跟进状态<select name="status">' + followup + '</select></label>' +
    '<label>改进或表扬记录<textarea name="note" rows="2" maxlength="500" ' +
    'placeholder="记录回访、整改或值得推广的做法">' + html(review.followup_note) + '</textarea></label>' +
    (review.followed_at ? '<p class="hint">最近更新 ' + timeStamp(review.followed_at) + '</p>' : '') +
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">保存跟进</button></div></form>' +
    '</details></article>';
}

let lastUnreviewedOrders = [];
async function feedbackList() {
  const request = ++viewRequest;
  const data = await queryPage('feedback', feedbackFilters, feedbackPage);
  if (request !== viewRequest) return;
  if (feedbackPage > 1 && !data.reviews.length) {
    feedbackPage--;
    return feedbackList();
  }
  lastUnreviewedOrders = data.unreviewed_orders || [];
  stopOrderChat();
  current = action = null;
  const activeFilter = document.activeElement?.closest('#feedback-filter') ? document.activeElement : null;
  workspaceFrame('feedback', '服务评价与电话回访', '查看线上评价与电话回访记录，消除“只听会用手机的人”的样本偏差。',
    '<div class="stats">' + [['评价总数', data.total], ['平均评分', data.average === null ? '—' : data.average.toFixed(1)],
      ['3 分及以下', data.low_count], ['电话回访代录', data.phone_count || 0]]
    .map(([label, value]) => '<div class="stat"><span>' + label + '</span><strong>' + value + '</strong></div>').join('') + '</div>' +
    '<section class="panel"><h2>服务评价</h2><form id="feedback-filter" class="filter-grid" aria-label="服务反馈筛选">' +
    filterSelect('服务项目', 'service_id', [option('', '全部项目'), ...catalogOptions(catalog.services)]) +
    filterSelect('服务人员', 'worker_id', [option('', '全部人员'), ...catalogOptions(catalog.workers)]) +
    filterSelect('评分', 'rating', [option('', '全部评分'), option('low', '3 分及以下'),
      ...[5, 4, 3, 2, 1].map(n => option(n, n + ' 分'))]) +
    filterSelect('来源', 'source', [option('', '全部来源'), option('online', '线上提交'), option('phone_followup', '电话回访代录')]) +
    filterSelect('跟进状态', 'followup', [option('', '全部状态'),
      ...Object.entries(catalog.followup_status).map(([key, label]) => option(key, label))]) +
    '<button type="button" class="quiet" data-ui="reset-feedback">重置</button></form>' +
    (data.reviews.length ? '<div class="feedback-list">' + data.reviews.map(feedbackCard).join('') + '</div>' :
      '<p class="muted empty-feedback">当前没有符合条件的居民评价。</p>') +
    '<div class="pager"><span>第 ' + data.page + ' / ' + data.pages + ' 页 · 共 ' + data.total + ' 条</span><button class="quiet" data-ui="feedback-prev" ' +
    (feedbackPage <= 1 ? 'disabled' : '') + '>上一页</button><button class="quiet" data-ui="feedback-next" ' +
    (feedbackPage * data.page_size >= data.total ? 'disabled' : '') + '>下一页</button></div></section>',
    '<button type="button" class="primary" data-ui="phone-feedback">电话回访代录评价</button>' + qualityReportLink('ratings')
  );
  fillFilters('feedback-filter', feedbackFilters);
  const feedbackForm = app.querySelector('#feedback-filter');
  if (activeFilter?.name) feedbackForm.elements[activeFilter.name]?.focus({preventScroll:true});
  else if (activeFilter?.dataset.ui === 'reset-feedback') feedbackForm.querySelector('[data-ui="reset-feedback"]').focus({preventScroll:true});
  feedbackForm.addEventListener('change', event => {
    feedbackFilters = Object.fromEntries(new FormData(event.currentTarget));
    feedbackPage = 1;
    feedbackList().catch(err => toast(err.message));
  });
}

function actionForm() {
  if (!action) return '';
  const name = current.actions.find(x => x.key === action).label;
  const worker = ['assign', 'reassign'].includes(action);
  const visit = action === 'visit';
  const reschedule = action === 'reschedule';
  const needsAlt = ['reassign', 'decline', 'cancel', 'elder_decline'].includes(action);
  const required = ['reject', 'reassign', 'decline', 'elder_decline', 'visit', 'reschedule'].includes(action);
  const hours = Array.from({ length: 10 }, (_, i) => String(i + 8).padStart(2, '0') + ':00');
  const prompt = action === 'start' ? '到达服务地址后，确认开始本次服务。'
    : action === 'elder_decline' ? '若今天身体不适或临时不方便开门，提交后将立即通知上门人员和社区另行安排。'
    : action === 'confirm' ? (current.outcome === 'failed' ? '本次登记为未履约，确认后将结束服务单（之后仍可发起续办）。'
      : current.outcome === 'partial' ? '本次登记为部分完成，确认后可一键发起续办单处理遗留事项。' : '请在核对逐项交付清单后确认完成。')
    : '';
  const deliverablesEditor = visit && current.deliverables?.length
    ? '<div class="span"><p class="section-subtitle">逐项交付勾选</p><div class="stack-8">' +
      current.deliverables.map(d => '<div class="deliverable-editor-row" data-deliv-id="' + d.id + '">' +
        '<span>' + html(d.title) + '</span>' +
        '<select data-deliv-status><option value="done" selected>已完成</option><option value="incomplete">未完成</option><option value="pending">待确认</option></select>' +
        '<input data-deliv-note maxlength="120" placeholder="单项备注（选填）" value="' + html(d.note) + '"></div>').join('') +
      '</div></div>' : '';

  return '<section class="panel"><h2>' + html(name) + '</h2>' + (prompt ? '<p class="muted">' + html(prompt) + '</p>' : '') +
    '<form id="action-form"><div class="fields">' +
    (worker ? smartDispatchFieldHtml(current) : '') +
    (action==='arrival'?arrivalFields():'') + (visit?observationFields():'') +
    (visit ? '<label>整体履约结果<select name="outcome" required>' + option('', '请选择') +
      Object.entries(outcomes).map(([k, v]) => option(k, v)).join('') + '</select></label>' + deliverablesEditor +
      '<label class="span">遗留待办事项（选“部分完成”时必填）<input name="pending_items" maxlength="240" placeholder="例如：高处灯罩缺螺丝，需下次带备件补装"></label>' : '') +
    (reschedule ? '<label>新预约日期<input name="date" type="date" required value="' + html(current.slot.slice(0, 10)) +
      '"></label><label>新预约时间<select name="hour" required>' + hours.map(hour => '<option' +
      (hour === current.slot.slice(11) ? ' selected' : '') + '>' + hour + '</option>').join('') + '</select></label>' : '') +
    '<label class="span">' + (visit ? '现场履约记录' : reschedule ? '改约原因' : action === 'elder_decline' ? '今日不便说明' : required ? '处理原因' : '处理备注（选填）') +
    '<textarea name="note" rows="2" maxlength="240" ' + (required ? 'required' : '') + '></textarea></label>' +
    (needsAlt ? '<label class="span">替代 / 接续方案说明（老人与家属可见）<input name="reassignment_plan" maxlength="200" placeholder="例如：已联系许乐于明日 10:00 替班上门"></label>' : '') +
    (visit ? '<label class="span">给下次上门服务人员的交接摘要（选填，将自动写入该老人交接卡）<input name="handover_note" maxlength="300" placeholder="例如：客厅柜门已加固，老人习惯下午3点后接待"></label>' : '') +
    '</div><p class="error" role="alert" hidden></p><div class="form-actions"><button class="quiet" type="button" data-ui="cancel-action">返回</button>' +
    '<button class="primary">' + html(action === 'confirm' ? name : '确定' + name) + '</button></div></form></section>';
}

function chatPanel({ contact, subtitle, orderId, area }) {
  const emojis = ['😀', '😊', '👍', '🙏', '👌', '❤️', '🌷', '🎉', '🏠', '✅', '⏰', '👋'];
  return '<section class="panel chat-panel visit-chat"><div class="chat-choices" hidden></div>' +
    '<p class="chat-prompt muted">正在加载联系人…</p><div class="chat-room" hidden>' +
    '<header class="visit-chat-header"><span class="chat-avatar" aria-hidden="true">' + chatInitial(contact) + '</span>' +
    '<div class="visit-chat-contact"><h2 class="chat-recipient">' + html(contact) + '</h2>' +
    '<p class="muted">' + html(subtitle) + '</p></div>' +
    (orderId ? orderLink({ id: orderId }, area, '查看关联服务单') : '') + '</header>' +
    '<div class="chat-history" aria-label="聊天记录" tabindex="0">' +
    '<button class="quiet chat-older" type="button" hidden>查看更早消息</button>' +
    '<p class="chat-empty" hidden>还没有消息。</p><ol class="chat-entries"></ol></div>' +
    '<form class="chat-form"><div class="chat-attachment" hidden>' +
    '<img alt="待发送图片"><button type="button" class="quiet" data-chat-remove>移除图片</button></div>' +
    '<textarea aria-label="消息" name="body" rows="2" maxlength="1000" placeholder="输入消息…"></textarea>' +
    '<div class="chat-toolbar"><div class="chat-tools">' +
    '<button type="button" class="chat-icon-button" data-chat-emojis aria-label="表情" title="表情" ' +
    'aria-expanded="false" aria-controls="chat-emoji-options">' + lineIcon(
      '<circle cx="12" cy="12" r="9"/><path d="M8 14a4.5 4.5 0 0 0 8 0M9 9.5h.01m5.99 0h.01"/>') + '</button>' +
    '<button type="button" class="chat-icon-button" data-chat-image aria-label="图片" title="图片">' + lineIcon(
      '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8" cy="9" r="1.25"/>' +
      '<path d="m3 16 4-4 3 3 5-5 6 6"/>') + '</button>' +
    '<input type="file" accept="image/jpeg,image/png,image/webp,image/gif" data-chat-file hidden></div>' +
    '<div class="chat-send-actions">' +
    '<button type="button" class="chat-icon-button" data-chat-voice aria-label="语音输入" ' +
    'aria-pressed="false" title="语音输入">' + lineIcon(
      '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5.5 11v1a6.5 6.5 0 0 0 13 0v-1M12 18.5V22m-3 0h6"/>') + '</button>' +
    '<button type="submit" class="chat-icon-button chat-send" aria-label="发送" title="发送">' + lineIcon(
      '<path d="m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13"/>') + '</button></div></div>' +
    '<div class="chat-emoji-options" id="chat-emoji-options" aria-label="常用表情" hidden>' +
     '<div class="care-dialog-head"><strong>常用表情</strong><button type="button" class="care-layer-close" data-emoji-close aria-label="关闭" title="关闭">×</button></div><div class="emoji-scroll">' +
    emojis.map(emoji => '<button type="button" class="quiet" data-emoji="' + emoji + '">' + emoji + '</button>').join('') +
    '</div></div></form></div><p class="chat-status" role="status"></p></section>';
}

function openElderDecline(button, order) {
  const parentDialog = button.closest('.order-detail-dialog');
  const form = openProfileDialog(button, {
    title:'今日不便上门',
    description:'提交后将撤回本次上门安排，由社区重新安排。',
    formId:'elder-decline-form',
    confirm:'确认今日不便',
    fields:'<label>不便说明<textarea name="note" required rows="3" maxlength="240"></textarea></label>' +
      '<label>希望调整的时间或安排（选填）<input name="reassignment_plan" maxlength="200"></label>' +
      '<div class="form-actions"><button type="button" class="quiet" data-decline-cancel>取消</button></div>'
  });
  const popup = form.closest('dialog');
  form.querySelector('[data-decline-cancel]').onclick = () => popup.close();
  form.onsubmit = async event => {
    event.preventDefault();
    event.stopPropagation();
    const submit = form.querySelector('[type="submit"]');
    if (submit.disabled) return;
    const fields = Object.fromEntries(new FormData(form));
    const buttons = popup.querySelectorAll('button');
    buttons.forEach(button => button.disabled = true);
    try {
      const updated = await api('orders/' + order.id + '/elder_decline', fields);
      popup.close();
      current = updated;
      action = null;
      detail(parentDialog, '已登记今日不便，等待社区重新安排。');
    } catch (err) {
      showError(form, err.message);
    } finally {
      buttons.forEach(button => button.disabled = false);
    }
  };
}

function refreshAtVisitDeadline(orders, refresh) {
  clearTimeout(visitDeadlineTimer);
  const deadline = Math.min(...orders.filter(o => o.visit_code).map(o =>
    new Date(o.slot + '+08:00').getTime() + 3600000));
  if (!Number.isFinite(deadline)) return;
  const ticket = viewRequest;
  visitDeadlineTimer = setTimeout(() => {
    if (ticket === viewRequest) refresh().catch(error => toast(error.message));
  }, Math.min(2147483647, Math.max(50, deadline - Date.now() + 250)));
}

function orderOverview(o, inDialog, message) {
  const serviceTime = isResidentRole(user.role) && detailReturn === "records" ? ["服务时间", recordSlot(o.slot)] : ["预约时段", localSlot(o.slot)];
  const title = inDialog ? '<h2 id="order-detail-dialog-title">' + html(o.service_name) + '</h2>' : '<h1>' + html(o.service_name) + '</h1>';
  const exit = inDialog ? closeServiceDialogButton : '<button class="quiet" data-ui="back">' +
    html(({
      team: '返回派单工作群', 'manual-dispatch': '返回人工派单队列', 'worker-profile': '返回个人中心', activity: '返回我的办理记录', feedback: '返回服务反馈', records: '返回' + recordsLabel(), 'family-profile': '返回个人中心', 'elder-profile': '返回个人中心', inbox: '返回沟通中心', support: '返回' + supportLabel(),
      schedule: '返回日程排班', dashboard: '返回工作台', proxy: '返回代录页', plans: '返回周期计划'
    })[detailReturn] || '返回服务列表') + '</button>';
  return '<div class="detail-head"><div><p class="context">服务单 ' + code(o.id) + '</p>' + title + '</div>' + exit + '</div>' +
    '<p>' + statusPill(o.status, o.outcome) + '</p>' +
    (message ? '<p class="detail-confirmation" role="status">' + html(message) + '</p>' : '') +
    (user.role === 'admin' && o.team_dispatch ? '<p class="hint">' +
      (o.team_dispatch.due ? '无人自愿接单，需人工派单。' : '群内接单截止 ' + timeStamp(o.team_dispatch.deadline_at) + '。') + '</p>' : '') +
    (completedView(o)?resultHeader(o):orderStepperHtml(o) + visitCodeCardHtml(o)) + arrivalSummary(o) + (completedView(o)?'':transparencySectionHtml(o)) +
    '<dl class="detail-data">' +
    [['服务对象', html(user.role === 'admin' ? withoutDemoLabel(o.elder_full_name) || '未登记姓名' : elderDisplayName(o)) + (o.elder_zone ? '（' + html(o.elder_zone) + '）' : '')],
      serviceTime,
      ['服务时长', o.duration_hours + ' 小时'],
      ['服务人员', html(o.worker_name || '待安排')],
      ['申请人', html(o.requester_name) + '（' + html(o.source_channel_label || '') + '）'],
      ...(o.address ? [['服务地址', html(o.address)]] : []),
      ...(o.custom_service_detail ? [['具体需求', html(o.custom_service_detail), true]] : []),
      ...(o.note ? [['申请备注', html(withoutDemoLabel(o.note))]] : []),
      ...(o.assessment_basis ? [['评估依据', html(o.assessment_basis)]] : []),
      ...(o.outcome && !completedView(o) ? [['履约结果', html(outcomes[o.outcome] || o.outcome)], ['履约记录', html(o.visit_detail)]] : []),
      ...(o.confirmed_by_role ? [['确认人身份', o.confirmed_by_role === 'elder' ? '老人本人确认' : '家属代确认']] : [])
    ].map(([k, v, wide]) => '<div' + (wide ? ' class="span order-custom-detail"' : '') + '><dt>' + k + '</dt><dd>' + v + '</dd></div>').join('') + '</dl>' +
    '<div class="order-actions">' +
    (user.role === 'admin' && o.status === 'approved'
      ? o.team_dispatch
        ? '<button type="button" class="quiet" data-ui="team-view">' +
          (o.team_dispatch.due ? '查看人工派单队列' : '查看群内接单进度') + '</button>'
        : '<button type="button" class="primary" data-ui="team-share">发布到派单工作群</button>'
      : '') +
    o.actions.filter(a => a.key !== 'assign' || (o.team_dispatch?.due && o.slot > new Date(Date.now() + 28800000).toISOString().slice(0, 16))).map(a => '<button class="' + (['elder_decline','reject','cancel','decline'].includes(a.key) ? 'quiet danger-action' : a.key==='reschedule'?'quiet':'primary') + '" data-action="' + html(a.key) + '">' + html(a.label) + '</button>').join('') +
    '<button class="quiet" data-ui="order-inbox" data-oid="' + o.id + '" data-worker-id="' + (o.worker_id ?? '') + '"' + (serviceChatAvailable(o) ? '' : ' disabled') + '>' +
    (user.role === 'worker' ? '联系老人与家属' : '联系服务人员') + '</button>' +
    (user.role==='admin' && ['phone','window','home_visit'].includes(o.source_channel)?'<button class="quiet" data-care="print">打印受理回执</button>':'') +
    (o.can_edit_unfulfilled ? '<button class="primary" data-ui="edit-unfulfilled" aria-haspopup="dialog">修改服务单</button>' : '') +
    (!o.can_edit_unfulfilled && !completedView(o) && o.can_reopen ? '<button type="button" class="quiet" data-ui="reopen-order">复核重开 / 续办</button>' : '') +
    (o.can_complain ? '<button type="button" class="quiet danger-action" data-ui="complain-order">投诉</button>' : '') +
    (!completedView(o) && isResidentRole(user.role) && terminalStatuses.includes(o.status) ? '<button class="quiet" data-ui="rebook">再次预约</button>' : '') +
    '</div>';
}

function orderTimeline(o) {
  return '<h2>处理记录</h2><ul class="timeline">' + [...o.events].reverse().sort((a,b) => a.happened_at.localeCompare(b.happened_at)).map(e => '<li><strong>' +
    html(eventLabels[e.action] || e.action) + '</strong> <small>' + html(e.actor_name) + ' · ' + timeStamp(e.happened_at) +
    '</small>' + (e.note ? '<p>' + html(e.note) + '</p>' : '') + '</li>').join('') + '</ul>';
}

function detail(dialog = app.querySelector('.order-detail-dialog[open]'), message = '') {
  const o = current;
  const body = '<section class="panel" id="order-overview">' + orderOverview(o, Boolean(dialog), message) + '</section>' +
    actionForm() + (completedView(o)?transparencySectionHtml(o):safetyAndToolsHtml(o)) + deliverablesSectionHtml(o) + (completedView(o)?'':residentReview(o)) +
    '<section class="panel">' + orderTimeline(o) + '</section>';
  if (dialog) { dialog.innerHTML = body; frameCareDialog(dialog); }
  else {
    stopOrderChat();
    workspaceFrame(detailReturn, '', '', body);
  }
  refreshAtVisitDeadline([o], async () => {
    const ticket = viewRequest;
    const updated = await api('orders/' + o.id);
    if (ticket !== viewRequest || current?.id !== o.id || (dialog && !dialog.open)) return;
    if (app.querySelector('dialog[open]:not(.order-detail-dialog)')) return;
    current = updated;
    action = null;
    detail(dialog);
  });
}

async function openOrderDialog(opener) {
  const dialog = serviceDialog(opener, 'order-detail-dialog');
  const origin = opener.dataset.from;
  if (origin === 'inbox' || origin === 'support') dialog.classList.add('related-order-dialog');
  if (origin === 'dashboard') dialog.addEventListener('close', () => {
    if (dialog.dataset.updated && opener.isConnected) dashboard().catch(error => toast(error.message));
  }, { once: true });
  dialog.innerHTML = '<header class="detail-head"><h2 id="order-detail-dialog-title">服务单详情</h2>' +
    closeServiceDialogButton + '</header><p class="muted" role="status">正在加载服务单…</p>';
  showCareDialog(dialog);
  try {
    const order = await api('orders/' + opener.dataset.order);
    if (!dialog.open || !dialog.isConnected) return;
    current = order; detailReturn = origin; action = null;
    detail(dialog);
    dialog.querySelector('[data-dialog-cancel]')?.focus({ preventScroll: true });
  } catch (error) {
    if (dialog.open && dialog.isConnected) dialog.querySelector('[role="status"]').textContent = error.message;
  }
}

async function returnToOrigin() {
  switch (detailReturn) {
    case 'elder-profile':
    case 'family-profile':
    case 'worker-profile': return profileView();
    case 'records': return list('records');
    case 'inbox':
    case 'support': return inboxView();
    case 'feedback': return feedbackList();
    case 'team': return teamView();
    case 'manual-dispatch': return manualDispatchView();
    case 'activity': return adminActivityView();
    case 'assistant': return assistantView();
    case 'schedule': return dailySchedule();
    case 'dashboard': return dashboard();
    case 'proxy': return proxyBookingView();
    case 'plans': return recurringPlansView();
    default: return list('orders');
  }
}

async function enter() {
  if (androidClient && user.role === 'admin') {
    await api('logout', {});
    user = null;
    login();
    return;
  }
  elderSpeech.stop();
  globalThis.elderDemo?.render(user);
  catalog = await api('catalog');
  careMode.initForRole(user.role);
  document.querySelector('.top [data-global="emergency"]').hidden = !isResidentRole(user.role);
  feedbackFilters = {}; feedbackPage = 1;
  detailReturn = 'orders';
  assistantConversation = { account: null, exchanges: [], intent: '' };
  fromProfile=false; complaintStatus='';
  resetWorkspace();
  renderAccount();
  renderLocalDemoRoles(user);
  await dashboard();
}

document.addEventListener('click', event => {
  const button = event.target.closest('button:not(:disabled)');
  if (!button || button.hasAttribute('data-press')) return;
  button.setAttribute('data-press', '');
  setTimeout(() => button.removeAttribute('data-press'), 320);
}, true);

document.addEventListener('click', async event => {
  if (!event.composedPath().some(node => node instanceof HTMLElement && node.hasAttribute('data-calendar'))) closeCalendar();
  const button = event.target.closest('button[data-ui],button[data-order],button[data-action],button[data-demo]');
  if (!button) return;
  if (button.closest('.service-dialog[aria-busy="true"]')) return;
  try {
    if (button.matches('[data-ui$="-view"], [data-ui="support-orders"]')) inboxOrderReturn = null;
    if(button.matches('[data-ui$="-view"]')) fromProfile = !button.closest('.side-menu') && !!button.closest('[data-view="profile"]');
    if (button.dataset.demo) {
      if (globalThis.elderDemo) { await globalThis.elderDemo.select(button.dataset.demo); return; }
      const form = app.querySelector('#login-form');
      form.elements.username.value = button.dataset.demo;
      form.elements.password.value = 'Demo2027!';
      form.requestSubmit();
      return;
    }
    if (button.dataset.order) {
      if (button.getAttribute('aria-haspopup') === 'dialog') {
        await openOrderDialog(button);
        return;
      }
      const request = ++viewRequest;
      const order = await api('orders/' + button.dataset.order);
      if (request !== viewRequest || !button.isConnected) return;
      current = order; detailReturn = button.dataset.from || 'orders';
      action = null;
      detail();
      return;
    }
    if (button.dataset.action) {
      if (button.dataset.action === 'elder_decline') {
        openElderDecline(button, current);
        return;
      }
      action = button.dataset.action; detail();
      document.querySelector('#action-form')?.querySelector('input,select,textarea')?.focus();
      return;
    }
    switch (button.dataset.ui) {
      case 'register': openLoginAccountDialog(button, true); break;
      case 'forgot-password': openLoginAccountDialog(button, false); break;
      case 'local-demo-switch': await switchLocalDemo(button.dataset.role); break;
      case 'logout': ++viewRequest; await api('logout', {}); user = null; login(); break;
      case 'profile-view': await profileView(); break;
      case 'consents-view': await elderConsentsView(); break;
      case 'add-delegate': openNewDelegate(button); break;
      case 'complaint-history': openComplaintHistory(button); break;
      case 'elders-view': await eldersView(); break;
      case 'complaints-view': complaintStatus=''; await complaintsView(); break;
      case 'proxy-view': await proxyBookingView(); break;
      case 'plans-view': await recurringPlansView(); break;
      case 'edit-unfulfilled': await openBooking(button, { ...current, previousOrder: current }); break;
      case 'reopen-order': openReopenModal(button, current); break;
      case 'complain-order': complaintStatus=''; await complaintsView(current?.status === 'closed' ? current.id : ''); break;
      case 'phone-feedback': openPhoneFeedbackModal(button, lastUnreviewedOrders); break;
      case 'revoke-consent': {
        await api('elder/consents/' + button.dataset.familyId, { consent_status: 'revoked', can_book: false, can_view_health: false });
        await elderConsentsView();
        toast('已撤回该家属的代办授权。');
        break;
      }
      case 'verify-consent': await openConsentReview(button); break;
      case 'verify-identity': await openIdentityReview(button); break;
      case 'generate-plan': {
        const pid = button.dataset.planId;
        button.disabled = true;
        let res;
        try { res = await api('plans/' + pid + '/generate', {}); } finally { button.disabled = false; }
        const msg = '本次新生成 ' + res.created.length + ' 条工单' +
          (res.skipped.length ? '，跳过已存在 ' + res.skipped.length + ' 条' : '') +
          (res.conflicts.length ? '，发现 ' + res.conflicts.length + ' 处冲突' : '') + '。';
        const notice = '<div class="transparency-card mt-6"><strong>' + html(msg) + '</strong>' +
          (res.conflicts.length ? '<ul class="dispatch-warnings">' + res.conflicts.map(c =>
            '<li>' + html(c.slot.replace('T', ' ')) + '：' + html(c.reason) + '</li>').join('') + '</ul>' : '') + '</div>';
        const dialog = button.closest('dialog');
        if (dialog?.open && dialog.isConnected) await recurringPlansView(pid, notice);
        toast(msg);
        break;
      }
      case 'toggle-plan': {
        await api('plans/' + button.dataset.planId, { status: button.dataset.nextStatus });
        await recurringPlansView();
        toast('周期计划状态已更新。');
        break;
      }
      case 'back': await returnToOrigin(); break;
      case 'report-view': await reportView(undefined, button.dataset.quality); break;
      case 'suggestions-view': await suggestionsView(); break;
      case 'attendance-view': await attendanceView(); break;
      case 'activity-view': await adminActivityView(); break;
      case 'intake-activity-view': await adminActivityView(1, true); break;
      case 'assistant-view': await assistantView(); break;
      case 'team-view': await teamView(); break;
      case 'manual-dispatch-view': await manualDispatchView(); break;
      case 'team-share': {
        const form = openProfileDialog(button, {
          title: '发布待接服务单', formId: 'team-share-form', confirm: '发布到派单工作群',
          description: code(current.id) + ' · ' + current.service_name + ' · ' + current.slot.replace('T', ' '),
          fields: '<label class="span">群聊消息<textarea name="body" rows="3" maxlength="1000">这单谁有空？有意接单请点击「我来接单」。</textarea></label>'
        });
        form.dataset.oid = current.id;
        break;
      }
      case 'dashboard-view': await dashboard(); break;
      case 'services-view': servicesView(); break;
      case 'book-service': await openBooking(button, { service_id: Number(button.dataset.service) }); break;
      case 'rebook': await openBooking(button, current); break;
      case 'close-service-dialog': button.closest('dialog').close(); break;
      case 'orders-view': {
        const mode = isResidentRole(user.role) ? 'records' : 'orders';
        orderLists[mode] = {
          filters: mode === 'records' ? { bucket: 'active' } :
            (button.dataset.status ? { status: button.dataset.status } : {}), page: 1
        };
        await list(mode); break;
      }
      case 'today-orders': {
        const summary = await api('workspace');
        orderLists.records = { filters: { bucket: 'active', start_date: summary.today, end_date: summary.today, date_preset: '今天' }, page: 1 };
        await list('records'); break;
      }
      case 'elder-records-view':
        orderLists.records={filters:{recent:1},page:1}; await list('records'); break;
      case 'family-records-view':
      case 'records-view':
        orderLists.records = { filters: button.dataset.status ? { status: button.dataset.status } : {}, page: 1 };
        await list('records'); break;
      case 'exception-view':
        orderLists.records = { filters: { status: 'closed', outcome: 'failed' }, page: 1 }; await list('records'); break;
      case 'quick-status': {
        const state = orderLists[orderMode];
        state.filters.status = button.dataset.status;
        state.page = 1;
        await list(); break;
      }
      case 'schedule-view': scheduleDay = ''; scheduleWorker = ''; await dailySchedule(); break;
      case 'schedule-prev':
      case 'schedule-next': {
        scheduleDay = scheduleDateShift(scheduleDay, button.dataset.ui === 'schedule-prev' ? -1 : 1);
        const input = app.querySelector('#schedule-form [name="day"]');
        if (input) input.value = scheduleDay;
        await dailySchedule(); break;
      }
      case 'inbox-view':
      case 'support-orders':
        inboxArea = button.dataset.ui === 'inbox-view' ? 'inbox' : 'support';
        inboxFilters = {}; inboxPage = 1; inboxSelection = null; await inboxView(); break;
      case 'support-view': await supportView(); break;
      case 'return-contact-order': {
        const destination = inboxOrderReturn;
        if (!destination) break;
        const request = ++viewRequest;
        const order = await api('orders/' + destination.oid);
        if (request !== viewRequest) break;
        inboxOrderReturn = null;
        current = order;
        action = null;
        detailReturn = destination.origin;
        detail(null);
        break;
      }
      case 'order-inbox': {
        const area = user.role === 'admin' ? 'support' : 'inbox';
        const oid = Number(button.dataset.oid);
        const key = (user.role === 'admin' ? 'dispatch-' : 'visit-') + button.dataset.workerId;
        const orderDialog = button.closest('.order-detail-dialog');
        if (orderDialog && inboxArea === area && inboxSelection?.oid === oid && inboxSelection.key === key &&
            orderDialog.closest('.workspace-layout').dataset.view === area) {
          orderDialog.close();
          break;
        }
        inboxOrderReturn = button.closest('#order-overview') && !orderDialog ? { oid, origin: detailReturn } : null;
        inboxArea = area;
        await inboxView(oid, key);
        break;
      }
      case 'inbox-prev': inboxPage--; await inboxView(); break;
      case 'inbox-next': inboxPage++; await inboxView(); break;
      case 'feedback-view': await feedbackList(); break;
      case 'reset-orders':
        orderLists[orderMode] = { filters: {}, page: 1 };
        await list(); break;
      case 'reset-feedback': feedbackFilters = {}; feedbackPage = 1; await feedbackList(); break;
      case 'feedback-prev': feedbackPage--; await feedbackList(); break;
      case 'feedback-next': feedbackPage++; await feedbackList(); break;
      case 'cancel-action': action = null; detail(); break;
      case 'next':
        orderLists[orderMode].page++;
        await list(); break;
      case 'prev':
        orderLists[orderMode].page--;
        await list(); break;
    }
  } catch (err) { toast(err.message); }
});

app.addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.target;
  if (form.id === 'filter-form') {
    await applyOrderFilters(form);
    return;
  }
  const fields = Object.fromEntries(new FormData(form));
  const submit = form.querySelector('button[type="submit"], button:not([type="button"])');
  const dialog = form.closest('.profile-editor');
  const cancel = dialog?.querySelector('[data-dialog-cancel]');
  const serviceModal = dialog?.classList.contains('service-dialog');
  if (submit?.disabled || (serviceModal && dialog.hasAttribute('aria-busy'))) return;
  if (serviceModal) dialog.setAttribute('aria-busy', 'true');
  if (submit) submit.disabled = true;
  if (cancel) {
    cancel.disabled = true;
    const errEl = form.querySelector('.error');
    if (errEl) errEl.hidden = true;
  }
  try {
    if (form.id === 'inbox-filter') {
      inboxFilters = fields; inboxPage = 1; inboxSelection = null; await inboxView();
    }
    if (form.id === 'schedule-form') {
      scheduleDay = fields.day; scheduleWorker = fields.worker_id || ''; await dailySchedule();
    }
    if (form.id === 'feedback-filter') {
      feedbackFilters = fields; feedbackPage = 1; await feedbackList();
    }
    if (form.id === 'review-form') {
      const oid = current.id;
      const review = await api('orders/' + oid + '/review', { rating: Number(fields.rating), comment: fields.comment });
      if (current?.id === oid) {
        current = review;
        detail(dialog, serviceModal ? '评价已提交。' : '');
      }
      if (!serviceModal) toast('评价已提交。');
    }
    if (form.classList.contains('followup-form')) {
      await api('feedback/' + form.dataset.orderId, fields);
      if (form.isConnected) await feedbackList();
      toast('跟进记录已保存。');
    }
    if (form.id === 'elder-add-delegate') {
      const family_username=(fields.family_username||'').trim();
      if(!family_username)throw new Error('请填写对方的家属端登录账号。');
      const {relationship}=relationshipPayload(form,fields);
      const can_book=form.elements.can_book.checked,can_view_health=form.elements.can_view_health.checked;
      if(!can_book&&!can_view_health)throw new Error('请至少勾选一项想授予的权限。');
      if(!form.elements.confirm_grant.checked)throw new Error('请先确认账号及授权内容。');
      await api('elder/consents',{family_username,relationship,can_book,can_view_health});
      if(dialog?.isConnected){dialog.close();await elderConsentsView();}
      toast('已新增代办人，授权范围可在个人中心随时修改。');
    }
    if (form.classList.contains('consent-form')) {
      await api('elder/consents/' + form.dataset.familyId, {
        consent_status: 'active',
        can_book: Boolean(form.elements.can_book?.checked),
        can_view_health: Boolean(form.elements.can_view_health?.checked),
      });
      await elderConsentsView();
      toast('代办授权权限已更新。');
    }
    if (form.id === 'elder-brief-form') {
      await api('elder/visit-brief', {
        ...fields,
        preferred_worker_id: fields.preferred_worker_id ? Number(fields.preferred_worker_id) : null,
      });
      toast('入户安全卡与偏好已保存。');
    }
    if (form.id === 'team-share-form') {
      await api('team/share', {...fields, order_id: Number(form.dataset.oid)});
      if (form.isConnected) {
        dialog.close();
        await teamView();
      }
      toast('服务单已发布到派单工作群。');
    }
    if (form.id === 'suggestion-form') {
      await api('suggestions', fields);
      form.reset();
      form.querySelector('.error').hidden = true;
      toast('服务建议已提交，感谢您的反馈。');
    }
    if (form.id === 'complaint-form') {
      await api('complaints', {
        category: fields.category,
        order_id: fields.order_id ? Number(fields.order_id) : null,
        content: fields.content,
        anonymous: Boolean(form.elements.anonymous?.checked),
      });
      await complaintsView();
      toast('保密投诉已提交，社区将指派独立人员核查处理。');
    }
    if (form.id === 'complaint-handle-form') {
      const page = Number(form.dataset.page || 1);
      await api('complaints/' + form.dataset.cid, fields);
      if (form.isConnected) {
        dialog.close();
        await complaintsView('', page);
        app.querySelector('[data-complaint-edit="' + form.dataset.cid + '"]')?.focus();
      }
      toast('投诉处理结果已更新。');
    }
    if (form.id === 'proxy-order-form') {
      const created = await api('orders', {
        elder_id: Number(fields.elder_id),
        service_id: Number(fields.service_id),
        slot: fields.date + 'T' + fields.hour,
        custom_service_name:fields.custom_service_name,
        source_channel: fields.source_channel,
        priority: fields.priority,
        offline_ref: fields.offline_ref,
        assessment_basis: fields.assessment_basis,
        note: fields.note,
        auto_approve: Boolean(form.elements.auto_approve?.checked),
      });
      current = created; action = null; detailReturn = 'proxy';
      detail(null, '代录服务单 ' + code(created.id) + ' 已进入统一排班队列。');
      toast('代录服务单已提交。');
    }
    if (form.id === 'plan-create-form') {
      const checkedDays = [...form.querySelectorAll('[name="weekdays"]:checked')].map(el => Number(el.value));
      await api('plans', {
        ...(fields.elder_id ? { elder_id: Number(fields.elder_id) } : {}),
        service_id: Number(fields.service_id),
        weekdays: checkedDays,
        hour: fields.hour,
        start_date: fields.start_date,
        end_date: fields.end_date,
        note: fields.note,
      });
      await recurringPlansView();
      toast('周期服务计划已创建。');
    }
    if (form.id === 'login-form' || form.id === 'switch-form') {
      if (form.id==='login-form' && (!fields.username.trim() || !fields.password)) {
        showError(form,!fields.username.trim()?'请输入账号。':'请输入密码。');
        form.elements[!fields.username.trim()?'username':'password'].focus();
        return;
      }
      user = await api('login', fields);
      dialog?.close();
      await enter();
    }
    if (form.id === 'register-form') {
      const { id_photo, age, ...signup } = fields;
      if (signup.role === 'user') signup.age = Number(age);
      const recovery = await api('register', signup);
      showRecoveryCode(dialog, roleLabels[recovery.role] + '账号注册成功', recovery);
    }
    if (form.id === 'reset-password-form') {
      const recovery = await api('password/reset', fields);
      showRecoveryCode(dialog, '密码已重置', recovery);
    }
    if (form.id === 'recovery-form') {
      const recovery = await api('profile/recovery', fields);
      showRecoveryCode(dialog, '新的密码恢复码', recovery);
    }
    if (form.id === 'profile-form') {
      const {identity_photo, remove_identity_photo, ...profileFields} = fields;
      const payload = { ...profileFields, age: fields.age === '' ? null : Number(fields.age) };
      if (identity_photo?.size) {
        const picture = await orderChat.prepareImage(identity_photo);
        payload.identity_photo = picture.encoded;
        URL.revokeObjectURL(picture.preview);
      } else if (remove_identity_photo) {
        payload.remove_identity_photo = true;
      }
      const updated = await api('profile', payload);
      if (user?.id === updated.id) { user = updated; renderAccount(); }
      if (dialog?.isConnected) {
        dialog.close();
        await profileView(true);
      }
      toast('资料已保存。');
    }
    if (form.id === 'link-elder-form') {
      const res = await api('profile/elders/link', relationshipPayload(form,fields));
      if (dialog?.isConnected) dialog.close();
      await eldersView(res.id);
      toast(res.message || '关联申请已发送。');
    }
    if (form.id === 'remove-elder-form') {
      const id = Number(form.dataset.elderId);
      await api('profile/elders/' + id + '/remove', {});
      if (dialog?.isConnected) {
        dialog.close();
        app.querySelector('.elder-dialog[open]')?.close();
        if (app.querySelector('[data-view="profile"]')) await profileView(); else await eldersView();
        toast('已解除与该老人的关联。');
      }
    }
    if (form.id === 'elder-form') {
      const id = form.dataset.elderId;
      const path = 'profile/elders' + (id ? '/' + id : '');
      const body = relationshipPayload(form,fields);
      delete body.evidence_kind;delete body.consent_confirm;
      if(!id)body.consent_evidence=await form.consentEvidence();
      const saved = await api(path, {...body, age: fields.age === '' ? null : Number(fields.age) });
      catalog = await api('catalog');
      if (dialog?.isConnected) {
        dialog.close();
        app.querySelector('.elder-dialog[open]')?.close();
        await eldersView(saved.id);
        toast(id ? '家人资料与安全卡已保存。' : '档案及同意凭证已存档，等待社区管理员核验。');
      }
    }
    if (form.id === 'password-form') {
      const username = user.username;
      await api('profile/password', fields);
      dialog.close();
      ++viewRequest; user = null; login(username);
      app.querySelector('#login-form [name="password"]').focus();
      toast('密码已更新。请使用新密码重新登录。');
    }
    if (form.id === 'create-form') {
      const payload = {
        service_id: Number(fields.service_id),
        slot: fields.date + 'T' + fields.hour,
        duration_hours: Number(fields.duration_hours),
        note: fields.note,
        custom_service_name: fields.custom_service_name,
        custom_service_detail: fields.custom_service_detail,
      };
      if (user.role === 'family') payload.elder_id = Number(fields.elder_id);
      const original = form.dataset.previousOrder;
      const order = await api(original ? 'orders/' + original + '/reopen' : 'orders',
        original ? { ...payload, edit:true } : payload);
      if (!original) bookingDraft.clear();
      if (form.isConnected) {
        dialog.close();
        current = order; action = null;
        orderLists.records = { filters: {}, page: 1 };
        detailReturn = 'records'; detail(null);
        toast('申请已提交。');
      }
    }
    if (form.id === 'action-form') {
      const body = { ...fields };
      if (body.worker_id) body.worker_id = Number(body.worker_id);
      if (body.force_override) body.force_override = true;
      const candidate=current.dispatch_candidates?.find(c=>c.id===body.worker_id);
      if(candidate?.override_required){
        if(!body.force_override || !body.note?.trim())throw new Error('请先与老人协调，勾选确认并填写原因。');
        if(!confirm(candidate.warnings.join('，')+'。确认已经协调，继续派单？'))return;
      }
      if (action === 'reschedule') body.slot = body.date + 'T' + body.hour;
      if (action === 'visit') {
        body.flags = new FormData(form).getAll('flags');
        const rows = [...form.querySelectorAll('[data-deliv-id]')];
        if (rows.length) {
          body.deliverables = rows.map(row => ({
            id: Number(row.dataset.delivId),
            status: row.querySelector('[data-deliv-status]').value,
            note: row.querySelector('[data-deliv-note]').value,
          }));
        }
      }
      const result = await api('orders/' + current.id + '/' + action, body);
      if (dialog?.classList.contains('order-detail-dialog')) {
        dialog.dataset.updated = 'true';
        if (action === 'decline') {
          dialog.close();
          if (detailReturn === 'inbox' || detailReturn === 'support') {
            inboxSelection = null;
            await inboxView();
          }
          toast('处理结果已保存。');
        } else {
          current = result; action = null; detail(dialog, '处理结果已保存。');
          dialog.querySelector('[data-dialog-cancel]')?.focus({ preventScroll: true });
        }
      } else {
        if (action === 'decline') { await list('orders'); } else { current = result; action = null; detail(); }
        toast('处理结果已保存。');
      }
    }
  } catch (err) {
    if (form.querySelector('.error')) showError(form, err.message);
    else toast(err.message);
  } finally {
    if (submit) submit.disabled = false;
    if (cancel) cancel.disabled = false;
    if (serviceModal) dialog.removeAttribute('aria-busy');
  }
});

api('session').then(result => { user = result; return user ? enter() : login(); }).catch(err => {
  app.textContent = err.message;
});
