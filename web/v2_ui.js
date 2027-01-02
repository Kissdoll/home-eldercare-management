/* v2_ui.js: Public SOS/Verify, 4-Role Consents, Safety Brief, Smart Dispatch, Deliverables, Complaints, Proxy Booking, Recurring Plans */

let publicCache = null;

async function fetchPublicOverview() {
  if (!publicCache) publicCache = await api('public/overview');
  return publicCache;
}

function openV2Dialog(title, bodyHtml, opener) {
  const dialog = document.createElement('dialog');
  dialog.className = 'v2-dialog';
  dialog.innerHTML = '<header class="detail-head"><h2>' + html(title) + '</h2>' +
    '<button type="button" class="care-layer-close" aria-label="关闭" title="关闭" data-v2-close autofocus>×</button></header>' +
    '<div class="v2-dialog-body">' + bodyHtml + '</div>';
  dialog.querySelector('[data-v2-close]').onclick = () => dialog.close();
  dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (opener && opener.isConnected) opener.focus({ preventScroll: true });
  }, { once: true });
  document.body.append(dialog);
  showCareDialog(dialog);
  return dialog;
}

async function openEmergencyModal(opener) {
  try {
    const info = await fetchPublicOverview();
    const contacts = info.emergency_contacts.map(c =>
      '<div class="sos-contact-item"><div><span class="tag-chip warn">' + html(c.period) + '</span>' +
      '<strong>' + html(c.name) + '</strong><p class="muted sos-note">' +
      html(c.note) + '</p></div><span class="sos-phone">' + html(c.phone) + '</span></div>'
    ).join('');
    const speakText = '遇到跌倒、胸痛、突发不适或紧急险情，请立即拨打120急救电话，切勿在普通预约中等待。本系统是课程演示，社区及物业联系方式是虚构示例。';
    openV2Dialog('紧急求助与应急分流',
      '<div class="sos-warning-box"><strong>⚠️ 重要提醒：普通预约单不是急救通道！</strong>' +
      '<p class="mt-6">如发生跌倒、胸闷胸痛、意识不清、燃气泄漏或独居失联，请直接拨打下方紧急电话，请使用真实的当地求助渠道。本系统不会派出应急人员。</p></div>' +
      '<div class="mb-10">' + elderSpeech.button(speakText, '语音播报应急电话') + '</div>' +
      '<div class="sos-contact-list">' + contacts + '</div>' +
      '<p class="muted small-meta">服务站点：' + html(info.service_address) + ' · ' + html(info.service_hours) + '</p>',
      opener
    );
  } catch (err) {
    toast(err.message);
  }
}

async function openPublicGuideModal(opener) {
  try {
    const info = await fetchPublicOverview();
    const tips = info.anti_fraud_tips.map(t => '<li>' + html(t) + '</li>').join('');
    const items = info.services.map(s =>
      '<div class="public-service-item"><h3>' + html(s.name) + '</h3>' +
      '<p><strong>包含：</strong>' + scopeList(s.scope_included || s.description) + '</p>' +
      '<p class="muted"><strong>不含：</strong>' + html(s.scope_excluded || '以社区审核为准') + '</p></div>'
    ).join('');
    openV2Dialog('社区热线与服务公示',
      '<div class="transparency-card"><p><strong>' + html(info.community_name) + '</strong> · 社区热线示例：<strong class="public-hotline">' +
      html(info.official_hotline) + '</strong></p><p>' + html(info.service_hours) + ' · ' + html(info.service_address) + '</p></div>' +
      '<section><h3>防诈骗核验须知</h3><ul class="v2-list">' + tips + '</ul></section>' +
      '<section><h3>全部服务项目（共 ' + info.services.length + ' 项）</h3><div class="public-service-grid">' + items + '</div></section>',
      opener
    );
  } catch (err) {
    toast(err.message);
  }
}

function openPublicVerifyModal(opener, presetCode = '') {
  const dialog = openV2Dialog('上门人员核验（免登录防骗查询）',
    '<p class="muted">开门前输入服务人员出示的 <strong>6 位一次性来访核验码</strong>，即可确认来访身份与预约项目。若临时改派换人，旧核验码立即作废。</p>' +
    '<form id="public-verify-form" class="verify-inline-form">' +
    '<label class="verify-input-wrap">6 位来访核验码<input name="code" required maxlength="6" pattern="[0-9]{6}" inputmode="numeric" placeholder="请输入服务单中的6位码" value="' + html(presetCode) + '"></label>' +
    '<button class="primary" type="submit">立即核验</button></form>' +
    '<div id="public-verify-output"></div>',
    opener
  );
  const form = dialog.querySelector('#public-verify-form');
  const out = dialog.querySelector('#public-verify-output');
  async function runVerify(codeVal) {
    out.innerHTML = '<p class="muted">正在核验…</p>';
    try {
      const res = await api('public/verify?code=' + encodeURIComponent(codeVal.trim()));
      if (res.valid) {
        const readText = '核验通过。来访服务人员为' + res.worker_name + '，预约项目' + res.service_name + '，预约时间' + res.slot.replace('T', ' ') + '，当前状态' + res.status_label + '。';
        out.innerHTML = '<div class="verify-result valid"><strong>✅ 来访身份核验通过</strong>' +
          '<p class="my-6">服务单号：<strong>' + html(res.order_code) + '</strong> · 服务项目：<strong>' + html(res.service_name) + '</strong></p>' +
          '<p class="my-6">上门人员：<strong>' + html(res.worker_name) + (res.worker_gender ? '（' + html(res.worker_gender) + '）' : '') +
          '</strong> · 预约时间：<strong>' + html(res.slot.replace('T', ' ')) + '</strong></p>' +
          '<p class="my-6">当前状态：' + html(res.status_label) + ' · 服务片区：' + html(res.zone) + '</p>' +
          '<p class="muted small-meta">' + html(res.notice) + '</p>' +
          '<div class="mt-8">' + elderSpeech.button(readText, '语音播报核验结果') + '</div></div>';
      } else {
        out.innerHTML = '<div class="verify-result invalid"><strong>❌ 核验未通过</strong><p class="mt-6">' + html(res.message) + '</p></div>';
      }
    } catch (err) {
      out.innerHTML = '<div class="verify-result invalid">' + html(err.message) + '</div>';
    }
  }
  form.addEventListener('submit', e => {
    e.preventDefault();
    runVerify(form.elements.code.value);
  });
  if (presetCode) runVerify(presetCode);
}

