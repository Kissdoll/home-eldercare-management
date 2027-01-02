// Four-role desktop enhancements. All state-changing checks are repeated by the API.
const workerStates = { assigned: '待接单', accepted: '待上门', submitted: '服务中', closed: '已完成' };
let fromProfile = false,
  hideFree = false,
  complaintStatus = '',
  badgeSeq = 0;
const profileBack = () =>
  fromProfile ? '<button class="quiet" data-ui="profile-view">← 返回个人中心</button>' : '';
const formatPhone = (v) => v?.replace(/^(1\d{2})(\d{4})(\d{4})$/, '$1-$2-$3') || '';
const scopeList = (v) =>
  '<span class="scope-items">' +
  String(v || '')
    .split(/[;；\n]/)
    .filter(Boolean)
    .map((x) => '<span>' + html(x) + '</span>')
    .join('') +
  '</span>';
const todayBJ = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
const careBtn = (label, key, id = '', style = 'quiet') =>
  '<button type="button" class="' +
  style +
  '" data-care="' +
  key +
  '" data-id="' +
  html(id) +
  '">' +
  html(label) +
  '</button>';
const field = (key, label, type = 'text', extra = '') =>
  '<label>' + html(label) + '<input name="' + key + '" type="' + type + '" ' + extra + '></label>';

async function updateBadges() {
  const nav = app.querySelector('.side-menu');
  if (!nav || !user) return;
  const seq = ++badgeSeq,
    admin = user.role === 'admin';
  try {
    const [w, visit, support, contacts, alerts, replies] = await Promise.all([
      api('workspace'),
      admin ? null : api('inbox?unread=1'),
      api('support/orders?unread=1'),
      api('support/accounts'),
      admin ? api('care/alerts') : [],
      isResidentRole(user.role) ? api('complaints?status=resolved') : null,
    ]);
    if (!nav.isConnected || seq !== badgeSeq) return;
    const add = (name, n) => {
      const btn = nav.querySelector('[data-ui="' + name + '-view"]');
      if (!btn) return;
      btn.querySelector('.nav-count')?.remove();
      if (n > 0) btn.insertAdjacentHTML('beforeend', '<span class="nav-count"' +
        (name === 'team' ? ' aria-label="' + n + ' 张未读待接工单"' : '') + '>' + n + '</span>');
    };
    const groupTab = app.querySelector('.profile-tabs [data-ui="team-view"]');
    if (groupTab) {
      groupTab.querySelector('.nav-count')?.remove();
      if (w.dispatch_unread) groupTab.insertAdjacentHTML('beforeend', '<span class="nav-count">' + w.dispatch_unread + '</span>');
    }
    add('orders', admin ? (w.counts.pending || 0) + (w.counts.approved || 0) : w.counts.assigned);
    add('complaints', admin ? w.open_complaints : replies?.complaints.filter((x) => !x.answer).length);
    add('proxy', w.pending_verify);
    add('inbox', visit?.unread_threads);
    add(
      'support',
      support.unread_threads +
        contacts.reduce((n, c) => n + (c.unread || 0), 0) +
        (visit?.unread_threads || 0) + (w.dispatch_unread || 0),
    );
    for (const group of nav.querySelectorAll('.side-group')) {
      group.querySelector('.side-group-count').textContent =
        [...group.querySelectorAll('.nav-count')].reduce((total, badge) => total + Number(badge.textContent), 0) || '';
    }
    const count = alerts.filter((x) => !x.recent[0].followup).length;
    add('report', count);
    const top = app.querySelector('#care-alert');
    if (top) {
      const markup = (admin && w.dispatch_due ? '<div class="dispatch-alert"><strong>' + w.dispatch_due +
        ' 张工单超时无人接单</strong><button class="primary" data-ui="manual-dispatch-view">进入人工派单队列</button></div>' : '') + (count
        ? '<div class="duplicate-alert">有 ' +
          count +
          ' 位老人需要联系复评。<button class="text-button" data-ui="report-view">查看观察记录</button></div>'
        : '');
      if (top.dataset.rendered !== markup) {
        top.innerHTML = markup;
        top.dataset.rendered = markup;
      }
    }
  } catch (err) {
    console.warn('待办刷新失败', err.message);
  }
}
setInterval(() => {
  if (!document.hidden) updateBadges();
}, 15000);

