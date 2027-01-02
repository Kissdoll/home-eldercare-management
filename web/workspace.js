let orderMode = 'orders';
const orderLists = {
  orders: { filters: {}, page: 1 }, records: { filters: {}, page: 1 }
};
let inboxFilters = {}, inboxPage = 1, inboxSelection = null, inboxArea = 'inbox';
let inboxOrderReturn = null;
let scheduleDay = '', scheduleWorker = '';

const terminalStatuses = ['closed', 'rejected', 'cancelled'];
const isResidentRole = role => role === 'elder' || role === 'family';

function resetWorkspace() {
  orderMode = 'orders';
  for (const state of Object.values(orderLists)) {
    state.filters = {};
    state.page = 1;
  }
  inboxFilters = {}; inboxPage = 1; inboxSelection = null; inboxArea = 'inbox';
  inboxOrderReturn = null;
  scheduleDay = ''; scheduleWorker = '';
}

function recordsLabel() {
  if (user.role === 'worker') return '服务记录';
  if (user.role === 'elder') return '我的服务记录';
  return '预约记录';
}

function supportLabel() {
  return '沟通中心';
}

// Keep the modal's title and exit outside the scrolling area. Move the existing
// nodes, not copies, so form validation, disabled states and event bindings survive.
let careDialogTitleSequence = 0;
function frameCareDialog(dialog) {
  if (dialog.firstElementChild?.classList.contains('care-dialog-head')) return;
  const title = dialog.querySelector('h2');
  const close = dialog.querySelector('.care-layer-close');
  const oldHeader = title.closest('header,.detail-head');
  if (!title.id) title.id = 'care-dialog-title-' + (++careDialogTitleSequence);
  dialog.setAttribute('aria-labelledby', title.id);
  const head = document.createElement('div');
  head.className = 'care-dialog-head';
  head.append(title, close);
  if (oldHeader && !oldHeader.childElementCount) oldHeader.remove();
  const scroll = document.createElement('div');
  scroll.className = 'care-dialog-scroll';
  scroll.append(...Array.from(dialog.childNodes));
  dialog.classList.add('care-dialog');
  dialog.replaceChildren(head, scroll);
}
function showCareDialog(dialog) {
  frameCareDialog(dialog);
  dialog.showModal();
}

const narrowSidebar = matchMedia('(max-width: 760px)');
const sidebarClosedGroups = new Set();
let sidebarCollapsed = false;
let sidebarDrawerOpen = false;

function syncSidebar(focus = false) {
  const layout = document.querySelector('.workspace-layout');
  const open = document.querySelector('#sidebar-open');
  if (!layout) {
    open.hidden = true;
    sidebarDrawerOpen = false;
    return;
  }
  const expanded = narrowSidebar.matches ? sidebarDrawerOpen : !sidebarCollapsed;
  layout.classList.toggle('nav-collapsed', !expanded);
  layout.classList.toggle('nav-drawer-open', narrowSidebar.matches && expanded);
  const nav = layout.querySelector('.side-menu');
  nav.inert = !expanded;
  open.hidden = expanded;
  open.setAttribute('aria-expanded', String(expanded));
  if (focus) (expanded ? nav.querySelector('.sidebar-close') : open).focus();
}

function setSidebar(expanded) {
  if (narrowSidebar.matches) sidebarDrawerOpen = expanded;
  else sidebarCollapsed = !expanded;
  syncSidebar(true);
}

narrowSidebar.addEventListener('change', () => { sidebarDrawerOpen = false; syncSidebar(); });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && sidebarDrawerOpen && !document.querySelector('dialog[open]')) setSidebar(false);
});