/* Order stepper & plain-language guide */
function orderStepperHtml(o) {
  if (o.status === 'rejected' || o.status === 'cancelled') {
    const msg = o.status === 'rejected'
      ? '本次申请未通过审核，请查看下方处理原因，修改后可再次预约。'
      : '本次预约已取消。' + (o.reassignment_plan ? '替代方案：' + o.reassignment_plan : '');
    return '<div class="next-step-banner"><span><strong>状态说明：</strong>' + html(msg) + '</span>' +
      elderSpeech.button(msg, '语音播报') + '</div>';
  }
  const stages = [
    ['pending', '1. 社区审核'],
    ['approved', '2. 安排人员'],
    ['assigned', '3. 人员接单'],
    ['accepted', '4. 按时上门'],
    ['closed', '5. 确认完成'],
  ];
  const rankMap = { pending: 0, approved: 1, assigned: 2, accepted: 3, submitted: 3, closed: 4 };
  const cur = rankMap[o.status] ?? 0;
  const tips = {
    pending: '社区工作人员正在核对您的需求，通常 2 小时内完成审核。此时可随时改约或取消。',
    approved: '审核已通过，社区正在匹配具备相应技能的服务人员。此时仍可改约或取消。',
    assigned: '已指派 ' + (o.worker_name || '服务人员') + '，等待接单确认。如当天不便，老人本人可点“今日不便上门”。',
    accepted: (o.worker_name || '服务人员') + ' 已接单，将于 ' + o.slot.replace('T', ' ') + ' 上门。开门前请核对 6 位来访核验码。',
    submitted: o.outcome
      ? '服务人员已登记本次结果为「' + (catalog.outcomes[o.outcome] || o.outcome) + '」，请核对交付清单后点击确认。'
      : (o.worker_name || '服务人员') + ' 已到场开始服务，完成后将登记交付事项。',
    closed: '本次服务已结束。如仍有未办妥事项，可点击“复核重开续办”或通过“保密投诉”反馈。',
  };
  const plain = roleTip(o) || tips[o.status] || '';
  const summaryVoice = '服务单' + code(o.id) + '，项目' + o.service_name + '，预约时间' + o.slot.replace('T', ' ') + '，当前状态' +
    (catalog.status[o.status] || o.status) + '。' + plain + (o.visit_code ? '本次来访核验码是' + o.visit_code.split('').join(' ') + '。' : '');
  return '<ol class="order-stepper" aria-label="服务办理进度">' +
    stages.map(([, label], idx) => '<li class="' + (idx < cur ? 'done' : idx === cur ? 'active' : '') + '">' + label + '</li>').join('') +
    '</ol><div class="next-step-banner"><span><strong>下一步提示：</strong>' + html(plain) + '</span>' +
    elderSpeech.button(summaryVoice, '语音播报本单') + '</div>';
}

function visitCodeCardHtml(o) {
  if (!o.visit_code || o.status==='submitted') return '';
  if(!isResidentRole(user.role))return '<div class="visit-code-box"><strong>'+(user.role==='worker'?'到达后请向老人出示来访码':'请核对来访人员与服务时间')+'</strong><span class="visit-code-digits">'+html(o.visit_code)+'</span></div>';
  return '<div class="visit-code-box"><div><span class="tag-chip good">一次性来访核验码</span>' +
    '<p class="mt-6">上门人员：<strong>' + html(o.worker_name || '待确认') + '</strong> · 开门前请核对此 6 位码，改派换人后自动作废。</p></div>' +
    '<div class="visit-code-actions"><span class="visit-code-digits">' + html(o.visit_code) + '</span>' +
    '<button type="button" class="quiet" data-verify-code="' + html(o.visit_code) + '">查询来访身份</button></div></div>';
}

function transparencySectionHtml(o) {
  return '<div class="transparency-card">' +
    '<div class="badge-row"><span class="tag-chip">' + html(o.source_channel_label || '线上预约') + '</span>' +
    (o.priority && o.priority !== 'normal' ? '<span class="tag-chip warn">' + html(o.priority_label) + '</span>' : '') +
    (o.parent_order_id ? '<span class="tag-chip warn">续办自 ' + code(o.parent_order_id) + '</span>' : '') +
    '</div>' +
    (o.scope_included ? '<p><strong>包含事项：</strong>' + scopeList(o.scope_included) + '</p>' : '') +
    (o.scope_excluded ? '<p class="muted"><strong>服务边界（不含）：</strong>' + html(o.scope_excluded) + '</p>' : '') +
    (o.reassignment_plan ? '<p class="warn-text"><strong>替代/接续安排：</strong>' + html(o.reassignment_plan) + '</p>' : '') +
    '</div>';
}

function safetyAndToolsHtml(o) {
  let out = '';
  if (o.required_tools && (user.role === 'worker' || user.role === 'admin')) {
    out += '<section class="panel tools-panel"><h2>出发备货与工具清单</h2>' +
      '<p class="m0"><strong>建议携带：</strong>' + html(o.required_tools) +
      (o.required_skill ? ' · <span class="tag-chip">所需技能：' + html(o.required_skill) + '</span>' : '') + '</p></section>';
  }
  if (o.visit_brief) {
    const b = o.visit_brief;
    const rows = [
      ['楼栋片区', b.zone],
      ...(b.quiet_from?[['勿扰时段',b.quiet_from+' 至 '+b.quiet_to]]:[]),
      ...(b.emergency?[['紧急联系人',b.emergency]]:[]),
      ['门禁与入户提示', b.access_info],
      ['老人行动能力', b.mobility_level],
      ['沟通与听觉习惯', b.communication_pref],
      ['居家安全风险提示', b.safety_risks],
      ['上任护工交接摘要', b.handover_note],
    ];
    out += '<section class="panel safety-brief-panel"><h2>最小必要入户安全卡 & 交接摘要</h2>' +
      '<p class="muted small-meta mb-10">' +
      (user.role === 'worker' ? '仅在当前派单/上门阶段向您展示，不含老人身份证号与私密备注，结单后自动隐藏。' : '用于保障服务人员安全入户并传承老人习惯，不暴露身份证等隐私。') +
      '</p><dl class="detail-data">' +
      rows.map(([k, v]) => '<div><dt>' + k + '</dt><dd>' + html(v || '暂未填写') + '</dd></div>').join('') +
      '</dl></section>';
  }
  return out;
}

function deliverablesSectionHtml(o) {
  if (!o.deliverables || !o.deliverables.length) return '';
  const statusMap = { pending: ['待完成', ''], done: ['已完成', 'good'], incomplete: ['未完成/留待办', 'warn'] };
  return '<section class="panel"><h2>逐项交付清单</h2><ul class="deliverable-list">' +
    o.deliverables.map(d => {
      const [label, cls] = statusMap[d.status] || ['待完成', ''];
      return '<li class="deliverable-item"><span><strong>' + html(d.title) + '</strong>' +
        (d.note ? '<div class="muted small-meta">' + html(d.note) + '</div>' : '') +
        '</span><span class="tag-chip ' + cls + '">' + label + '</span></li>';
    }).join('') + '</ul>' +
    (o.pending_items ? '<p class="warn-text mt-10"><strong>遗留待办事项：</strong>' + html(o.pending_items) + '</p>' : '') +
    '</section>';
}

