
const attendanceOptions = [['present', '到岗'], ['leave', '请假'], ['absent', '缺勤']];

function teamOrderCard(order, admin, compact = false, origin = 'team') {
  const overdue = order.slot <= new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 16);
  let controls = '';
  if (!order.state || order.state === 'open') {
    if (admin) {
      controls = orderLink({id: order.order_id}, origin, overdue ? '查看并改约' : order.due ? '查看并派单' : '查看服务单');
    } else if (!order.due) {
      controls = '<button type="button" class="primary" data-team-claim="' + order.order_id +
        '" data-dispatch-id="' + order.dispatch_id + '">我来接单</button>';
    }
  }
  const status = {closed: '邀请已关闭', claimed: '已自愿接单', direct: '已人工派单'}[order.state] ||
    (overdue ? '预约已到时，请先改约' : order.due ? '待人工派单' : '等候自愿接单');
  return '<div class="team-order' + (compact ? ' team-order-compact' : '') + '"><div><strong>' +
    code(order.order_id) + ' · ' + html(order.service_name) + '</strong><p class="small-meta">' +
    localSlot(order.slot) + ' · ' + order.duration_hours + ' 小时</p><p class="small-meta">' +
    html(status) + (order.resolved_name ? ' · ' + html(order.resolved_name) : '') +
    (!order.state || order.state === 'open' ? ' · 接单截止 ' + timeStamp(order.deadline_at) : '') +
    '</p></div>' + controls + '</div>';
}

const teamDateParts = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

function teamMessageTime(value, now = new Date()) {
  const parts = date => Object.fromEntries(teamDateParts.formatToParts(date).map(({type, value}) => [type, value]));
  const stamp = parts(new Date(value)), today = parts(now);
  const dayIndex = date => Date.UTC(+date.year, +date.month - 1, +date.day) / 86400000;
  const daysAgo = dayIndex(today) - dayIndex(stamp);
  const date = daysAgo === 0 || daysAgo === 1 ? '今天' : stamp.year !== today.year
    ? stamp.year + '年' + +stamp.month + '月' + +stamp.day + '日'
    : stamp.month !== today.month ? +stamp.month + '月' + +stamp.day + '日' : +stamp.day + '日';
  return {minute: [stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute].join('-'),
          label: date + ' ' + stamp.hour + '：' + stamp.minute};
}