function workspaceFrame(active, title, description, body, tools = '', titleControl = '') {
  const chatSvg = lineIcon(
    '<path d="M5 4h10a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H7l-4 3V6a2 2 0 0 1 2-2z"/>' +
    '<path d="M8 8h4m-4 3h6m-3 6a2 2 0 0 0 2 2h4l4 2V11a2 2 0 0 0-1-1.7"/>');
  const supportSvg = lineIcon(
    '<path d="M4 12V10a8 8 0 0 1 16 0v6a4 4 0 0 1-4 4h-3"/>' +
    '<rect x="3" y="10" width="4" height="7" rx="2"/><rect x="17" y="10" width="4" height="7" rx="2"/>' +
    '<path d="M10 20h3"/>');

  const groups = {
    admin: [
      ['用户服务', [['orders', '服务办理', '▤'], ['proxy', '电话/窗口代录', '☎']]],
      ['人员安排', [['schedule', '日程排班', '▦'], ['attendance', '人员考勤', '✓'], ['plans', '周期计划', '↻']]],
      ['服务反馈', [['feedback', '服务评价', '☆'], ['complaints', '投诉处理', '⚑'], ['suggestions', '服务建议', '✎']]],
      ['其它', [['support', '沟通中心', supportSvg], ['records', recordsLabel(), '◷'], ['report', '社区运营', '▥']]],
    ],
    elder: [
      ['用户服务', [['services', '我要预约', '＋'], ['plans', '周期计划', '↻'], ['records', recordsLabel(), '◷']]],
      ['服务反馈', [['complaints', '保密投诉', '⚑'], ['suggestions', '服务建议', '✎']]],
      ['其它', [['support', '沟通中心', supportSvg]]],
    ],
    family: [
      ['用户服务', [['services', '替家人预约', '＋'], ['plans', '周期计划', '↻'], ['records', recordsLabel(), '◷']]],
      ['人员安排', [['elders', '家人档案与授权', '♥']]],
      ['服务反馈', [['complaints', '保密投诉', '⚑'], ['suggestions', '服务建议', '✎']]],
      ['其它', [['support', '沟通中心', supportSvg]]],
    ],
    worker: [
      ['用户服务', [['orders', '我的任务', '▤'], ['records', recordsLabel(), '◷']]],
      ['人员安排', [['schedule', '日程排班', '▦']]],
      ['其它', [['support', '沟通中心', supportSvg]]],
    ],
  };
  if (active === 'inbox') active = 'support';
  const accountKey = user.role + ':' + user.id;
  const link = ([key, label, icon]) => '<button class="side-link" data-ui="' + key + '-view"' +
    (key === active ? ' aria-current="page"' : '') + '><span class="side-icon" aria-hidden="true">' + icon +
    '</span><span>' + html(label) + '</span></button>';
  const home = ({elder: '我的服务', family: '家庭工作台'})[user.role] || '工作台';
  const menu = link(['dashboard', home, '⌂']) + groups[user.role].map(([name, links]) => {
    const key = accountKey + ':' + name;
    return '<details class="side-group" data-side-group="' + html(key) + '"' +
      (sidebarClosedGroups.has(key) ? '' : ' open') + '><summary><span>' + name +
      '</span><span class="side-group-count"></span></summary><div>' + links.map(link).join('') + '</div></details>';
  }).join('') + link(['assistant', 'AI助手', chatSvg]) + link(['profile', '个人中心', '♙']);
  app.classList.add('workspace-shell');
  app.innerHTML = '<div class="workspace-layout" data-role="' + html(user.role) + '" data-view="' + active + '"><button type="button" class="sidebar-scrim" aria-label="关闭侧栏" tabindex="-1"></button>' +
    '<nav id="workspace-navigation" class="side-menu" aria-label="功能导航">' +
    '<div class="side-role"><span>' + html(roleLabels[user.role]) + '</span>' +
    '<button type="button" class="sidebar-close" aria-label="收起侧栏" title="收起侧栏" aria-controls="workspace-navigation" aria-expanded="true">‹</button></div>' +
    menu + '</nav>' +
    '<div class="workspace-main">' + (title ? '<div class="workspace-heading"><div>' +
      (titleControl ? '<div class="workspace-title"><h1>' + html(title) + '</h1>' + titleControl + '</div>' : '<h1>' + html(title) + '</h1>') +
      (description ? '<p>' + html(description) + '</p>' : '') + (tools ? '<div class="heading-actions">' + tools + '</div>' : '') + '</div>' +
      (active === 'dashboard' ? '<div class="dashboard-visual" aria-hidden="true"></div>' : '') + '</div>' : '') + body + '</div></div>';
  for (const group of app.querySelectorAll('.side-group')) {
    group.addEventListener('toggle', () => {
      if (!group.isConnected) return;
      const key = group.dataset.sideGroup;
      if (group.open) sidebarClosedGroups.delete(key);
      else sidebarClosedGroups.add(key);
    });
  }
  sidebarDrawerOpen = false;
  syncSidebar();
  document.querySelector('#sidebar-open').onclick = () => setSidebar(true);
  app.querySelector('.sidebar-close').onclick = () => setSidebar(false);
  app.querySelector('.sidebar-scrim').onclick = () => setSidebar(false);
  app.querySelector('#resident-contact-mode')?.addEventListener('change', async event => {
    const mode = event.target.value;
    try {
      if (mode === 'general') {
        await supportView();
      } else {
        inboxArea = mode === 'visit' ? 'inbox' : 'support';
        inboxFilters = {};
        inboxPage = 1;
        inboxSelection = null;
        await inboxView();
      }
    } catch (err) {
      toast(err.message);
    }
  });
  updateBadges();
  if(!title && current) window.scrollTo(0,0);
}

function resetContent() {
  if (app.querySelector('.assistant-layout')) elderSpeech.stop();
  stopOrderChat();
  current = action = null;
}