function smartDispatchFieldHtml(o) {
  const candidates = o.dispatch_candidates || [];
  const available = candidate => !candidate.is_current && !candidate.same_slot_conflict && candidate.skill_match &&
    !['leave', 'absent'].includes(candidate.attendance_status);
  const firstAvailable = candidates.find(available);
  if (!candidates.length) {
    return '<label>服务人员<select name="worker_id" required>' + option('', '请选择') +
      catalog.workers.filter(w => w.id !== o.worker_id).map(w => option(w.id, w.name)).join('') + '</select></label>';
  }
  const filtered = candidates.filter(c => !c.is_current);
  return '<div class="span"><p class="section-subtitle">智能派单推荐（按技能匹配、老人偏好、熟人优先与跨片区路程缓冲自动排序）</p>' +
    '<div class="dispatch-list">' + filtered.map(c => {
      const tags = [
        c.skill_match ? '<span class="tag-chip good">✓ 技能匹配</span>' : '<span class="tag-chip danger">✕ 缺技能：' + html(c.required_skill) + '</span>',
        c.is_preferred ? '<span class="tag-chip good">★ 老人首选熟人</span>' : '',
        c.gender_match === 'match' ? '<span class="tag-chip info">符合性别偏好</span>' : (c.gender_match === 'mismatch' ? '<span class="tag-chip warn">与性别偏好不符</span>' : ''),
        '<span class="tag-chip">片区：' + html(c.zone || '未设') + ' · 今日已排 ' + c.daily_count + '/' + c.max_daily_orders + ' 单</span>',
      ].filter(Boolean).join('');
      const warns = c.warnings.length ? '<ul class="dispatch-warnings">' + c.warnings.map(w => '<li>' + html(w) + '</li>').join('') + '</ul>' : '';
      return '<label class="dispatch-option"><input type="radio" name="worker_id" value="' + c.id + '" required' +
        (c === firstAvailable ? ' checked' : '') + (available(c) ? '' : ' disabled') + '>' +
        '<div><strong>' + html(c.name) + (c.gender ? '（' + html(c.gender) + '）' : '') + '</strong>' +
        '<div class="badge-row">' + tags + '</div>' +
        (c.certificate_info ? '<div class="muted small-meta">资质：' + html(c.certificate_info) + '</div>' : '') +
        warns + '</div></label>';
    }).join('') + '</div>' +
    '<label class="checkbox-inline"><input type="checkbox" name="force_override" value="1"> 已协调勿扰时间、人员偏好或跨区排班冲突（有提示时请填写协调原因）</label></div>';
}

/* Elder Self-Service Consents & Visit Safety Brief View */
async function elderConsentsView() {
  if (user.role !== 'elder') return;
  await profileView();
  const heading=app.querySelector('#elder-consent-heading');
  heading?.focus({preventScroll:true}); heading?.scrollIntoView({block:'start'});
}
function openNewDelegate(opener) {
  if(user.role!=='elder')return;
  const form=openProfileDialog(opener,{
    title:'新增代办人',formId:'elder-add-delegate',confirm:'确认授权',
    description:'先向对方核对已注册的家属端账号。您可以添加多位代办人，每个人的权限单独设置，之后也能撤回。',
    fields:'<label class="span">对方的家属端账号<input name="family_username" required maxlength="48" autocomplete="off" spellcheck="false" placeholder="请输入对方的登录账号，而非姓名"></label>'+
      relationshipFields('',true,'对方与我的关系（不限制血缘）')+
      '<fieldset class="span delegate-permissions"><legend>我允许这个人做什么？</legend>'+
      '<label class="checkbox-inline"><input type="checkbox" name="can_book" checked> 替我预约上门服务</label>'+
      '<label class="checkbox-inline"><input type="checkbox" name="can_view_health"> 查看我的健康与身份详情</label></fieldset>'+
      '<label class="span checkbox-inline"><input type="checkbox" name="confirm_grant" required> 我已核对对方账号，同意授予以上勾选的权限。</label>'
  });
  mountRelationship(form);
}
function elderConsentContent(data) {
  const brief = data.visit_brief || {};
  const consentsHtml = data.consents.length ? data.consents.map(c =>
    '<article class="v2-card"><div class="v2-card-head"><div><h3>' + html(c.name) + '（' + html(c.relationship) + '）</h3>' +
    '<p class="muted mt-3">账号：' + html(c.username) + (c.phone ? ' · 电话：' + html(c.phone) : '') + '</p></div>' +
    '<span class="tag-chip ' + (c.consent_status === 'active' ? 'good' : c.consent_status === 'pending_elder' ? 'warn' : 'danger') + '">' +
    html(c.consent_label) + '</span></div>' +
    '<form class="consent-form" data-family-id="' + c.user_id + '">' +
    (c.requires_community_review ? '<p class="muted">已存档同意凭证，等待社区核验。核验前不能在此开通权限，您仍可撤回授权。</p>' : '') +
    '<div class="badge-row">' +
    '<label class="checkbox-inline"><input type="checkbox" name="can_book" value="1"' + (c.requires_community_review ? ' disabled' : '') + (c.can_book ? ' checked' : '') + '> 允许替我预约上门服务</label>' +
    '<label class="checkbox-inline"><input type="checkbox" name="can_view_health" value="1"' + (c.requires_community_review ? ' disabled' : '') + (c.can_view_health ? ' checked' : '') + '> 允许查看我的健康与身份详情</label>' +
    '</div><p class="error" role="alert" hidden></p><div class="form-actions">' +
    (c.requires_community_review ? '' : '<button type="submit" class="primary" data-consent-action="active">' + (c.consent_status === 'active' ? '保存权限设置' : '同意授权') + '</button>') +
    (c.consent_status !== 'revoked' ? '<button type="button" class="quiet danger-action" data-ui="revoke-consent" data-family-id="' + c.user_id + '">撤回授权</button>' : '') +
    '</div></form></article>'
  ).join('') : '<p class="workspace-empty">还没有代办人。请选择“新增”并输入您信任的亲友或社区协助者的家属端账号。</p>';

  const workerOpts = [option('', '不指定首选人员'), ...catalog.workers.map(w => option(w.id, w.name + (w.gender ? '（' + w.gender + '）' : '')))].join('');
  return '<section class="panel elder-consent-section" aria-labelledby="elder-consent-heading"><div class="elder-section-head"><div>'+
    '<h2 id="elder-consent-heading" tabindex="-1">代办授权与入户卡</h2><p class="muted">只有您同意的人，才能按您的授权协助您。</p></div></div>'+
    '<div class="elder-subsection"><div class="elder-section-head"><h3>谁可以帮我代办</h3>'+
    '<button type="button" class="primary" data-ui="add-delegate" aria-label="新增代办人" aria-haspopup="dialog">新增</button></div>'+
    '<div class="card-grid-2">'+consentsHtml+'</div></div>'+
    '<div class="elder-subsection"><h3>我的入户安全卡与偏好设置</h3>' +
    '<p class="muted">仅在接单上门期间向服务人员展示，让对方了解您的入户提示和生活习惯。</p>' +
    '<form id="elder-brief-form"><div class="fields">' +
    '<label class="span">门禁、楼层与门铃提示<input name="access_info" maxlength="240" value="' + html(brief.access_info) + '" placeholder="例如：有电梯，门铃在右侧，请稍等30秒"></label>' +
    '<label>行动能力说明<input name="mobility_level" maxlength="160" value="' + html(brief.mobility_level) + '" placeholder="例如：室内可自理，外出需手杖"></label>' +
    '<label>沟通与听觉习惯<input name="communication_pref" maxlength="160" value="' + html(brief.communication_pref) + '" placeholder="例如：请放慢语速"></label>' +
    '<label>偏好服务人员性别<select name="preferred_worker_gender">' +
    ['', '女', '男'].map(v => '<option value="' + v + '"' + (brief.preferred_worker_gender === v ? ' selected' : '') + '>' + (v || '无特殊偏好') + '</option>').join('') +
    '</select></label>' +
    '<label>首选熟人服务人员<select name="preferred_worker_id">' + workerOpts + '</select></label>' +
    '<label class="span">居家环境与安全提示（宠物、防滑等）<input name="safety_risks" maxlength="240" value="' + html(brief.safety_risks) + '"></label>' +
    preferenceFields(brief) +
    '<label class="span">希望服务人员记住的生活习惯/交接要点<textarea name="handover_note" rows="2" maxlength="300">' + html(brief.handover_note) + '</textarea></label>' +
    '</div><p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">保存入户安全卡</button></div></form></div></section>';
}