async function teamView() {
  if (!['admin', 'worker'].includes(user.role)) return;
  const request = ++viewRequest;
  const admin = user.role === 'admin';
  let limit = 30;
  const initial = await api('team/chat');
  if (request !== viewRequest) return;
  resetContent();
  workspaceFrame('support', '沟通中心', '', supportTabs('team') +
    '<div id="team-room" class="team-room"><aside class="panel team-members"><h2>群成员 <span data-team-count></span></h2>' +
    '<ul data-team-members></ul></aside><div class="team-channel"><section class="panel"><h2>派单工作群</h2>' +
    (admin ? '<form id="team-publish-form" class="team-publish"><label>选择待派服务单<select name="order_id" required></select></label>' +
      '<button type="submit" class="primary">发布到工作群</button></form>' : '') +
    '<section data-team-queue></section></section>' +
    '<section class="panel"><div class="panel-heading"><h2>群聊消息</h2><button type="button" class="quiet" data-team-more hidden>更早的消息</button></div>' +
    '<div class="team-messages" aria-label="派单工作群消息" tabindex="0"></div>' +
    '<form id="team-message-form"><label>消息<textarea name="body" rows="2" maxlength="1000" required></textarea></label>' +
    '<div class="form-actions"><button class="primary" type="submit">发送</button></div></form></section></div></div>');
  const room = app.querySelector('#team-room');
  const messages = room.querySelector('.team-messages');
  const more = room.querySelector('[data-team-more]');
  const orderSelect = room.querySelector('[name="order_id"]');
  const queue = room.querySelector('[data-team-queue]');
  let loadingOlder = false;
  let sequence = 0;
  let readThrough = 0;

  async function acknowledge(data) {
    if (admin || document.hidden || request !== viewRequest || !room.isConnected) return;
    const through = Math.max(0, ...data.queue.map(order => order.dispatch_id));
    if (through <= readThrough) return;
    readThrough = through;
    try {
      await api('team/read', {through});
      updateBadges();
    } catch {
      if (readThrough === through) readThrough = 0;
    }
  }

  function render(data) {
    room.querySelector('[data-team-count]').textContent = data.participants;
    room.querySelector('[data-team-members]').innerHTML = data.members.map(member => {
      const name = withoutDemoLabel(member.name);
      return '<li><span class="chat-avatar" aria-hidden="true">' + chatInitial(name) + '</span><span><strong>' +
        html(name) + '</strong><small>' + (member.role === 'admin' ? '管理员' : '服务人员') + '</small></span></li>';
    }).join('');
    if (orderSelect) {
      const selected = orderSelect.value;
      const choices = option('', data.available.length ? '请选择待派服务单' : '暂无可发布服务单') +
        data.available.map(order => option(order.id, code(order.id) + ' · ' + order.service_name + ' · ' + order.slot.replace('T', ' '))).join('');
      if (orderSelect.dataset.choices !== choices) {
        orderSelect.dataset.choices = choices;
        orderSelect.innerHTML = choices;
        orderSelect.value = data.available.some(order => String(order.id) === selected) ? selected : '';
        orderSelect.form.querySelector('button').disabled = !data.available.length;
      }
    }
    const queueHtml = '<h3>' + (admin ? '接单与人工派单队列' : '待自愿接单') + '</h3>' +
      (data.queue.length ? data.queue.map(order => teamOrderCard(order, admin, true)).join('') : '<p class="muted">暂无待接服务单。</p>');
    if (queue.dataset.rendered !== queueHtml) {
      queue.innerHTML = queueHtml;
      queue.dataset.rendered = queueHtml;
    }
    more.hidden = !data.more || limit >= 300;
    let previousMinute = '';
    const now = new Date();
    const thread = data.messages.map(message => {
      const time = teamMessageTime(message.created_at, now);
      const divider = time.minute !== previousMinute
        ? '<time class="team-time" datetime="' + html(message.created_at) + '">' + html(time.label) + '</time>' : '';
      previousMinute = time.minute;
      const name = withoutDemoLabel(message.sender_name);
      return divider + '<article class="team-message' + (message.sender_id === user.id ? ' mine' : '') + '">' +
        '<span class="chat-avatar" aria-hidden="true">' + chatInitial(name) + '</span><div class="team-bubble">' +
        '<header>' + html(name) + '</header><p class="pre-wrap">' + html(message.body) + '</p>' +
        (message.dispatch_id ? teamOrderCard(message, admin) : '') + '</div></article>';
    }).join('') ||
      '<p class="muted">暂无群聊消息。</p>';
    if (messages.dataset.rendered !== thread) {
      const height = messages.scrollHeight;
      const nearEnd = height - messages.scrollTop - messages.clientHeight < 45;
      messages.innerHTML = thread;
      messages.dataset.rendered = thread;
      if (loadingOlder) messages.scrollTop += messages.scrollHeight - height;
      else if (nearEnd) messages.scrollTop = messages.scrollHeight;
    }
  }
  async function refresh() {
    const version = ++sequence;
    const data = await api('team/chat?limit=' + limit);
    if (request === viewRequest && room.isConnected && sequence === version) {
      render(data);
      await acknowledge(data);
    }
  }

  render(initial);
  acknowledge(initial);
  const timer = setInterval(() => {
    if (!room.isConnected || request !== viewRequest) return clearInterval(timer);
    if (!document.hidden) refresh().catch(() => {});
  }, 5000);

  room.addEventListener('submit', async event => {
    event.preventDefault();
    event.stopPropagation();
    const form = event.target;
    const button = form.querySelector('button[type="submit"]');
    if (button.disabled) return;
    button.disabled = true;
    try {
      if (form.id === 'team-publish-form') {
        await api('team/share', {order_id: Number(form.elements.order_id.value)});
        toast('服务单已发布到派单工作群。');
      } else {
        await api('team/chat', {body: form.elements.body.value});
      }
      form.reset();
      await refresh();
    } catch (err) {
      toast(err.message);
    } finally {
      button.disabled = form.id === 'team-publish-form' && form.elements.order_id.options.length <= 1;
    }
  });
  room.addEventListener('click', async event => {
    const button = event.target.closest('[data-team-claim],[data-team-more]');
    if (!button || button.disabled) return;
    button.disabled = true;
    try {
      if (button.hasAttribute('data-team-more')) {
        loadingOlder = true;
        limit = Math.min(300, limit + 30);
      } else {
        await api('team/claim', {order_id: Number(button.dataset.teamClaim), dispatch_id: Number(button.dataset.dispatchId)});
        toast('接单成功，可在「我的任务」查看。');
      }
      await refresh();
    } catch (err) {
      toast(err.message);
      await refresh().catch(() => {});
    } finally {
      loadingOlder = false;
      button.disabled = false;
    }
  });
}

async function manualDispatchView() {
  if (user.role !== 'admin') return;
  const request = ++viewRequest;
  const load = () => api('team/manual-queue');
  const data = await load();
  if (request !== viewRequest) return;
  resetContent();
  workspaceFrame('support', '人工派单队列', '工单按预约时间从近到远排列。预约时间已过的工单需先改约。',
    '<section class="panel" id="manual-queue" aria-label="超时无人接单的工单"></section>',
    '<button type="button" class="quiet" data-ui="team-view">返回派单工作群</button>');
  const panel = app.querySelector('#manual-queue');
  const render = items => {
    const markup = items.orders.length ? items.orders.map(order => teamOrderCard(order, true, true, 'manual-dispatch')).join('') :
      '<p class="muted">暂无需要人工派单的工单。</p>';
    if (panel.dataset.rendered !== markup) {
      panel.innerHTML = markup;
      panel.dataset.rendered = markup;
    }
  };
  render(data);
  watchChatList(panel, request, load, render);
}