function orderLink(order, from, label = '查看详情') {
  const opensDialog = from === 'inbox' || from === 'support';
  return '<button type="button" class="text-button" data-order="' + order.id + '" data-from="' + from +
    '"' + (opensDialog ? ' aria-haspopup="dialog"' : '') +
    ' aria-label="' + html(label + ' ' + code(order.id)) + '">' + html(label) + '</button>';
}

function serviceChatAvailable(order) {
  return Boolean(order.worker_id) &&
    (user.role === 'admin' || ['accepted', 'submitted', 'closed'].includes(order.status));
}

function chatLink(order) {
  return '<button type="button" class="text-button" data-ui="order-inbox" data-oid="' + order.id +
    '" data-worker-id="' + order.worker_id + '" aria-label="沟通 ' + code(order.id) + '">沟通<span class="chat-badge" hidden></span></button>';
}

function formatDay(day) {
  return day ? html(day) : '';
}

function scheduleDateShift(day, count) {
  const date = new Date(day + 'T00:00:00Z');
  date.setUTCDate(date.getUTCDate() + count);
  return date.toISOString().slice(0, 10);
}

function queueItems(items, from, empty = '当前暂无待处理的服务单。') {
  return items.length ? '<ul class="queue-list">' + items.map(o => '<li><div class="queue-time">' +
    '<strong>' + html(o.slot.slice(11, 16)) + '</strong><span>' + html(o.slot.slice(5, 10)) +
    '</span></div><div class="queue-name"><strong>' + html(o.service_name) +
    (o.priority && o.priority !== 'normal' ? ' <span class="tag-chip warn">' + html(catalog.priorities[o.priority] || o.priority) + '</span>' : '') +
    '</strong><span>' +
    code(o.id) + ' · ' + html(withoutDemoLabel(o.elder_name)) + (o.worker_name ? ' · ' + html(o.worker_name) : '') +
    (o.dispatch_due ? ' · 待人工派单' : '') + (o.latest_admin ? ' · 经办：' + html(o.latest_admin) : '') +
    (o.visit_code ? ' · 核验码 ' + html(o.visit_code) : '') +
    '</span></div>' + statusPill(o.status, o.outcome) + orderLink(o, from) + '</li>').join('') + '</ul>' :
    '<p class="workspace-empty">' + html(empty) + '</p>';
}