/* Confidential Complaints View (Elder / Family / Admin — strictly hidden from Worker) */
async function complaintsView(presetOrderId = '', page = 1) {
  if (user.role === 'worker') return;
  const request = ++viewRequest;
  const data = user.role === 'admin' ? await queryPage('complaints',{status:complaintStatus},page) : null;
  const recent = data ? [] : (await api('complaints/eligible-orders')).orders;
  if (request !== viewRequest) return;
  resetContent();
  const isAdmin = user.role === 'admin';
  const formHtml = !isAdmin ? '<section class="panel"><h2>提交保密投诉</h2>' +
    '<p class="muted">本通道与服务人员彻底隔离，涉事服务人员无法看到您的投诉内容，不会影响后续正常服务。</p>' +
    '<form id="complaint-form"><div class="fields">' +
    '<label>投诉分类<select name="category" required>' + catalog.complaint_categories.map(c => option(c, c)).join('') + '</select></label>' +
    '<label>关联服务单（选填）<select name="order_id">'+option('','不关联具体服务单')+recent.map(o=>option(o.id,code(o.id)+' · '+o.service_name+' · '+o.slot.replace('T', ' '))).join('')+'</select></label>' +
    '<label class="span">具体情况说明<textarea name="content" rows="3" required maxlength="800" placeholder="请说明遇到的问题、经过和您的诉求"></textarea></label>' +
    '<label class="checkbox-inline span"><input type="checkbox" name="anonymous" value="1"> 匿名提交（社区处理时隐藏我的姓名）</label>' +
    '</div><p class="error" role="alert" hidden></p><div class="form-actions centered-actions"><button class="primary">提交保密投诉</button></div></form></section>' : '';

  const historyButton='<button type="button" class="quiet complaint-history-button" data-ui="complaint-history" aria-haspopup="dialog">我的投诉记录</button>';
  workspaceFrame('complaints', isAdmin ? '投诉处理' : '保密投诉',
    isAdmin ? '请安排非涉事人员在承诺期限内回访办结。' : '这里的反馈只交给社区处理，不会显示给服务人员。',
    formHtml + (data ? '<section class="panel" data-complaint-list><h2>' + (isAdmin ? '全部投诉队列' : '我的投诉记录') + '（' + data.total + '）</h2>' +
    complaintFilter() + complaintCards(data,isAdmin) + complaintPager(data)+'</section>':'') +
    '', isAdmin ? qualityReportLink('complaints') : '', data ? '' : historyButton);
  const listing=app.querySelector('[data-complaint-list]');
  if (!listing && recent.some(order => order.id === Number(presetOrderId))) {
    app.querySelector('#complaint-form select[name=order_id]').value = String(presetOrderId);
  }
  if(listing) {
    listing.querySelector('select').value=complaintStatus;
    listing.querySelector('select').onchange=e=>{complaintStatus=e.target.value; complaintsView().catch(err=>toast(err.message));};
    listing.dataset.page=data.page;
    listing.addEventListener('click',e=>{
      const edit = e.target.closest('[data-complaint-edit]');
      if (edit) {
        const complaint = data.complaints.find(item => item.id === Number(edit.dataset.complaintEdit));
        if (complaint) openComplaintEditor(edit, complaint, data.page);
        return;
      }
      const btn=e.target.closest('[data-complaint-page]:not(:disabled)');
      if(btn)complaintsView('',Number(btn.dataset.complaintPage)).then(()=>app.querySelector('[data-complaint-list] h2')?.scrollIntoView({block:'start'})).catch(err=>toast(err.message));
    });
  }
}

async function suggestionsView(page = 1) {
  if (user.role === 'worker') return;
  const request = ++viewRequest;
  const admin = user.role === 'admin';
  const data = admin ? await queryPage('suggestions', {}, page) : null;
  if (request !== viewRequest) return;
  resetContent();
  workspaceFrame('suggestions', '服务建议', '', suggestionsSection(data), admin ? qualityReportLink('suggestions') : '');
  app.querySelector('#service-suggestions').addEventListener('click', e => {
    const button = e.target.closest('[data-suggestion-page]:not(:disabled)');
    if (button) suggestionsView(Number(button.dataset.suggestionPage)).catch(err => toast(err.message));
  });
}

function suggestionsSection(data) {
  const heading = '<section class="panel" id="service-suggestions"><h2>服务建议</h2>';
  if (!data) {
    return heading + '<p>欢迎分享对服务台功能、预约流程或上门服务的建议。</p>' +
      '<form id="suggestion-form"><div class="fields">' +
      '<label>建议类型<select name="category" required>' +
      ['产品建议', '服务建议', '其他建议'].map(value => option(value, value)).join('') + '</select></label>' +
      '<label class="span">建议内容<textarea name="content" rows="4" required maxlength="800" placeholder="请告诉我们遇到的困难，或您希望改进的地方"></textarea></label>' +
      '</div><p class="error" role="alert" hidden></p><div class="form-actions centered-actions"><button class="primary">提交服务建议</button></div></form></section>';
  }
  const cards = data.suggestions.map(item => '<article class="v2-card"><h3>' + html(item.category) + '</h3>' +
    '<p class="muted">' + html(item.author) + ' · ' + timeStamp(item.created_at) + '</p>' +
    '<p class="pre-wrap">' + html(item.content) + '</p></article>').join('');
  const pager = data.pages > 1 ? '<div class="pager"><span>第 ' + data.page + ' / ' + data.pages + ' 页</span>' +
    '<button type="button" class="quiet" data-suggestion-page="' + (data.page - 1) + '"' + (data.page <= 1 ? ' disabled' : '') + '>上一页</button>' +
    '<button type="button" class="quiet" data-suggestion-page="' + (data.page + 1) + '"' + (data.page >= data.pages ? ' disabled' : '') + '>下一页</button></div>' : '';
  return heading + (cards ? '<div class="card-grid-2">' + cards + '</div>' + pager : '<p class="muted">暂无服务建议。</p>') + '</section>';
}