function roleTip(o) {
  const admin = {
    pending: '核查服务范围、申请来源、重复时段和入户偏好，再决定通过或填写驳回原因。',
    approved: '请核对技能、时段和接待偏好，再安排上门人员。',
    assigned: '跟进接单情况，必要时改派并记录原因。',
    accepted: '请跟进到场核验。无账号老人可通过电话或纸质签收确认。',
    submitted: '核对履约记录与交付清单，跟进未完成事项。',
    closed: '核查结果、满意度与回访记录。',
  };
  const worker = {
    assigned: '请核对片区、时间与所需工具，确认可以按时上门后接单。',
    accepted: o.arrival
      ? '到场已确认，可以开始服务。'
      : '到达门口请主动出示 6 位来访码，等待老人、家属或社区确认。',
    submitted: o.outcome ? '本次结果已提交，请等待住户验收。' : '请逐项核对完成情况，记录服务结果。',
    closed: '本次服务已完成，可核对履约记录。',
  };
  return (user.role === 'admin' ? admin : user.role === 'worker' ? worker : {})[o.status];
}
function visitCarousel(visits) {
  return visits
    .map(
      (o, i) =>
        '<section data-visit-slide ' +
        (i ? 'hidden' : '') +
        '><div class="care-row"><strong>' +
        localSlot(o.slot) +
        ' · ' +
        html(o.service_name) +
        '</strong>' +
        orderLink(o, 'dashboard', '查看并核对到场') +
        (visits.length > 1
          ? careBtn('‹ 上一单', 'slide', (i + visits.length - 1) % visits.length) +
            (i + 1) +
            ' / ' +
            visits.length +
            careBtn('下一单 ›', 'slide', (i + 1) % visits.length)
          : '') +
        '</div>' +
        visitCodeCardHtml(o) +
        '</section>',
    )
    .join('');
}
function arrivalFields() {
  return (
    field(
      'visit_code',
      '核对上门人员出示的 6 位码',
      'text',
      'inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required',
    ) +
    (user.role === 'admin'
      ? '<label>核实方式<select name="method"><option>电话核实</option><option>纸质签收</option></select></label><p class="span">请在处理备注中填写电话核实情况或纸质签收编号（必填）。</p>'
      : '<p class="span">仅在来访人员确已到场、身份核对一致后提交。</p>')
  );
}
function arrivalSummary(o) {
  return (
    (o.quiet_warning && !terminalStatuses.includes(o.status)
      ? '<p class="duplicate-alert">' + html(o.quiet_warning) + '</p>'
      : '') +
    (o.arrival
      ? '<p class="transparency-card">到场确认 · ' +
        html(o.arrival.method) +
        ' · ' +
        html(o.arrival.name) +
        ' · ' +
        timeStamp(o.arrival.checked.replace(' ', 'T') + 'Z') +
        '</p>'
      : o.status === 'accepted' && user.role === 'worker'
        ? '<div class="care-row">' +
          careBtn('刷新核验状态', 'refresh', o.id) +
          careBtn('登记无人应门', 'absent', o.id) +
          '</div>'
        : '')
  );
}
function observationFields() {
  return (
    '<fieldset class="span"><legend>上门观察（仅勾选注意到的变化）</legend><div class="care-row">' +
    ['精神状态变化', '步态行动变化', '居家隐患', '饮食或服药变化']
      .map(
        (x) =>
          '<label class="checkbox-inline"><input type="checkbox" name="flags" value="' +
          x +
          '">' +
          x +
          '</label>',
      )
      .join('') +
    '</div><small>仅供社区跟进，未勾选表示未记录变化。</small></fieldset>'
  );
}
function completedView(o) {
  return isResidentRole(user.role) && o.status === 'closed';
}
function resultHeader(o) {
  return (
    '<div class="transparency-card"><h2>服务结果 · ' +
    html(outcomes[o.outcome] || '已完成') +
    '</h2>' +
    html(o.visit_detail) +
    '</div><div class="care-row"><button class="primary" data-ui="rebook">再次预约</button>' +
    (!o.can_edit_unfulfilled && o.can_reopen ? '<button class="quiet" data-ui="reopen-order">复核重开 / 续办</button>' : '') +
    '</div>' +
    residentReview(o)
  );
}
function preferenceFields(b) {
  return (
    '<div class="span"><strong>入户时间和紧急联系</strong></div>' +
    field('quiet_from', '勿扰开始', 'time', 'value="' + html(b.quiet_from) + '"') +
    field('quiet_to', '勿扰结束', 'time', 'value="' + html(b.quiet_to) + '"') +
    field(
      'emergency',
      '紧急联系人及电话（选填）',
      'text',
      'maxlength="80" value="' + html(b.emergency) + '"',
    ) +
    '<label class="checkbox-inline"><input type="checkbox" name="living_alone" ' +
    (b.living_alone ? 'checked' : '') +
    '>独居，纳入定期关怀</label>'
  );
}
function scheduleLinks(data) {
  return (
    '<div class="care-row">' +
    careBtn('今天', 'day', data.today) +
    data.nearby
      .map((d) =>
        careBtn(
          d.day.slice(5) + '（' + d.n + ' 单）',
          'day',
          d.day,
          d.day === data.day ? 'primary' : 'quiet',
        ),
      )
      .join('') +
    careBtn(hideFree ? '显示空闲时段' : '隐藏空闲时段', 'free') +
    '</div>'
  );
}
function mountSlots(form) {
  const f = form.elements,
    date = f.date,
    hour = f.hour,
    today = todayBJ();
  const area = document.createElement('div');
  area.className = 'span';
  date.min = today;
  date.max = scheduleDateShift(today, 30);
  const pastHours = new Date(Date.now() + 8 * 3600000).getUTCHours() >= 17;
  if (!date.value || date.value < today) date.value = pastHours ? scheduleDateShift(today, 1) : today;
  date.closest('label').firstChild.textContent = '其他日期';
  date.closest('label').before(area);
  area.innerHTML =
    '<strong>服务日期</strong><div class="care-row">' +
    ['今天', '明天', '后天'].map((x, i) => careBtn(x, 'slotdate', scheduleDateShift(today, i))).join('') +
    '</div><div class="slot-body" aria-live="polite"></div>';
  const dates = area.querySelector('.care-row'),
    body = area.querySelector('.slot-body');
  dates.append(date.closest('label'));
  hour.closest('label').hidden = true;
  let seq = 0;
  function selectHour(value) {
    hour.value = value;
    area
      .querySelectorAll('[data-time]')
      .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.time === value)));
  }
  async function render() {
    const token = ++seq;
    for (const b of dates.querySelectorAll('button'))
      b.setAttribute('aria-pressed', String(b.dataset.id === date.value));
    if (!date.value || !date.validity.valid) {
      body.textContent = '请选择未来 30 天内的日期。';
      return;
    }
    body.textContent = '正在查询可用时段…';
    const submit = form.querySelector('button.primary');
    submit.disabled = true;
    try {
      const res = await api(
        'care/availability?' +
          new URLSearchParams({ day: date.value, elder: f.elder_id.value, service: f.service_id.value }),
      );
      if (token !== seq || !area.isConnected) return;
      const now = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 16);
      const hours = Array.from(hour.options, (o) => o.value);
      const group = (label, times) =>
        '<strong>' +
        label +
        '</strong><div class="slot-grid">' +
        times
          .map((t) => {
            const past = date.value + 'T' + t <= now;
            const cause = res.occupied.includes(t)
              ? '已有预约'
              : res.full.includes(t)
                ? '已约满'
                : '';
            const warn = res.warnings[t];
            return (
              '<button type="button" class="quiet ' +
              (warn ? 'warn' : '') +
              '" data-time="' +
              t +
              '" ' +
              (past || cause ? 'disabled' : '') +
              '>' +
              t +
              (past ? '' : '<small>' + (cause || (warn ? '勿扰提醒' : '可选')) + '</small>') +
              '</button>'
            );
          })
          .join('') +
        '</div>';
      body.innerHTML =
        group('上午', hours.slice(0, 4)) +
        group('下午', hours.slice(4)) +
        '<p class="warn-text"></p>';
      const available = [...body.querySelectorAll('button:enabled')].map((b) => b.dataset.time);
      const choose = (t) => {
        selectHour(t);
        body.querySelector('p.warn-text').textContent =
          res.warnings[t] ||
          (!available.length
            ? '当天暂无可用时段，请选择其他日期。'
            : res.occupied.length
              ? '当天还有其他预约，请核对时间。'
              : '');
      };
      choose(
        available.includes(hour.value)
          ? hour.value
          : available.find((x) => !res.warnings[x]) || available[0] || '',
      );
      submit.disabled = !available.length;
      body.onclick = (e) => {
        const b = e.target.closest('button:enabled');
        if (b) {
          choose(b.dataset.time);
          hour.dispatchEvent(new Event('input', { bubbles: true }));
          hour.dispatchEvent(new Event('change'));
        }
      };
    } catch (err) {
      if (token === seq) body.textContent = err.message;
    }
  }
  dates.onclick = (e) => {
    const b = e.target.closest('[data-care=slotdate]');
    if (b) {
      date.value = b.dataset.id;
      date.dispatchEvent(new Event('change'));
      date.dispatchEvent(new Event('input', { bubbles: true }));
    }
  };
  for (const x of [date, f.service_id, f.elder_id]) x.addEventListener('change', render);
  render();
}
function complaintFilter() {
  return (
    '<label class="care-row">筛选投诉<select aria-label="筛选投诉">' +
    [
      ['', '全部状态'],
      ['open', '待受理'],
      ['investigating', '核查中'],
      ['due', '即将逾期及超期'],
      ['resolved', catalog.complaint_status.resolved],
    ]
      .map(([k, v]) => option(k, v))
      .join('') +
    '</select></label>'
  );
}
function complaintExtra(c, admin) {
  if (c.status !== 'resolved')
    return (
      (c.answer ? '<p class="error">反映人要求再次回访</p>' : '') +
      (c.remaining != null && c.remaining <= 1
        ? '<strong class="error">' +
          (c.remaining < 0 ? '已逾期 ' + -c.remaining + ' 天' : c.remaining === 0 ? '今天到期' : '明天到期') +
          '</strong>'
        : '')
    );
  if (c.answer) return '<p>结果反馈 · ' + html(c.answer) + '</p>';
  return admin
    ? '<p>等待反映人确认</p>'
    : '<div class="care-row">您对处理结果是否满意？' +
        careBtn('满意', 'reply', c.id) +
        careBtn('需要再次回访', 'reply', c.id) +
        '</div>';
}
function planCalendar(p) {
  if (p.status !== 'active') return '';
  let out = '';
  for (let i = 0; i <= 14; i++) {
    const day = scheduleDateShift(todayBJ(), i),
      slot = day + 'T' + p.hour;
    if (
      day < p.start_date ||
      day > p.end_date ||
      !p.weekdays.split(',').includes(String(new Date(day).getUTCDay() || 7))
    )
      continue;
    const actual = p.changes[slot] ?? slot,
      oid = p.generated[actual];
    out +=
      '<div class="care-row"><b>' +
      day.slice(5) +
      ' ' +
      p.hour +
      '</b>' +
      (actual === slot ? '' : actual ? '改至 ' + localSlot(actual) : '已请假') +
      (oid ? orderLink({ id: oid }, 'plans', code(oid)) : careBtn('调整', 'change', p.id + '|' + slot)) +
      '</div>';
  }
  return out || '<p class="muted">暂无排期</p>';
}
function mountChatTools(pane) {
  const form = pane.querySelector('.chat-form');
  const phrases = {
    worker: ['我已在楼下', '请核对来访码'],
    admin: ['已收到，正在协调', '请确认服务时间'],
    elder: ['今天不便，想改期', '请到门口后联系我'],
    family: ['请上门前联系我', '想确认服务时间'],
  }[user.role];
  form.prepend(
    Object.assign(document.createElement('div'), {
      className: 'care-row',
      innerHTML: phrases.map((t) => careBtn(t, 'phrase')).join(''),
    }),
  );
}
function editor(button, title, fields, confirm, save) {
  const form = openProfileDialog(button, { title, fields, formId: 'care-edit', confirm });
  form.onsubmit = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    const submit = form.querySelector('.primary');
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      await save(Object.fromEntries(new FormData(form)));
      form.closest('dialog')?.close();
    } catch (err) {
      showError(form, err.message);
    } finally {
      submit.disabled = false;
    }
  };
  return form;
}
function receiptPrint() {
  const o = current,
    receipt = document.createElement('section');
  receipt.className = 'receipt-print';
  receipt.innerHTML =
    '<h1>长青社区 · 服务受理回执</h1><p>' +
    code(o.id) +
    ' · ' +
    html(o.source_channel_label) +
    '</p><hr>' +
    '<p>服务对象　' +
    html(elderDisplayName(o)) +
    '</p><p>服务项目　' +
    html(o.service_name) +
    '</p><p>服务时间　' +
    localSlot(o.slot) +
    '</p><p>服务时长　' +
    o.duration_hours + ' 小时' +
    '</p><p>办理状态　' +
    html(o.outcome === 'failed' ? '未履约' : catalog.status[o.status]) +
    '</p><hr><p>经办人　' +
    html(user.name) +
    '　　　签收人　____________</p>';
  document.body.append(receipt);
  try {
    window.print();
  } finally {
    receipt.remove();
  }
}
async function careClick(b) {
  const id = b.dataset.id;
  switch (b.dataset.care) {
    case 'print':
      receiptPrint();
      break;
    case 'day':
      scheduleDay = id;
      await dailySchedule();
      break;
    case 'free':
      hideFree = !hideFree;
      await dailySchedule();
      break;
    case 'slide':
      app.querySelectorAll('[data-visit-slide]').forEach((el, i) => (el.hidden = i !== Number(id)));
      break;
    case 'refresh':
      current = await api('orders/' + id);
      detail();
      break;
    case 'absent':
      editor(
        b,
        '登记无人应门',
        '<p>请先尝试联系老人、家属和社区。将登记为未履约。</p>' +
          field('note', '联系经过', 'text', 'required maxlength="240"'),
        '登记未履约',
        async (fields) => {
          current = await api('orders/' + id + '/visit', { ...fields, outcome: 'failed' });
          detail();
        },
      );
      break;
    case 'quick':
      editor(
        b,
        '快速建档并代录',
        field('full_name', '姓名', 'text', 'required maxlength="40"') +
          field('nickname', '称呼（选填）') +
          field('phone', '电话', 'tel', 'required') +
          field('zone', '所在片区', 'text', 'required') +
          field('address', '服务地址', 'text', 'required') +
          field('emergency', '紧急联系人及电话（选填）') +
          '<label class="checkbox-inline"><input type="checkbox" name="alone">独居，纳入定期关怀</label>',
        '建档并带入申请',
        async (fields) => {
          const saved = await api('care/quick', fields),
            select = app.querySelector('#proxy-order-form [name=elder_id]');
          select.add(new Option(saved.name + '（' + fields.zone + ' · 无账号）', saved.id, true, true));
          select.value = saved.id;
          select.dispatchEvent(new Event('change'));
          catalog = await api('catalog');
          toast('已建档，请核对服务项目与时间。');
        },
      );
      break;
    case 'audit': {
      const records = await api('care/audit');
      openV2Dialog(
        '安全卡查看记录',
        records
          .map(
            (r) =>
              '<p>' +
              timeStamp(r.seen.replace(' ', 'T') + 'Z') +
              ' · ' +
              html(r.name) +
              '（' +
              roleLabels[r.role] +
              '） · ' +
              html(r.elder) +
              ' · ' +
              (r.order_id ? code(r.order_id) : '家人档案') +
              '</p>',
          )
          .join('') || '暂无访问记录。',
        b,
      );
      break;
    }
    case 'reply':
      await api('care/reply', { id: Number(id), answer: b.textContent });
      b.closest('.care-row').textContent = '已反馈 · ' + b.textContent;
      updateBadges();
      break;
    case 'change': {
      const [pid, slot] = id.split('|');
      const form = editor(
        b,
        '调整 ' + localSlot(slot),
        '<label>本次安排<select name="mode"><option>请假跳过</option><option>临时改期</option><option>恢复原安排</option></select></label><div hidden>' +
          field('day', '新日期', 'date', 'value="' + slot.slice(0, 10) + '"') +
          '<label>新时段<select name="hour">' +
          Array.from(
            { length: 10 },
            (_, i) => '<option>' + String(i + 8).padStart(2, '0') + ':00</option>',
          ).join('') +
          '</select></label></div>',
        '保存本次安排',
        async (fields) => {
          await api('care/change', {
            id: Number(pid),
            original: slot,
            replacement:
              fields.mode === '请假跳过'
                ? ''
                : fields.mode === '恢复原安排'
                  ? slot
                  : fields.day + 'T' + fields.hour,
          });
          await recurringPlansView(pid);
        },
      );
      form.elements.mode.onchange = () =>
        (form.elements.day.closest('div').hidden = form.elements.mode.value !== '临时改期');
      break;
    }
    case 'phrase': {
      const t = b.closest('form').elements.body;
      t.value = b.textContent;
      t.dispatchEvent(new Event('input', { bubbles: true }));
      t.focus();
      break;
    }
    case 'follow':
    case 'call':
      editor(
        b,
        b.dataset.care === 'call' ? '登记主动关怀' : '登记复评跟进',
        field('note', '联系情况及后续安排', 'text', 'required maxlength="240"'),
        '保存',
        async (f) => {
          await api('care/' + b.dataset.care, { id: Number(id), note: f.note });
          await reportView(app.querySelector('#care-month').value);
        },
      );
      break;
  }
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-care]');
  if (b) careClick(b).catch((err) => toast(err.message));
});
function exportRows(filename, rows) {
  const lines = rows
    .map((row) =>
      row
        .map((v) => {
          const s = String(v ?? '').replaceAll('"', '""');
          return '"' + (/^[=+@\-\t\r]/.test(s) ? "'" : '') + s + '"';
        })
        .join(','),
    )
    .join('\r\n');
  const a = document.createElement('a');
  a.download = filename + '.csv';
  a.href = URL.createObjectURL(new Blob(['\ufeff', lines], { type: 'text/csv;charset=utf-8' }));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function careTable(columns, rows) {
  return (
    '<div class="scroll"><table><thead><tr>' +
    columns.map((v) => '<th>' + html(v) + '</th>').join('') +
    '</tr></thead><tbody>' +
    rows.map((row) => '<tr>' + row.map((v) => '<td>' + html(v) + '</td>').join('') + '</tr>').join('') +
    '</tbody></table></div>'
  );
}
function statBars(title, items) {
  const counts = new Map();
  for (const item of items) counts.set(item, (counts.get(item) || 0) + 1);
  return (
    '<section class="panel"><h2>' +
    title +
    '</h2>' +
    ([...counts]
      .sort((a, b) => b[1] - a[1])
      .map(
        ([name, n]) =>
          '<div>' +
          html(name) +
          ' · ' +
          n +
          ' 单<meter min="0" max="' +
          items.length +
          '" value="' +
          n +
          '"></meter></div>',
      )
      .join('') || '本月暂无记录') +
    '</section>'
  );
}
const ratio = (n, total) => (total ? (((n || 0) * 100) / total).toFixed(1) + '%' : '—');
function qualityReportLink(chart) {
  return '<button type="button" class="quiet" data-ui="report-view" data-quality="' + chart + '">查看社区运营图表</button>';
}

function qualityChart(key, title, labels, counts) {
  const rows = labels.map(([value, label]) => [label, counts[value] || 0]);
  const max = Math.max(1, ...rows.map(([, count]) => count));
  return '<section class="panel quality-chart" id="quality-' + key + '" tabindex="-1"><h3>' + title + '</h3>' +
    (rows.some(([, count]) => count) ? '' : '<p class="muted">本月暂无记录。</p>') +
    '<ul>' + rows.map(([label, count]) => '<li><span>' + html(label) + '</span>' +
      '<meter aria-hidden="true" min="0" max="' + max + '" value="' + count + '"></meter><strong>' + count + '</strong></li>').join('') +
    '</ul></section>';
}

function qualityCharts(quality) {
  const categories = ['产品建议', '服务建议', '其他建议'];
  return '<section class="quality-overview"><h2>服务质量</h2><p class="muted">按提交月份统计，投诉以当前办理状态展示。</p>' +
    '<div class="quality-grid">' +
    qualityChart('ratings', '服务反馈评分', [5, 4, 3, 2, 1].map(rating => [rating, rating + ' 分']), quality.ratings) +
    qualityChart('complaints', '投诉办理状态', Object.entries(catalog.complaint_status), quality.complaints) +
    qualityChart('suggestions', '服务建议类别', categories.map(category => [category, category]), quality.suggestions) +
    '</div></section>';
}

async function reportView(month = todayBJ().slice(0, 7), chart = '') {
  if (user.role !== 'admin') return;
  const ticket = ++viewRequest;
  const [data, alerts, quality] = await Promise.all([
    api('care/report?month=' + month), api('care/alerts'), api('service-quality?month=' + month),
  ]);
  if (ticket !== viewRequest) return;
  resetContent();
  const { bills } = data,
    closed = bills.filter((x) => x.final),
    open = bills.filter((x) => !terminalStatuses.includes(x.status));
  const trendHead = ['月份', '申请数', '退单率', '改派率', '当前超时率'];
  const trend =
    data.trend?.map((x) => [x.m, x.n, ratio(x.declined, x.n), ratio(x.changed, x.n), ratio(x.late, x.n)]) ||
    [];
  const coverage = ratio(closed.filter((x) => x.source === 'phone_followup').length, closed.length);
  const reminders = alerts
    .map((a) => {
      const item = a.recent[0];
      return (
        '<article class="charge"><b>' +
        html(a.name) +
        ' · ' +
        (item.followup ? '已跟进' : '请联系社工或家医复评') +
        '</b>' +
        a.recent
          .map(
            (r) =>
              '<div>' +
              timeStamp(r.recorded.replace(' ', 'T') + 'Z') +
              ' · ' +
              code(r.order_id) +
              ' · ' +
              html(r.flags || '未记录变化') +
              '</div>',
          )
          .join('') +
        (item.followup
          ? '<p>' + html(item.followup) + '</p>'
          : careBtn('登记跟进', 'follow', item.order_id)) +
        '</article>'
      );
    })
    .join('');
  const metrics = '<div class="report-panel">' +
      statBars(
        '服务需求排行',
        bills.map((b) => b.name),
      ) +
      statBars(
        '片区待办分布',
        open.map((b) => b.zone),
      ) +
      '</div>' +
      '<section class="panel"><div class="care-row"><h2>运营趋势</h2><button class="quiet" id="export-month">导出月报</button></div><p>电话回访覆盖率 ' +
      coverage +
      ' · 按已全部完成的订单计算</p>' +
      careTable(trendHead, trend) +
      '<p class="hint">按服务月份统计。超时指超过预约时间一小时仍未开始的在办单。仅展示有记录的月份。</p></section>' +
      '<section class="panel"><h2>主动关怀 · 当前独居名单</h2><p class="muted">仅列出已标记独居、登记满 30 天，近期无服务、咨询或关怀记录的老人。联系前请核实线下情况。</p>' +
      (data.quiet
        .map(
          (e) =>
            '<div class="care-row">' +
            html(e.name) +
            ' · ' +
            html(e.zone) +
            ' · ' +
            html(formatPhone(e.phone)) +
            careBtn('登记联系', 'call', e.id) +
            '</div>',
        )
        .join('') || '暂无需要主动联系的老人。') +
      data.calls
        .map(
          (c) =>
            '<p>' +
            html(c.name) +
            ' · ' +
            timeStamp(c.called.replace(' ', 'T') + 'Z') +
            ' · ' +
            html(c.note) +
            '</p>',
        )
        .join('') +
      '</section>';
  workspaceFrame(
    'report',
    '社区运营',
    '按服务时间查看月度记录。观察提醒展示当前情况，不随月份变化。',
    '<div class="care-row"><label>统计月份<input id="care-month" type="month" value="' +
      month +
      '"></label></div>' +
      qualityCharts(quality) +
      (reminders
        ? '<section class="panel"><h2>复评提醒</h2><p>连续两次记录变化或最近三次中有两次无人应门时提醒，仅用于安排回访。</p>' +
          reminders +
          '</section>'
        : '') +
      metrics,
  );
  if (chart) {
    const target = document.getElementById('quality-' + chart);
    target?.focus({preventScroll: true});
    target?.scrollIntoView({block: 'start'});
  }
  app.querySelector('#care-month').onchange = (e) => {
    if (e.target.value) reportView(e.target.value).catch((err) => toast(err.message));
  };
  app.querySelector('#export-month').onclick = () =>
      exportRows(month + '社区月报', [
        [month, '服务申请', '在办', '全部完成', '回访覆盖率'],
        ['总计', bills.length, open.length, closed.length, coverage],
        trendHead,
        ...trend,
        ['服务项目', '申请量'],
        ...[...new Set(bills.map((b) => b.name))].map((n) => [n, bills.filter((b) => b.name === n).length]),
        ['片区', '在办'],
        ...[...new Set(open.map((b) => b.zone))].map((n) => [n, open.filter((b) => b.zone === n).length]),
      ]);
}