async function dashboard() {
  const request = ++viewRequest;
  const data = await api('workspace');
  if (request !== viewRequest) return;
  resetContent();
  const count = key => data.counts[key] || 0;
  const active = ['pending', 'approved', 'assigned', 'accepted', 'submitted'].reduce((sum, key) => sum + count(key), 0);

  let cards, actions, primaryBtn, extraBanner = '';
  if (user.role === 'admin') {
    cards = [
      ['待审核', count('pending'), 'orders-view', 'pending'],
      ['待派单', count('approved'), 'orders-view', 'approved'],
      ['未办结投诉', data.open_complaints || 0, 'complaints-view'],
      ['待核验代办', data.pending_verify || 0, 'proxy-view'],
    ];
    actions = [
      ['电话 / 窗口代录', '将线下热线或窗口申请录入统一排班队列。', 'proxy-view'],
      ['打开日程排班', '查看工作人员当天的上门安排和片区分布。', 'schedule-view'],
      ['管理周期计划', '一键批量生成送餐、助洁等周期性服务单。', 'plans-view'],
      ['查看服务反馈', '筛查居民评价或补录电话回访评价。', 'feedback-view'],
    ];
    primaryBtn = '<button class="primary" data-ui="proxy-view">电话 / 窗口代录</button>';
  } else if (user.role === 'worker') {
    cards = [
      ['待接单', count('assigned'), 'orders-view', 'assigned'],
      ['待上门', count('accepted'), 'orders-view', 'accepted'],
      ['今日任务', data.today_total, 'schedule-view'],
      ['已完成', count('closed'), 'records-view', 'closed'],
    ];
    actions = [
      ['查看每日日程', '核对上门时段、片区、工具清单与安全卡。', 'schedule-view'],
      ['查看' + recordsLabel(), '复核上门服务的进度和交付结果。', 'records-view'],
      ['打开沟通中心', '在接单后直接联系老人本人与家属。', 'inbox-view'],
    ];
    primaryBtn = '<button class="primary" data-ui="schedule-view">查看日程</button>';
  } else if (user.role === 'elder') {
    cards = [
      ['正在办理', active, 'orders-view'],
      ['即将上门 / 服务中', count('accepted') + count('submitted'), 'records-view', 'accepted'],
      ['已完成服务', count('closed'), 'records-view', 'closed'],
      ['待确认家属授权', data.pending_consents || 0, 'consents-view'],
    ];
    actions = [
      ['我要预约上门服务', '查看服务范围并选择预约时间。', 'services-view'],
      ['管理谁可以帮我代办', '亲自同意、收紧或撤回家属的代约与健康查看权限。', 'consents-view'],
      ['保密投诉', '向社区反映服务问题。', 'complaints-view'],
      ['服务建议', '提交服务或产品改进建议。', 'suggestions-view'],
    ];
    const nextCodeOrder = data.visits?.[0];
    const voiceSummary = user.name + '您好。您当前有' + active + '条正在办理的服务，今日预约' + data.today_total + '条。' +
      (nextCodeOrder ? '最近一条已派单服务是' + nextCodeOrder.service_name + '，上门人员' + (nextCodeOrder.worker_name || '') + '，6位核验码是' + nextCodeOrder.visit_code.split('').join(' ') + '。' : '');
    primaryBtn = '<button class="primary" data-ui="services-view">我要预约服务</button> ' + elderSpeech.button(voiceSummary, '语音播报近况');
    if (nextCodeOrder) {
      extraBanner = visitCarousel(data.visits);
    }
    if (data.pending_consents > 0) {
      extraBanner += '<div class="duplicate-alert mb-14">您有 <strong>' + data.pending_consents +
        '</strong> 条家属代办关联申请等待本人确认。<button type="button" class="text-button" data-ui="consents-view">立即前往确认</button></div>';
    }
  } else {
    cards = [
      ['家人办理中', active, 'orders-view'],
      ['服务中', count('submitted'), 'records-view', 'submitted'],
      ['已完成', count('closed'), 'records-view', 'closed'],
      ['今日预约', data.today_total, 'today-orders'],
    ];
    actions = [
      ['替家人预约服务', '查看服务范围并为家人安排预约。', 'services-view'],
      ['管理家人档案与安全卡', '维护老人门禁、行动能力与沟通习惯，或关联老人账号。', 'elders-view'],
      ['查看周期计划', '管理固定频次的助餐、助洁和探访安排。', 'plans-view'],
      ['保密投诉', '向社区反映服务问题。', 'complaints-view'],
      ['服务建议', '提交服务或产品改进建议。', 'suggestions-view'],
    ];
    primaryBtn = '<button class="primary" data-ui="services-view">替家人预约</button>';
  }

  workspaceFrame('dashboard', user.name + '，你好', '今天 ' + formatDay(data.today) + ' · ' + roleLabels[user.role],
    '<div id="care-alert"></div>' + extraBanner +
    '<div class="summary-grid">' + cards.map(([label, n, view, state]) => '<button class="summary-card" data-ui="' + view +
      '"' + (state ? ' data-status="' + state + '"' : '') + '><span>' + label + '</span><strong>' + n +
      '</strong><span class="summary-action" aria-hidden="true">›</span></button>').join('') + '</div>' +
    '<div class="dashboard-grid"><section class="panel"><div class="panel-heading"><h2>' +
    (user.role === 'admin' ? '优先待办' : '近期服务') +
    '</h2><button class="text-button" data-ui="orders-view">查看全部</button></div>' +
    queueItems(data.queue, 'dashboard') + '</section><section class="panel"><h2>常用操作</h2>' +
    actions.map(([title, desc, view]) =>
      '<button class="shortcut" data-ui="' + view + '"><strong>' + title + '</strong><span>' + desc +
      '</span></button>').join('') + '</section></div>', primaryBtn);
  refreshAtVisitDeadline([...data.queue, ...(data.visits || [])], dashboard);
}

function servicesView() {
  if (!isResidentRole(user.role)) return;
  ++viewRequest;
  resetContent();
  const cards = catalog.services.map(service => '<button type="button" class="service-card" data-ui="book-service" data-service="' +
    service.id + '" aria-haspopup="dialog" aria-label="' + (service.custom ? '其它，填写自定义服务需求' : '预约' + html(service.name)) + '">' +
    '<strong class="service-card-title">' + html(service.name) + '</strong>' +
    '<span class="service-card-description">' + html(service.description) + '</span>' +
    '<span class="service-card-action">' + (service.custom ? '填写服务需求' : '预约 ' + html(service.name)) + '</span></button>').join('');
  const desc = user.role === 'elder'
    ? '点击卡片直接为自己预约，可提前查看各项目的服务范围。如遇身体急症请点顶部红色「紧急求助」。'
    : '请选择所需服务，并为已获授权的家人提交申请。';
  workspaceFrame('services', user.role === 'elder' ? '我要预约上门服务' : '替家人预约上门服务', desc,
    '<div class="service-search"><label>搜索服务项目<input type="search" id="service-search" ' +
    'placeholder="例如：理发、灯具维修、助餐" autocomplete="off" maxlength="60"></label></div>' +
    '<div class="service-grid">' + cards + '</div><p id="service-empty" class="panel workspace-empty" hidden>没有找到匹配的服务项目。</p>');
  const serviceCards = app.querySelectorAll('.service-card');
  const search = app.querySelector('#service-search');
  search.addEventListener('input', () => {
    const value = search.value.trim().toLocaleLowerCase();
    let visible = false;
    serviceCards.forEach((card, index) => {
      const service = catalog.services[index];
      card.hidden = !((service.name + ' ' + service.description).toLocaleLowerCase().includes(value));
      if (!card.hidden) visible = true;
    });
    app.querySelector('#service-empty').hidden = visible;
  });
}