function complaintCards(data,isAdmin) {
  return data.complaints.length ? '<div class="card-grid-2">' + data.complaints.map(c =>
    '<article class="v2-card"><div class="v2-card-head"><div><h3>#' + c.id + ' · ' + html(c.category) + '</h3>' +
    '<p class="muted mt-3">反映人：' + html(c.reporter_name) +
    (c.order_id ? ' · 关联 ' + code(c.order_id) + (c.service_name ? '（' + html(c.service_name) + '）' : '') : '') + '</p></div>' +
    '<span class="tag-chip ' + (c.status === 'resolved' ? 'good' : c.status === 'investigating' ? 'info' : 'warn') + '">' + html(c.status_label) + '</span></div>' +
    '<p class="m0 pre-wrap">' + html(c.content.replace(/^【课程演示】\s*/,'')) + '</p>' +
    '<p class="muted small-meta m0">承诺办结期限：' + html(c.deadline_at || '2个工作日内') +
    (c.handler_name ? ' · 独立承办人：' + html(c.handler_name.replace('课程演示专席','社区回访专席')) : '') +
    (isAdmin && c.processed_by ? ' · 最近登记：' + html(c.processed_by) : '') + '</p>' +
    (c.resolution_note ? '<div class="transparency-card m0"><strong>处理结果：</strong>' + html(c.resolution_note.replace(/^【课程演示】\s*/,'')) + '</div>' : '') +
    complaintExtra(c,isAdmin) +
    (isAdmin ? '<button type="button" class="quiet" aria-haspopup="dialog" data-complaint-edit="' + c.id +
      '">登记独立核查与处理结果</button>' : '') +
    '</article>'
  ).join('') + '</div>' : '<p class="workspace-empty">暂无投诉或服务异议记录。</p>';

}
function openComplaintEditor(opener, complaint, page) {
  const form = openProfileDialog(opener, {
    title: '登记独立核查与处理结果',
    formId: 'complaint-handle-form',
    confirm: '保存处理结果',
    values: {status: complaint.status},
    fields: '<label>处理状态<select name="status">' + Object.entries(catalog.complaint_status)
      .map(([key, label]) => option(key, label)).join('') + '</select></label>' +
      profileField('指定独立处理人（须与被投诉人员分离）', 'handler_name',
        (complaint.handler_name || user.name).replace('课程演示专席', '社区回访专席'), 40, 'text', 'off') +
      '<label>承诺回复日期<input name="deadline_at" type="date" value="' + html(complaint.deadline_at) + '"></label>' +
      '<label class="span">核查与反馈说明<textarea name="resolution_note" rows="4" maxlength="600">' +
      html(complaint.resolution_note.replace(/^【课程演示】\s*/, '')) + '</textarea></label>',
  });
  form.dataset.cid = complaint.id;
  form.dataset.page = page;
  form.querySelector('.form-actions').classList.add('centered-actions');
}

function complaintPager(data) {
  if(data.pages<=1)return '<nav class="complaint-pager"><span>共 '+data.total+' 条</span></nav>';
  return '<nav class="complaint-pager" aria-label="投诉记录分页"><span aria-live="polite">第 '+data.page+' / '+data.pages+' 页 · 共 '+data.total+' 条 · 每页 10 条</span>'+
    '<div><button class="quiet" type="button" data-complaint-page="'+(data.page-1)+'" '+(data.page<=1?'disabled':'')+'>上一页</button> '+
    '<button class="quiet" type="button" data-complaint-page="'+(data.page+1)+'" '+(data.page>=data.pages?'disabled':'')+'>下一页</button></div></nav>';
}

function openComplaintHistory(opener) {
  if(!isResidentRole(user.role))return;
  const dialog=openV2Dialog('我的投诉记录','<p role="status">正在读取投诉记录…</p>',opener);
  dialog.classList.add('complaint-history-dialog');
  dialog.setAttribute('aria-label','我的投诉记录');
  const body=dialog.querySelector('.v2-dialog-body');
  let revision=0;
  async function load(page,moveFocus=false) {
    const started=++revision;
    body.setAttribute('aria-busy','true');
    try {
      const data=await queryPage('complaints',{},page);
      if(!dialog.open || started!==revision)return;
      body.innerHTML=complaintPager(data)+'<div class="complaint-history-items">'+complaintCards(data,false)+'</div>';
      if(moveFocus){const summary=body.querySelector('.complaint-pager span');summary.tabIndex=-1;summary.focus();}
    } catch(err) {
      if(!dialog.open || started!==revision)return;
      body.innerHTML='<p class="error" role="alert">'+html(err.message)+'</p><button class="quiet" type="button" data-complaint-page="'+page+'">重试</button>';
    } finally { if(started===revision)body.removeAttribute('aria-busy'); }
  }
  dialog.addEventListener('click',e=>{const b=e.target.closest('[data-complaint-page]:not(:disabled)');if(b)load(Number(b.dataset.complaintPage),true);});
  load(1);
}