async function attendanceView(day = todayBJ()) {
  if (user.role !== 'admin') return;
  const request = ++viewRequest;
  const data = await api('admin/attendance?' + new URLSearchParams({day}));
  if (request !== viewRequest) return;
  resetContent();
  workspaceFrame('attendance', '人员考勤', '查看并登记服务人员每天的到岗、请假和缺勤记录。',
    '<section class="panel" id="attendance-panel"><label class="attendance-date">考勤日期<input type="date" value="' +
    html(data.day) + '" required></label><ul class="attendance-list">' + data.workers.map(worker =>
      '<li><form data-attendance-worker="' + worker.id + '"><div><strong>' + html(worker.name) +
      '</strong><p class="muted small-meta" data-attendance-signature>' + attendanceSignature(worker) + '</p></div>' +
      '<select name="status" required aria-label="' + html(worker.name) + '的考勤状态">' +
      [['', '未登记'], ...attendanceOptions].map(([value, label]) =>
        '<option value="' + value + '"' + (value === (worker.status || '') ? ' selected' : '') + '>' + label + '</option>').join('') +
      '</select><button type="submit" class="quiet">保存</button></form></li>').join('') +
    '</ul></section>');
  const panel = app.querySelector('#attendance-panel');
  panel.querySelector('input').onchange = event => {
    if (event.target.validity.valid) attendanceView(event.target.value).catch(err => toast(err.message));
  };
  panel.addEventListener('submit', async event => {
    event.preventDefault();
    event.stopPropagation();
    const form = event.target;
    const submit = form.querySelector('button');
    const workerId = Number(form.dataset.attendanceWorker);
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      const result = await api('admin/attendance', {day: data.day, worker_id: workerId, status: form.elements.status.value});
      const row = result.workers.find(worker => worker.id === workerId);
      form.querySelector('[data-attendance-signature]').innerHTML = attendanceSignature(row);
      toast('考勤已保存。');
    } catch (err) {
      toast(err.message);
    } finally {
      submit.disabled = false;
    }
  });
}

function attendanceSignature(worker) {
  const label = attendanceOptions.find(([key]) => key === worker.status)?.[1];
  if (!worker.actor_name) return '尚未登记';
  const conflict = worker.status !== 'present' && worker.active_orders
    ? ' · ' + worker.active_orders + ' 单仍在办理，请检查排班' : '';
  return html(label) + ' · ' + html(worker.actor_name) + ' · ' + timeStamp(worker.updated_at) + conflict;
}

function activityRows(entries, allowOrderLinks = false) {
  return entries.length ? '<ul class="admin-activity-list">' + entries.map(item =>
    '<li><div><strong>' + html(item.kind) + '</strong><p class="muted small-meta">' +
    html(item.actor_name) + ' · ' + timeStamp(item.created_at) +
    (item.detail ? ' · ' + html(item.detail) : '') + '</p></div>' +
    (item.is_order && allowOrderLinks ? orderLink({id: item.subject}, 'activity', code(item.subject)) :
      item.subject ? '<span class="muted">' + html(item.is_order ? code(item.subject) :
        /^[0-9]+$/.test(item.subject) ? '记录 #' + item.subject : item.subject) + '</span>' : '') +
    '</li>').join('') + '</ul>' : '<p class="muted">暂无办理记录。</p>';
}

function adminActivityPreview(data) {
  return '<section class="panel"><div class="panel-heading"><h2>我的办理记录</h2>' +
    '<button type="button" class="profile-more-link" data-ui="activity-view">查看更多</button></div>' +
    activityRows(data.entries.slice(0, 5)) + '</section>';
}

async function adminActivityView(page = 1, intake = false) {
  if (user.role !== 'admin') return;
  const request = ++viewRequest;
  const data = await queryPage(intake ? 'admin/intake-activity' : 'admin/activity', {}, page);
  if (request !== viewRequest) return;
  resetContent();
  workspaceFrame(intake ? 'proxy' : 'profile', intake ? '建档与核验记录' : '我的办理记录', '', '<section class="panel" id="admin-activity">' +
    activityRows(data.entries, true) + '<div class="pager"><span>第 ' + data.page + ' / ' + data.pages +
    ' 页 · 共 ' + data.total + ' 条</span><button type="button" class="quiet" data-activity-page="' + (page - 1) +
    '"' + (page <= 1 ? ' disabled' : '') + '>上一页</button><button type="button" class="quiet" data-activity-page="' +
    (page + 1) + '"' + (page >= data.pages ? ' disabled' : '') + '>下一页</button></div></section>',
    intake ? '<button type="button" class="quiet" data-ui="proxy-view">返回代录与核验</button>' :
      '<button type="button" class="quiet" data-ui="profile-view">返回个人中心</button>');
  app.querySelector('#admin-activity').onclick = event => {
    const button = event.target.closest('[data-activity-page]');
    if (button) adminActivityView(Number(button.dataset.activityPage), intake).catch(err => toast(err.message));
  };
}