function chatInitial(name) {
  return html(Array.from(name?.trim() || '人')[0]);
}

function renderInboxRows(data) {
  const list = rootInbox().querySelector('.inbox-results');
  const rows = data.threads;
  const active = document.activeElement?.dataset;
  const oldId = active?.inboxOid, oldThread = active?.threadKey;
  const markup = rows.length ? rows.map(t => {
    const selected = inboxSelection?.oid === t.order_id && inboxSelection?.key === t.thread_key;
    const contact = t.contact_name || t.label;
    return '<button type="button" class="inbox-item" data-ui="select-thread" data-inbox-oid="' + t.order_id +
      '" data-thread-key="' + html(t.thread_key) + '" data-contact="' + html(contact) + '" data-service-name="' + html(t.service_name) +
      '" aria-pressed="' + selected + '">' + '<span class="chat-avatar" aria-hidden="true">' + chatInitial(contact) + '</span>' +
      '<span class="inbox-entry"><span class="inbox-item-head"><strong>' + html(contact) + '</strong>' +
      (t.unread ? '<span class="chat-badge">' + t.unread + ' 条未读</span>' : '') + '</span>' +
      '<span class="inbox-meta">' + code(t.order_id) + ' · ' + html(t.service_name) + '</span>' +
      '<span class="inbox-preview">' + html(t.preview || '暂无消息') + '</span></span></button>';
  }).join('') : '<p class="workspace-empty">没有符合条件的对话。</p>';
  if (list.dataset.rendered !== markup) {
    list.innerHTML = markup;
    list.dataset.rendered = markup;
    if (oldId) [...list.querySelectorAll('button')].find(x => x.dataset.inboxOid === oldId &&
      x.dataset.threadKey === oldThread)?.focus({ preventScroll: true });
  }
  const footer = rootInbox().querySelector('.inbox-pagination');
  footer.classList.toggle('single',data.pages<=1);
  footer.querySelector('span').textContent = '第 ' + inboxPage + ' / ' + data.pages + ' 页 · 共 ' + data.total + ' 个对话';
  footer.querySelector('[data-ui="inbox-prev"]').disabled = inboxPage <= 1;
  footer.querySelector('[data-ui="inbox-next"]').disabled = inboxPage * data.page_size >= data.total;
}

function rootInbox() {
  return app.querySelector('.inbox-layout');
}

function watchChatList(parent, request, load, render) {
  let revision = 0, polling = false;
  const isOpen = () => request === viewRequest && parent.isConnected;
  async function refresh() {
    if (!isOpen()) return;
    const started = ++revision;
    try {
      const data = await load();
      if (isOpen() && started === revision) render(data);
    } catch {}
  }
  const timer = setInterval(async () => {
    if (!isOpen()) { clearInterval(timer); return; }
    if (polling || document.visibilityState !== 'visible') return;
    polling = true;
    await refresh();
    polling = false;
  }, 5000);
  return refresh;
}

function setInboxConversation(selection, onRead) {
  stopOrderChat();
  const pane = rootInbox().querySelector('.inbox-conversation');
  if (!selection) {
    pane.innerHTML = inboxArea === 'inbox' ?
      '<section class="panel inbox-placeholder"><h2>暂无可显示的对话</h2></section>' :
      '<section class="panel inbox-placeholder"><h2>选择一个对话</h2></section>';
    return;
  }
  pane.innerHTML = chatPanel({
    contact: selection.contact, subtitle: code(selection.oid) + ' · ' + selection.service + '（老人、授权家属与服务人员三方协同）',
    orderId: selection.oid, area: inboxArea
  });
  mountChatTools(pane);
  const chat = orderChat.mount(pane.querySelector('.chat-panel'), 'orders/' + selection.oid + '/chat', {
    api, escape: html, openFirst: true, initialThread: selection.key, headingLabel: selection.contact, readOnOpen: true, onRead
  });
  stopOrderChat = chat.stop;
  return chat.readCurrent;
}