function identityQueueHtml(items) {
  const pending=items.filter(x=>x.identity_status==='pending');
  return pending.length?'<div class="card-grid-2">'+pending.map(v=>'<article class="v2-card"><div class="v2-card-head"><div><h3>'+html(v.name)+'</h3><p class="muted">'+html(v.username)+' · '+html(maskIdentity(v.identity_number))+'</p></div><span class="tag-chip warn">待核验</span></div><div class="form-actions"><button class="primary" type="button" data-ui="verify-identity" data-family-id="'+v.user_id+'">查看资料并核验</button></div></article>').join('')+'</div>':'<p class="muted m0">暂无待核验的家属个人认证。</p>';
}
function secureReviewDialog(opener,title,description,content,authorize,submit,allowApprove=true) {
  const dialog=document.createElement('dialog');dialog.className='profile-editor evidence-review';
  dialog.innerHTML='<header class="detail-head"><h2>'+html(title)+'</h2><button class="care-layer-close" aria-label="关闭" title="关闭" data-review-close type="button">×</button></header><p class="muted">'+html(description)+'</p>'+
    '<div data-review-content></div><label class="checkbox-inline"><input type="checkbox" data-reviewed> '+html(authorize)+'</label>'+
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary" type="button" data-review-approve disabled>确认通过</button><button class="quiet danger-action" type="button" data-review-reject disabled>审核不通过</button></div>';
  dialog.querySelector('[data-review-content]').append(content);
  const check=dialog.querySelector('[data-reviewed]'), approve=dialog.querySelector('[data-review-approve]'), reject=dialog.querySelector('[data-review-reject]');
  check.onchange=()=>{approve.disabled=!check.checked||!allowApprove||approve.dataset.mediaInvalid==='true';reject.disabled=!check.checked;};
  if(!allowApprove){approve.title='请先完成代办人个人认证';}
  const close=dialog.querySelector('[data-review-close]');
  close.onclick=()=>dialog.close();
  dialog.addEventListener('cancel',e=>{if(close.disabled)e.preventDefault();});
  async function decision(approved) {
    if(!check.checked||approved&&(!allowApprove||approve.dataset.mediaInvalid==='true'))return;
    approve.disabled=reject.disabled=check.disabled=close.disabled=true;
    const err=dialog.querySelector('.error');err.hidden=true;
    try{await submit(approved);dialog.close();await proxyBookingView();toast(approved?'已核验通过。':'已标记为审核不通过。');}
    catch(e){err.textContent=e.message;err.hidden=false;close.disabled=check.disabled=false;check.onchange();}
  }
  approve.onclick=()=>decision(true); reject.onclick=()=>decision(false);
  dialog.addEventListener('close',()=>{dialog.querySelector('video')?.pause();dialog.remove();if(opener.isConnected)opener.focus({preventScroll:true});},{once:true});
  opener.closest('.workspace-main').append(dialog);showCareDialog(dialog);return dialog;
}
async function openConsentReview(opener) {
  const family=Number(opener.dataset.familyId),elder=Number(opener.dataset.elderId),kind=opener.dataset.evidenceKind;
  const body=document.createElement('div');body.className='evidence-review-body';
  if(kind) {
    const evidence=await api('admin/consents/evidence?family_user_id='+family+'&elder_id='+elder);
    if(!opener.isConnected)return;
    if(!evidence?.data || !['image/png','video/mp4','video/webm'].includes(evidence.mime))throw new Error('凭证不可读取，请联系申请人补充。');
    const element=document.createElement(evidence.kind==='signature'?'img':'video');
    element.className='consent-preview';
    if(evidence.kind==='video'){element.controls=true;element.playsInline=true;element.preload='metadata';}
    else element.alt='老人本人手写签名凭证';
    // Blob URLs are revoked when the review closes; the credential stays in protected memory only.
    const bytes=Uint8Array.from(atob(evidence.data),c=>c.charCodeAt(0));
    const url=URL.createObjectURL(new Blob([bytes],{type:evidence.mime}));
    element.src=url;body.append(element);
    const date=document.createElement('p');date.className='muted';date.textContent='提交时间：'+String(evidence.created_at||'');body.append(date);
    if(evidence.consent_text){const statement=document.createElement('p');statement.className='muted';statement.textContent='授权声明：'+evidence.consent_text;body.append(statement);}
    const allowed=opener.dataset.identityStatus==='verified';
    const dialog=secureReviewDialog(opener,'核验老人本人同意凭证',allowed?'确认凭证由老人本人自愿提供，并核对申请人与老人身份。':'代办人尚未完成社区个人认证；请先核验其认证资料，方可通过授权。',body,'已查看完整凭证并确认核验结果',approved=>api('admin/consents/verify',{family_user_id:family,elder_id:elder,reviewed:true,approved}),allowed);
    const reviewed=dialog.querySelector('[data-reviewed]');reviewed.disabled=true;
    const ready=()=>{reviewed.disabled=false;};
    const unavailable=()=>{const error=dialog.querySelector('.error');error.textContent='凭证无法播放或载入，不能通过审核。可确认无法读取后驳回，让申请人重新提交。';error.hidden=false;const approve=dialog.querySelector('[data-review-approve]');approve.dataset.mediaInvalid='true';approve.disabled=true;reviewed.disabled=false;reviewed.checked=false;dialog.querySelector('[data-reviewed]').parentNode.lastChild.textContent=' 已确认凭证无法读取，需申请人重新提交。';reviewed.onchange();};
    if(evidence.kind==='signature'){
      element.decode().then(ready).catch(unavailable);
    }else{
      if(element.error)unavailable();else if(element.readyState>=1)ready();else element.addEventListener('loadedmetadata',ready,{once:true});
      element.addEventListener('error',unavailable,{once:true});
    }
    dialog.addEventListener('close',()=>{element.removeAttribute('src');if(evidence.kind==='video')element.load();URL.revokeObjectURL(url);},{once:true});
  } else {
    body.textContent='此档案是旧版本创建的历史关联，没有电子同意凭证。请通过电话或入户与老人本人核实，切勿仅凭关系描述核验。';
    secureReviewDialog(opener,'历史关联核验','仅对既有档案保留线下核实方式。',body,'已通过电话或入户核实老人本人同意',approved=>api('admin/consents/verify',{family_user_id:family,elder_id:elder,reviewed:true,approved}));
  }
}
async function openIdentityReview(opener) {
  const id=Number(opener.dataset.familyId),data=await api('admin/identity');
  if(!opener.isConnected)return;
  const person=data.items.find(x=>Number(x.user_id)===id);
  if(!person || person.identity_status!=='pending')throw new Error('该认证不再处于待核验状态。');
  const body=document.createElement('div');body.innerHTML=elderDetailsSection('家属提交的个人资料',[
    ['姓名',person.name],['账号',person.username],['身份证号',person.identity_number],['居住地',person.residence,true],['婚姻状况',person.marital_status]
  ]);
  secureReviewDialog(opener,'家属个人认证','请核对本人身份和提交资料。本系统为社区人工核验，不连接外部实名服务。',body,'我已核对资料并确认核验结果',approved=>api('admin/identity/verify',{user_id:id,approved}));
}

/* Admin Omni-Channel Proxy Booking & Consent Verification View (P1 #6) */
async function proxyBookingView() {
  if (user.role !== 'admin') return;
  const request = ++viewRequest;
  const [data, identity, activity] = await Promise.all([api('admin/elders'), api('admin/identity'), api('admin/intake-activity')]);
  if (request !== viewRequest) return;
  resetContent();
  const hours = Array.from({ length: 10 }, (_, i) => String(i + 8).padStart(2, '0') + ':00');
  const elderOpts = data.elders.map(e => option(e.id, elderDisplayName(e) + '（' + e.zone + (e.has_account ? '' : ' · 无账号') + '）')).join('');
  const verifyHtml = data.pending_verifications.length ? '<div class="card-grid-2">' + data.pending_verifications.map(v =>
    '<article class="v2-card"><div class="v2-card-head"><div><h3>' + html(v.family_name) + ' → ' + html(withoutDemoLabel(v.elder_name)) + '</h3>' +
    '<p class="muted mt-3">关系：' + html(v.relationship) + ' · 老人尚未开通账号</p></div>' +
    '<span class="tag-chip warn">待社区核验</span></div>' +
    '<p class="muted">凭证：' + html(v.evidence_kind === 'signature' ? '老人手写电子签名' : v.evidence_kind === 'video' ? '老人本人同意视频' : '历史关联 · 无电子凭证') + (v.evidence_created_at ? ' · '+timeStamp(v.evidence_created_at) : '') + '</p>' +
    '<p class="muted">代办人认证：' + identityStatusLabel(v.family_identity_status) + '</p>' +
    '<div class="form-actions"><button type="button" class="primary" data-ui="verify-consent" data-family-id="' + v.family_user_id + '" data-elder-id="' + v.elder_id + '" data-evidence-kind="' + html(v.evidence_kind || '') + '" data-identity-status="'+html(v.family_identity_status || '')+'">查看凭证并核验</button></div></article>'
  ).join('') + '</div>' : '<p class="muted m0">当前没有待核验的无账号老人家属关联。</p>';

  workspaceFrame('proxy', '电话 / 窗口代录与线下核验',
    '将电话热线、社区窗口和入户走访收集到的需求录回统一排班队列，与线上申请同等受理并自动查重。',
    '<section class="panel"><h2>代客建单（统一排队与跨渠道查重）</h2>' +
    '<button type="button" class="quiet" data-care="quick">＋ 快速建档并代录</button><form id="proxy-order-form"><div class="fields">' +
    '<label>服务对象<select name="elder_id" required>' + elderOpts + '</select></label>' +
    '<label>服务项目<select name="service_id" required>' + catalog.services.map(s => option(s.id, s.name)).join('') + '</select></label>' +
    '<label class="span" hidden id="proxy-custom">自定义服务名称<input name="custom_service_name" maxlength="40"></label>'+
    '<label>受理来源渠道<select name="source_channel">' +
    option('phone', '社区电话代录') + option('window', '社区窗口代录') + option('home_visit', '入户走访代录') + '</select></label>' +
    '<label>轻重缓急分级<select name="priority">' +
    option('normal', '常规办理') + option('high', '较急重点') + option('urgent', '紧急优先') + '</select></label>' +
    '<label>预约日期<input name="date" type="date" required></label>' +
    '<label>开始时间<select name="hour">' + hours.map(h => option(h, h)).join('') + '</select></label>' +
    '<label>线下登记/停机应急单号（选填）<input name="offline_ref" maxlength="40" placeholder="例如：TEL-20261224-01"></label>' +
    '<label>优先级评估依据<input name="assessment_basis" maxlength="200" placeholder="例如：独居老人家中照明故障，需优先处理"></label>' +
    '<label class="span">需求备注<textarea name="note" rows="2" maxlength="180" placeholder="记录老人原话及门禁/时间要求"></textarea></label>' +
    '<label class="checkbox-inline span"><input type="checkbox" name="auto_approve" value="1" checked> 窗口已现场核验，建单后直接通过审核进入待派单</label>' +
    '</div><div id="proxy-duplicate-box"></div><p class="error" role="alert" hidden></p>' +
    '<div class="form-actions"><button type="button" class="quiet" id="proxy-check-dup">检查当日疑似重复单</button>' +
    '<button class="primary">提交代录服务单</button></div></form></section>' +
    '<section class="panel"><h2>家属个人认证核验</h2>'+identityQueueHtml(identity.items || [])+'</section>'+
    '<section class="panel"><h2>无账号老人家属关联核验（' + data.pending_verifications.length + '）</h2>' + verifyHtml + '</section>' +
    '<section class="panel"><div class="panel-heading"><h2>近期建档与核验记录</h2>' +
    '<button type="button" class="profile-more-link" data-ui="intake-activity-view">查看更多</button></div>' +
    activityRows(activity.entries.slice(0, 5)) + '</section>'
  );
  const form = app.querySelector('#proxy-order-form');
  form.elements.service_id.onchange=()=>{
    const custom=catalog.services.find(s=>s.id===Number(form.elements.service_id.value))?.custom;
    form.querySelector('#proxy-custom').hidden=!custom;
    form.elements.custom_service_name.required=!!custom;
  };
  mountSlots(form);
  const dupBox = app.querySelector('#proxy-duplicate-box');
  async function runDupCheck() {
    if (!form.elements.elder_id.value || !form.elements.date.value) return;
    try {
      const slot = form.elements.date.value + 'T' + form.elements.hour.value;
      const res = await api('orders/check-duplicate?elder_id=' + form.elements.elder_id.value + '&slot=' + encodeURIComponent(slot));
      if (res.matches.length) {
        dupBox.innerHTML = '<div class="duplicate-alert"><strong>⚠️ 跨渠道查重提醒：该老人当日已有 ' + res.matches.length + ' 条有效记录</strong><ul class="v2-list-tight">' +
          res.matches.map(m => '<li>' + html(m.code) + ' · ' + html(m.service_name) + ' · ' + html(m.slot.replace('T', ' ')) +
            '（' + html(m.source_channel) + ' / ' + html(m.status_label) + '）' + (m.exact_conflict ? ' <strong>[同时段冲突]</strong>' : '') + '</li>').join('') +
          '</ul></div>';
      } else {
        dupBox.innerHTML = '<p class="hint">✓ 当日暂无重复预约记录。</p>';
      }
    } catch {}
  }
  app.querySelector('#proxy-check-dup').onclick = runDupCheck;
  form.elements.date.addEventListener('change', runDupCheck);
  form.elements.elder_id.addEventListener('change', runDupCheck);
}

/* Recurring Service Plans View (P1 #8) */
async function recurringPlansView(openPlanId = '', notice = '') {
  if (user.role === 'worker') return;
  const request = ++viewRequest;
  const data = await api('plans');
  if (request !== viewRequest) return;
  resetContent();
  const dayNames = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  const hours = Array.from({ length: 10 }, (_, i) => String(i + 8).padStart(2, '0') + ':00');
  const stdServices = catalog.services.filter(s => !s.custom);
  const elderField = user.role === 'elder'
    ? ''
    : '<label>服务对象<select name="elder_id" required>' +
      catalog.elders.map(e => option(e.id, elderDisplayName(e))).join('') + '</select></label>';

  const planCards = data.plans.length ? '<div class="card-grid-2">' + data.plans.map(p => {
    const daysText = p.weekdays.split(',').map(d => dayNames[Number(d)] || d).join('、');
    const stLabel = p.status === 'active' ? '生效中' : p.status === 'paused' ? '已暂停' : '已结束';
    return '<article class="v2-card"><div class="v2-card-head"><div><h3>' + html(p.service_name) + ' · ' + html(withoutDemoLabel(p.elder_name)) + '</h3>' +
      '<p class="muted mt-3">每' + html(daysText) + ' ' + html(p.hour) + ' · ' + html(p.start_date) + ' 至 ' + html(p.end_date) + '</p></div>' +
      '<span class="tag-chip ' + (p.status === 'active' ? 'good' : 'warn') + '">' + stLabel + '</span></div>' +
      (p.note ? '<p class="m0">' + html(withoutDemoLabel(p.note)) + '</p>' : '') +
      '<p class="muted small-meta m0">已生成有效工单：<span data-plan-count>' + p.generated_count + '</span> 条 · 创建人：' + html(p.creator_name) + '</p>' +
      '<div class="form-actions">' +
      (p.status === 'active' ? '<button type="button" class="primary" data-plan-calendar="' + p.id + '" aria-haspopup="dialog">未来14天排期与请假</button>' +
        '<button type="button" class="quiet" data-ui="toggle-plan" data-plan-id="' + p.id + '" data-next-status="paused">暂停计划</button>' : '') +
      (p.status === 'paused' ? '<button type="button" class="primary" data-ui="toggle-plan" data-plan-id="' + p.id + '" data-next-status="active">恢复计划</button>' : '') +
      (p.status !== 'ended' ? '<button type="button" class="quiet danger-action" data-ui="toggle-plan" data-plan-id="' + p.id + '" data-next-status="ended">结束计划</button>' : '') +
      '</div></article>';
  }).join('') + '</div>' : '<p class="workspace-empty">暂无周期服务计划。</p>';

  const todayStr = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
  const nextMonthStr = new Date(Date.now() + 8 * 3600 * 1000 + 28 * 86400000).toISOString().slice(0, 10);

  workspaceFrame('plans', '周期服务计划',
    '为送餐、助洁、关爱探访等重复性需求建立固定周期，一键生成未来两周工单并自动标出冲突断档。',
    '<section class="panel"><h2>新建周期服务计划</h2><form id="plan-create-form"><div class="fields">' +
    elderField +
    '<label>服务项目<select name="service_id" required>' + stdServices.map(s => option(s.id, s.name)).join('') + '</select></label>' +
    '<label>固定上门时间<select name="hour">' + hours.map(h => option(h, h)).join('') + '</select></label>' +
    '<label>开始日期<input name="start_date" type="date" required value="' + todayStr + '"></label>' +
    '<label>结束日期<input name="end_date" type="date" required value="' + nextMonthStr + '"></label>' +
    '<div class="span"><span class="field-group-label">每周服务日（可多选）</span><div class="weekday-picker">' +
    [1, 2, 3, 4, 5, 6, 7].map(d => '<label><input type="checkbox" name="weekdays" value="' + d + '">' + dayNames[d] + '</label>').join('') +
    '</div></div>' +
    '<label class="span">固定说明备注<textarea name="note" rows="2" maxlength="180" placeholder="例如：少油少盐，送到门口敲两下门"></textarea></label>' +
    '</div><p class="error" role="alert" hidden></p><div class="form-actions centered-actions"><button class="primary">创建周期计划</button></div></form></section>' +
    '<section class="panel"><h2>已有周期计划（' + data.plans.length + '）</h2>' + planCards + '</section>'
  );
  for (const button of app.querySelectorAll('[data-plan-calendar]')) {
    const plan = data.plans.find(p => p.id === Number(button.dataset.planCalendar));
    button.onclick = () => openPlanCalendar(button, plan);
    if (plan.id === Number(openPlanId)) openPlanCalendar(button, plan, notice);
  }
}