async function inboxView(orderId, key) {
  const support = inboxArea === 'support';
  const path = support ? 'support/orders' : 'inbox';
  if (orderId) {
    inboxFilters = { keyword: code(orderId), order_id: orderId };
    inboxPage = 1;
    inboxSelection = null;
  }
  const request = ++viewRequest;
  const data = await queryPage(path, inboxFilters, inboxPage);
  if (request !== viewRequest) return;
  resetContent();
  if (orderId || !inboxSelection) {
    const first = key ? data.threads.find(t => t.thread_key === key) : data.threads[0];
    if (first) inboxSelection = {
      oid: first.order_id, key: first.thread_key,
      contact: first.contact_name || first.label, service: first.service_name
    };
    else if (orderId) toast('当前服务单的对话暂不可用。');
  }
  workspaceFrame(inboxArea, support ? supportLabel() : '沟通中心', support ? '' : '服务人员接单后，老人本人、授权家属与服务人员可在此三方沟通。',
    (support ? supportTabs('orders') : supportTabs('visit')) + '<div class="inbox-layout visit-inbox"><section class="panel inbox-sidebar"><form id="inbox-filter">' +
    '<label>查找对话<input name="keyword" maxlength="60" placeholder="搜索单号、服务或人员" value="' + html(inboxFilters.keyword || '') +
    '"></label><div class="inbox-filters"><label class="checkbox"><input type="checkbox" name="unread" value="1"' +
    (inboxFilters.unread ? ' checked' : '') + '>只看未读</label><button class="quiet">查找</button></div>' +
    '<p class="error" hidden role="alert"></p></form><div class="inbox-results"></div>' +
    '<div class="inbox-pagination"><button class="quiet" data-ui="inbox-prev" aria-label="上一页对话">‹</button><span></span>' +
    '<button class="quiet" data-ui="inbox-next" aria-label="下一页对话">›</button></div></section>' +
    '<div class="inbox-conversation"></div></div>',
    inboxOrderReturn ? '<button class="quiet" data-ui="return-contact-order">← 返回服务单详情</button>' : '');
  renderInboxRows(data);
  const parent = rootInbox();
  const refreshRows = watchChatList(parent, request, () => queryPage(path, inboxFilters, inboxPage), renderInboxRows);
  let readCurrent = setInboxConversation(inboxSelection, refreshRows);
  const results = parent.querySelector('.inbox-results');
  results.addEventListener('click', event => {
    const button = event.target.closest('[data-ui="select-thread"]');
    if (!button) return;
    const { inboxOid, threadKey, contact, serviceName } = button.dataset;
    const oid = Number(inboxOid);
    if (inboxSelection?.oid === oid && inboxSelection.key === threadKey) {
      readCurrent?.();
      return;
    }
    inboxSelection = { oid, key: threadKey, contact, service: serviceName };
    for (const entry of results.querySelectorAll('.inbox-item')) entry.setAttribute('aria-pressed', entry === button);
    readCurrent = setInboxConversation(inboxSelection, refreshRows);
  });
}

function supportTabs(active) {
  if (isResidentRole(user.role)) {
    const choices = [['visit', '联系服务人员'], ['general', '咨询管理员'], ['orders', '服务单沟通']];
    return '<div class="contact-mode"><label>沟通方式<select id="resident-contact-mode">' +
      choices.map(([key, title]) => '<option value="' + key + '"' + (key === active ? ' selected' : '') + '>' +
        title + '</option>').join('') + '</select></label></div>';
  }
  return '<nav class="profile-tabs" aria-label="社区联系导航">' +
    (user.role === 'worker' ? '<button class="quiet" data-ui="inbox-view"' +
      (active === 'visit' ? ' aria-current="page"' : '') + '>服务对话</button>' : '') +
    '<button class="quiet" data-ui="support-view"' + (active === 'general' ? ' aria-current="page"' : '') + '>在线咨询</button>' +
    '<button class="quiet" data-ui="support-orders"' + (active === 'orders' ? ' aria-current="page"' : '') + '>服务单沟通</button>' +
    '<button class="quiet" data-ui="team-view"' + (active === 'team' ? ' aria-current="page"' : '') + '>派单工作群</button></nav>';
}

const supportRoleNames = { elder: '老人', family: '家属', worker: '服务人员' };

async function supportView() {
  const request = ++viewRequest;
  const admin = user.role === 'admin';
  const path = admin ? 'support/accounts?include_all=1' : 'support/accounts';
  let accounts = await api(path);
  if (request !== viewRequest) return;
  resetContent();
  const roleTabs = admin ? '<div class="support-role-tabs" role="group" aria-label="在线咨询对象">' +
    Object.entries(supportRoleNames).map(([key, name]) => '<button class="quiet" type="button" data-support-role="' +
      key + '" aria-pressed="' + (key === 'elder') + '">联系' + name + '</button>').join('') + '</div>' : '';
  workspaceFrame('support', supportLabel(), '', supportTabs('general') + roleTabs +
    '<div class="inbox-layout visit-inbox support-inbox"><section class="panel inbox-sidebar">' +
    (admin ? '<label for="support-search">查找联系人</label><input id="support-search" type="search" maxlength="60" placeholder="输入联系人姓名">' :
      (isResidentRole(user.role) ? '<h2>咨询管理员</h2>' : '<h2>在线咨询</h2>')) + '<div class="inbox-results"></div>' +
    (admin ? '<nav class="inbox-pagination" aria-label="咨询联系人分页"><button class="quiet" type="button" data-contact-page="-1" aria-label="上一页联系人">‹</button>' +
      '<span aria-live="polite"></span><button class="quiet" type="button" data-contact-page="1" aria-label="下一页联系人">›</button></nav>' : '') +
    '</section><div class="inbox-conversation support-conversation"></div></div>');
  const parent = rootInbox(), tabs = app.querySelector('.support-role-tabs');
  const pane = parent.querySelector('.support-conversation'), list = parent.querySelector('.inbox-results');
  const search = parent.querySelector('#support-search'), pager = parent.querySelector('.inbox-pagination');
  let role = 'elder', page = 1, readCurrent;
  function clearContact() {
    stopOrderChat();
    delete pane.dataset.accountId;
    readCurrent = undefined;
    pane.innerHTML = '<section class="panel inbox-placeholder"><h2>' +
      (admin ? '请选择要联系的' + supportRoleNames[role] : '暂无可显示的咨询') + '</h2></section>';
  }
  function render(clearHidden = false) {
    const keyword = search?.value.trim().toLocaleLowerCase() || '';
    const matches = accounts.filter(item => (!admin || item.role === role) && item.name.toLocaleLowerCase().includes(keyword));
    // Stable sort within the server's latest-first order, bringing unread chats to the front.
    if (admin) matches.sort((a,b) => Number(Boolean(b.unread)) - Number(Boolean(a.unread)));
    const pages = Math.max(1, Math.ceil(matches.length / 10));
    page = Math.max(1,Math.min(page,pages));
    const rows = matches.slice((page-1)*10,page*10);
    if (clearHidden && pane.dataset.accountId && !rows.some(item => String(item.id) === pane.dataset.accountId)) clearContact();
    const markup = rows.map(item =>
      '<button type="button" class="inbox-item" data-ui="support-contact" data-support-id="' + item.id +
      '" aria-pressed="' + (pane.dataset.accountId === String(item.id)) + '">' +
      '<span class="chat-avatar" aria-hidden="true">' + chatInitial(item.name) + '</span><span class="inbox-entry">' +
      '<span class="inbox-item-head"><strong>' + html(item.name) + (isResidentRole(user.role) && item.role_label ? ' · ' + html(item.role_label) : '') + '</strong>' +
      (item.unread ? '<span class="chat-badge">' + item.unread + ' 条未读</span>' : '') + '</span>' +
      '<span class="inbox-preview">' + html(item.preview || '暂无消息') + '</span></span></button>').join('') ||
      '<p class="workspace-empty">' + (admin ? (keyword ? '没有找到匹配的' : '暂无可联系的') + supportRoleNames[role] + '。' : '暂无在线咨询。') + '</p>';
    if (list.dataset.rendered !== markup) {
      const focused = document.activeElement?.dataset.supportId;
      list.innerHTML = markup; list.dataset.rendered = markup;
      if (focused) list.querySelector('[data-support-id="' + focused + '"]')?.focus({preventScroll:true});
    }
    if (pager) {
      pager.classList.toggle('single',pages===1);
      pager.querySelector('span').textContent = '第 ' + page + ' / ' + pages + ' 页 · 共 ' + matches.length + ' 位';
      pager.firstElementChild.disabled = page <= 1;
      pager.lastElementChild.disabled = page >= pages;
    }
  }
  const refreshAccounts = watchChatList(parent, request, () => api(path), items => {
    accounts = items;
    if (pane.dataset.accountId && !accounts.some(item => String(item.id) === pane.dataset.accountId && (!admin || item.role === role))) clearContact();
    render();
  });
  function openContact(item) {
    if (pane.dataset.accountId === String(item.id)) { readCurrent?.(); return; }
    stopOrderChat();
    pane.dataset.accountId = item.id;
    pane.innerHTML = chatPanel({ contact: item.name, subtitle: admin ? '在线咨询 · 联系' + supportRoleNames[role] : user.role==='worker'?'联系社区调度与督导':'社区上门服务咨询' });
    mountChatTools(pane);
    const chat = orderChat.mount(pane.querySelector('.chat-panel'), 'support/' + item.id + '/chat', {
      api, escape: html, openFirst: true, initialThread: 'general', headingLabel: item.name, readOnOpen: true, onRead: refreshAccounts
    });
    stopOrderChat = chat.stop;
    readCurrent = chat.readCurrent;
    render();
  }
  clearContact();
  render();
  // The first visible conversation opens with its read receipt.
  const latest=accounts.find(x=>!admin||x.role===role);
  if(latest)openContact(latest);
  tabs?.addEventListener('click', e => {
    const button = e.target.closest('[data-support-role]');
    if (!button || button.dataset.supportRole === role) return;
    role = button.dataset.supportRole; page = 1; search.value = '';
    for (const tab of tabs.querySelectorAll('button')) tab.setAttribute('aria-pressed', String(tab === button));
    clearContact(); render();
    const first=accounts.find(x=>x.role===role); if(first)openContact(first);
  });
  search?.addEventListener('input', () => { page = 1; render(true); });
  pager?.addEventListener('click', e => {
    const step = e.target.closest('[data-contact-page]:not(:disabled)');
    if (step) { page += Number(step.dataset.contactPage); render(true); }
  });
  list.addEventListener('click', e => {
    const button = e.target.closest('[data-support-id]');
    const item = button && accounts.find(x => String(x.id) === button.dataset.supportId && (!admin || x.role === role));
    if (item) openContact(item);
  });
}