function openPlanCalendar(opener, plan, notice = '') {
  const dialog = serviceDialog(opener, 'plan-calendar-dialog');
  dialog.dataset.planId = plan.id;
  dialog.innerHTML = '<header class="detail-head"><h2 id="plan-calendar-dialog-title">未来14天排期与请假</h2>' +
    closeServiceDialogButton + '</header><p class="muted">' + html(plan.service_name) + ' · ' + html(withoutDemoLabel(plan.elder_name)) + '</p>' +
    planCalendar(plan) + '<div class="form-actions centered-actions"><button type="button" class="primary" data-ui="generate-plan" data-plan-id="' +
    plan.id + '">生成工单</button></div><div role="status">' + notice + '</div>';
  showCareDialog(dialog);
}

function openReopenModal(opener, order) {
  const hours = Array.from({ length: 10 }, (_, i) => String(i + 8).padStart(2, '0') + ':00');
  const tomorrow = new Date(Date.now() + 8 * 3600 * 1000 + 86400000).toISOString().slice(0, 10);
  const dialog = openV2Dialog('复核重开 / 续办未完成事项',
    '<p class="muted">将基于 <strong>' + code(order.id) + '（' + html(order.service_name) + '）</strong> 生成一条高优先级续办单，并自动带入未完成事项。</p>' +
    '<form id="reopen-form" data-order-id="' + order.id + '"><div class="fields">' +
    '<label>续办日期<input name="date" type="date" required value="' + tomorrow + '"></label>' +
    '<label>开始时间<select name="hour">' + hours.map(h => option(h, h)).join('') + '</select></label>' +
    '<label class="span">未办妥说明或复核原因<textarea name="note" rows="3" required maxlength="180" placeholder="请说明哪些事项尚未完成或需要返工">' +
    html(order.pending_items || '') + '</textarea></label></div>' +
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">发起续办服务单</button></div></form>',
    opener
  );
  const form = dialog.querySelector('#reopen-form');
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(form));
    try {
      const nextOrder = await api('orders/' + order.id + '/reopen', { slot: f.date + 'T' + f.hour, note: f.note });
      dialog.close();
      current = nextOrder;
      action = null;
      detail(null, '已生成续办单 ' + code(nextOrder.id) + '。');
      toast('续办服务单已创建。');
    } catch (err) {
      showError(form, err.message);
    }
  });
}

function openPhoneFeedbackModal(opener, unreviewed) {
  if (!unreviewed || !unreviewed.length) {
    toast('当前没有待电话回访补录的已结单。');
    return;
  }
  const dialog = openV2Dialog('电话回访评价代录（覆盖非线上及未完成订单）',
    '<p class="muted">通过电话回访不会使用手机的老人或未完成/已取消订单家庭，补齐真实服务质量样本。</p>' +
    '<form id="phone-feedback-form"><div class="fields">' +
    '<label class="span">选择回访服务单<select name="order_id" required>' +
    unreviewed.map(o => option(o.id, code(o.id) + ' · ' + elderDisplayName(o) + ' · ' + o.service_name + '（' + (catalog.status[o.status] || o.status) + '）')).join('') +
    '</select></label>' +
    '<label>受访人身份<select name="reviewer_role">' + option('elder', '老人本人') + option('family', '家属') + '</select></label>' +
    '<label>回访满意度评分<select name="rating">' + [5, 4, 3, 2, 1].map(n => option(n, n + ' 分')).join('') + '</select></label>' +
    '<label class="span">电话回访记录<textarea name="comment" rows="3" required maxlength="500" placeholder="记录老人或家属口述的真实体验与建议"></textarea></label>' +
    '</div><p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">保存电话回访评价</button></div></form>',
    opener
  );
  const form = dialog.querySelector('#phone-feedback-form');
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(form));
    try {
      await api('feedback/phone', {
        order_id: Number(f.order_id), rating: Number(f.rating),
        reviewer_role: f.reviewer_role, comment: f.comment,
      });
      dialog.close();
      await feedbackList();
      toast('电话回访评价已补录。');
    } catch (err) {
      showError(form, err.message);
    }
  });
}

/* Global clicks for SOS, Care Mode, Speech, Public Guide/Verify */
document.addEventListener('click', event => {
  const speakBtn = event.target.closest('[data-speak]');
  if (speakBtn) {
    elderSpeech.speak(speakBtn.dataset.speak);
    return;
  }
  const verifyBtn = event.target.closest('[data-verify-code]');
  if (verifyBtn) {
    openPublicVerifyModal(verifyBtn, verifyBtn.dataset.verifyCode);
    return;
  }
  const globalBtn = event.target.closest('[data-global]');
  if (!globalBtn) return;
  switch (globalBtn.dataset.global) {
    case 'emergency': openEmergencyModal(globalBtn); break;
    case 'care-mode': careMode.toggle(user?.role); break;
    case 'public-guide': openPublicGuideModal(globalBtn); break;
    case 'public-verify': openPublicVerifyModal(globalBtn); break;
  }
});