async function dailySchedule() {
  if (isResidentRole(user.role)) return;
  const request = ++viewRequest;
  const params = new URLSearchParams();
  if (scheduleDay) params.set('day', scheduleDay);
  if (scheduleWorker) params.set('worker_id', scheduleWorker);
  const data = await api('schedule?' + params.toString());
  if (request !== viewRequest) return;
  resetContent();
  scheduleDay = data.day;
  const pending = data.orders.filter(o => !o.worker_id);
  const booked = data.orders.filter(o => o.worker_id);
  const hours = Array.from({ length: 10 }, (_, i) => String(8 + i).padStart(2, '0') + ':00');
  const clock = hours.map(hour => {
    const slot = booked.filter(o => o.slot.slice(11) === hour);
    if(hideFree&&!slot.length)return '';
    return '<li class="schedule-slot"><time>' + hour + '</time><div>' +
      (slot.length ? slot.map(o => '<div class="schedule-appointment"><div><strong>' + html(o.service_name) + '</strong><span>' +
        code(o.id) + ' · ' + html(withoutDemoLabel(o.elder_name)) + '（' + html(o.elder_zone || '') + '）· ' + html(o.worker_name) + '</span>' +
        (o.schedule_actor ? '<span class="muted">排班记录：' + html(o.schedule_actor) + '</span>' : '') +
        '</div>' + statusPill(o.status, o.outcome) +
        orderLink(o, 'schedule') + '</div>').join('') : '<span class="muted">暂无安排</span>') + '</div></li>';
  }).join('');
  const description = user.role === 'admin' ? '按预约日期查看片区排班。待审核或待派单的服务可从待安排列表进入智能派单。'
    : '按预约日期查看派给自己的任务和上门安排。';
  const activeField = document.activeElement?.closest('#schedule-form') ? document.activeElement : null;
  workspaceFrame('schedule', '日程排班', description,
    scheduleLinks(data) + '<section class="panel schedule-toolbar"><form id="schedule-form">' +
    '<div class="schedule-nav"><button type="button" class="quiet" data-ui="schedule-prev" aria-label="前一天">‹</button>' +
    '<label>预约日期<input type="date" required name="day" value="' + html(data.day) + '"></label>' +
    '<button type="button" class="quiet" data-ui="schedule-next" aria-label="后一天">›</button></div>' +
    (user.role === 'admin' ? filterSelect('服务人员', 'worker_id', [option('', '全部人员'), ...catalogOptions(catalog.workers)]) : '') +
    '<p class="error" role="alert" hidden></p></form></section>' +
    '<div class="schedule-layout' + (user.role === 'worker' ? ' solo' : '') + '"><section class="panel"><h2>已安排 · ' + booked.length + '</h2><ol class="schedule-clock">' + clock +
    '</ol></section>' + (user.role === 'admin' ? '<section class="panel"><h2>待安排 · ' + pending.length + '</h2>' +
    queueItems(pending, 'schedule', '当日暂无待安排服务。') + '</section>' : '') + '</div>');
  const form = app.querySelector('#schedule-form');
  if (user.role === 'admin') form.elements.worker_id.value = scheduleWorker;
  if (activeField?.name) form.elements[activeField.name]?.focus({preventScroll:true});
  else if (activeField?.dataset.ui) form.querySelector('[data-ui="'+activeField.dataset.ui+'"]')?.focus({preventScroll:true});
  form.addEventListener('change', () => {
    if (!form.elements.day.value || !form.elements.day.validity.valid) return;
    scheduleDay = form.elements.day.value;
    scheduleWorker = form.elements.worker_id?.value || '';
    dailySchedule().catch(err => toast(err.message));
  });
}
