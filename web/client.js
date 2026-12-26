const app = document.querySelector('#app');
const account = document.querySelector('#account');
const notice = document.querySelector('#notice');
const roleLabels = {resident:'居民端',admin:'社区工作台',worker:'服务人员端'};
const eventLabels = {
  create:'提交申请', approve:'审核通过', reject:'审核驳回', assign:'派单',
  reassign:'改派', accept:'接单', decline:'退单', start:'开始服务', visit:'提交履约记录',
  confirm:'申请人确认', cancel:'取消申请', reschedule:'调整预约时间'
};
const outcomes = {completed:'已完成服务',failed:'未完成服务'};
let user, catalog, current, action, noticeTimer;
let feedbackFilters = {}, feedbackPage = 1, detailReturn = 'orders';
let closeCalendar = () => {};
let viewRequest = 0;
let stopOrderChat = () => {};
const html = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const option = (value,text) => '<option value="'+html(value)+'">'+html(text)+'</option>';
const code = id => 'YL-'+String(id).padStart(4,'0');
const localSlot = value => html(value?.replace('T',' ') ?? '');
const recordSlot = value => localSlot(value).replace(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2})(?::\d{2})?$/,'$1年$2月$3日 $4');
const timeStamp = value => value ? html(new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})) : '';
const statusPill = state => '<span class="pill '+html(state)+'">'+html(catalog.status[state])+'</span>';
const lineIcon = shapes => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '+
  'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'+shapes+'</svg>';

async function api(path, payload) {
  const request = globalThis.elderDemoRequest ?? fetch;
  const response = await request('/api/'+path, payload === undefined ? {} :
    {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || '服务暂不可用。');
  return body;
}
function toast(message) {
  clearTimeout(noticeTimer);
  notice.textContent = message;
  noticeTimer = setTimeout(() => notice.textContent = '', 3000);
}
function showError(form, message) {
  const output = form.querySelector('.error');
  output.textContent = message;
  output.hidden = false;
}
function login(username='') {
  resetContent();
  account.replaceChildren();
  app.classList.remove('workspace-shell');
  globalThis.elderDemo?.render(null);
  const demoNotice = globalThis.elderDemoRequest
    ? '<p class="muted">点击演示按钮进入服务台。可在顶部切换角色，刷新后保留本标签页的操作记录。</p>' : '';
  app.innerHTML = '<div class="login-layout"><div class="login-visual" aria-hidden="true"></div>'+
    '<section class="login"><p class="context">社区上门服务</p><h1>登录服务台</h1>'+
    '<p class="muted">查询申请进度，处理派单与履约记录。</p><form id="login-form">'+
    '<label>账号<input name="username" autocomplete="username" required maxlength="48" value="'+html(username)+'"></label>'+
    '<label>密码<input name="password" type="password" autocomplete="current-password" required maxlength="96"></label>'+
    '<p class="error" role="alert" hidden></p><button class="primary">登录</button></form>'+
    '<div class="login-account-actions"><button type="button" class="text-button" data-ui="register" aria-haspopup="dialog">注册账号</button>'+
    '<button type="button" class="text-button" data-ui="forgot-password" aria-haspopup="dialog">忘记密码</button></div>'+
    '<div class="demo-buttons"><button class="quiet" data-demo="resident">居民演示</button>'+
    '<button class="quiet" data-demo="admin">管理员演示</button>'+
    '<button class="quiet" data-demo="worker">服务人员演示</button></div>'+demoNotice+'</section></div>';
}

function openLoginAccountDialog(opener, register) {
  const username=profileField('账号','username',app.querySelector('#login-form [name="username"]').value,
    48,'text','username',true);
  openProfileDialog(opener,register?{
    title:'注册居民账号',formId:'register-form',confirm:'注册',
    description:'密码至少 8 个字符。注册成功后请保存密码恢复码。',
    fields:profileField('姓名','name','',40,'text','name',true)+username+newPasswordFields
  }:{
    title:'忘记密码',formId:'reset-password-form',confirm:'重置密码',
    description:'输入之前保存的密码恢复码，并设置新密码。',
    fields:username+'<label>密码恢复码<input name="recovery_code" required maxlength="64" '+
      'autocomplete="off" autocapitalize="none" spellcheck="false"></label>'+newPasswordFields
  });
}

function showRecoveryCode(dialog, title, recovery) {
  const loginForm=app.querySelector('#login-form');
  if(loginForm){
    loginForm.elements.username.value=recovery.username;
    loginForm.elements.password.value='';
  }
  dialog.setAttribute('aria-labelledby','recovery-code-title');
  dialog.innerHTML='<h2 id="recovery-code-title">'+html(title)+'</h2>'+
    '<p class="muted">请保存下面的恢复码。它只在此处显示，成功重置密码后将自动失效。</p>'+
    '<label>密码恢复码<textarea class="recovery-code" rows="2" readonly spellcheck="false">'+html(recovery.recovery_code)+'</textarea></label>'+
    '<p class="hint" role="status"></p><div class="form-actions">'+
    '<button type="button" class="quiet" data-copy-recovery>复制恢复码</button>'+
    '<button type="button" class="primary" data-finish-recovery>'+(loginForm?'返回登录':'完成')+'</button></div>';
  const codeField=dialog.querySelector('.recovery-code');
  const copy=dialog.querySelector('[data-copy-recovery]');
  copy.onclick=async ()=>{
    const status=dialog.querySelector('[role="status"]');
    try {
      await navigator.clipboard.writeText(codeField.value);
      status.textContent='恢复码已复制。';
    } catch {
      codeField.select();
      status.textContent='恢复码已选中，可手动复制。';
    }
  };
  dialog.querySelector('[data-finish-recovery]').onclick=()=>dialog.close();
  copy.focus();
}

function formCreate(elders) {
  const hours = Array.from({length:10},(_,i)=>String(i+8).padStart(2,'0')+':00');
  return '<form id="create-form">'+
    '<div class="fields"><label>服务对象<select name="elder_id" required>'+elders.map(elder=>
      option(elder.id,elder.full_name?.trim() || '姓名未登记（档案 '+elder.id+'）')).join('')+
    '</select></label><label>服务项目<select name="service_id" required>'+catalog.services.map(x=>option(x.id,x.name)).join('')+
    '</select></label><fieldset class="span custom-service-fields" hidden><legend>自定义服务</legend>'+
    '<label>服务名称<input name="custom_service_name" required maxlength="40" placeholder="例如：整理家庭相册"></label>'+
    '<label>具体需求<textarea name="custom_service_detail" rows="2" maxlength="240" placeholder="可以补充希望工作人员协助的事项"></textarea></label></fieldset>'+
    '<label>服务日期<input name="date" type="date" required></label><label>开始时间<select name="hour">'+hours.map(x=>option(x,x)).join('')+
    '</select></label><label class="span"><span>备注<span class="required-field" data-note-required hidden>（必填）</span></span>'+
    '<textarea name="note" rows="2" maxlength="180" placeholder="可填写申请说明"></textarea></label></div>'+
    '<p class="hint">每个时段为一小时，按北京时间。请勿填写证件号或医疗信息。</p>'+
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">提交申请</button></div></form>';
}

function serviceDialog(opener, className) {
  const dialog=document.createElement('dialog');
  dialog.className='profile-editor service-dialog '+className;
  dialog.setAttribute('aria-labelledby',className+'-title');
  dialog.addEventListener('cancel',event=>{
    if(dialog.hasAttribute('aria-busy')) event.preventDefault();
  });
  dialog.addEventListener('close',()=>{
    dialog.remove();
    if(opener.isConnected) opener.focus({preventScroll:true});
  },{once:true});
  opener.closest('.workspace-main').append(dialog);
  return dialog;
}

const closeServiceDialogButton = '<button type="button" class="quiet" data-ui="close-service-dialog" data-dialog-cancel autofocus>关闭</button>';

async function openBooking(opener, {service_id,elder_id,custom_service_name='',custom_service_detail=''}) {
  const dialog=serviceDialog(opener,'booking-dialog');
  dialog.innerHTML='<header class="detail-head"><h2 id="booking-dialog-title">新的服务申请</h2>'+
    closeServiceDialogButton+'</header><div class="booking-content"><p class="muted" role="status">正在加载服务对象…</p></div>';
  dialog.showModal();
  const content=dialog.querySelector('.booking-content');
  try {
    const elders=await api('profile/elders');
    if(!dialog.open || !dialog.isConnected) return;
    if(!elders.length){
      content.innerHTML='<p class="muted">请先添加服务对象，再提交预约。</p>'+
        '<div class="form-actions"><button type="button" class="primary" data-ui="elders-view">添加服务对象</button></div>';
      return;
    }
    content.innerHTML=formCreate(elders);
    const form=content.querySelector('form');
    const fields=form.elements;
    const custom=form.querySelector('.custom-service-fields');
    const requiredNote=form.querySelector('[data-note-required]');
    const updateCustomFields=()=>{
      const selected=catalog.services.find(service=>service.id===Number(fields.service_id.value));
      const isCustom=Boolean(selected?.custom);
      custom.hidden=custom.disabled=!isCustom;
      fields.note.required=isCustom;
      requiredNote.hidden=!isCustom;
      fields.note.placeholder=isCustom?'请填写备注':'可填写申请说明';
    };
    fields.service_id.value=String(service_id);
    if(elder_id && !elders.some(elder=>elder.id===elder_id)){
      fields.elder_id.insertAdjacentHTML('afterbegin',option('','请选择服务对象'));
      fields.elder_id.value='';
    } else if(elder_id) {
      fields.elder_id.value=String(elder_id);
    }
    fields.custom_service_name.value=custom_service_name;
    fields.custom_service_detail.value=custom_service_detail;
    fields.service_id.addEventListener('change',updateCustomFields);
    updateCustomFields();
  } catch(error) {
    if(dialog.open && dialog.isConnected) content.querySelector('p').textContent=error.message;
  }
}
function queryPage(path, filters, number) {
  const params = new URLSearchParams({page:number});
  for (const [key, value] of Object.entries(filters)) {
    if (value && key !== 'date_preset') params.set(key, value);
  }
  return api(path+'?'+params.toString());
}

function filterSelect(label, name, options) {
  return '<label>'+html(label)+'<select name="'+name+'" aria-label="'+html(label)+'">'+options.join('')+'</select></label>';
}

function catalogOptions(items) {
  return items.map(item => option(item.id,item.name));
}

function filterFooter(reset, label='筛选') {
  return '<p class="error span" role="alert" hidden></p><div class="filter-actions span">'+
    '<button type="button" class="quiet" data-ui="'+reset+'">重置</button>'+
    '<button class="primary">'+label+'</button></div>';
}

function updateUnread(button, count) {
  const badge = button.querySelector('.chat-badge');
  badge.hidden = !count;
  badge.textContent = count ? count+' 条未读' : '';
  button.setAttribute('aria-label','沟通 '+code(Number(button.dataset.oid))+(count?' '+badge.textContent:''));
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
      const unread = new Map(data.orders.map(order=>[order.id,order.contact_unread_messages]));
      for (const button of buttons) updateUnread(button, unread.get(Number(button.dataset.oid)) || 0);
    } catch {
      // The table stays usable while the next refresh retries.
    } finally {
      pending = false;
    }
  }, 7000);
}

function orderFilterForm(mode, timeLabel) {
  const records=mode==='records';
  return '<form id="filter-form" class="filter-grid order-filter" aria-label="服务单筛选">'+
    '<div class="order-filter-fields"><div class="appointment-filter" data-calendar>'+
    '<span class="filter-label" id="appointment-label">'+timeLabel+'</span>'+
    '<button class="quiet calendar-trigger" type="button" aria-haspopup="dialog" aria-expanded="false" aria-labelledby="appointment-label appointment-range">'+
    '<span class="calendar-size" aria-hidden="true">0000-00-00 至 0000-00-00</span>'+
    '<span id="appointment-range">全部时间</span><span class="calendar-chevron">'+
    lineIcon('<path d="m4 9 8 8 8-8"/>')+'</span></button>'+
    '<input name="start_date" type="hidden"><input name="end_date" type="hidden">'+
    '<input name="date_preset" type="hidden"><div class="calendar-panel" role="dialog" aria-label="选择'+timeLabel+'范围" hidden></div></div>'+
    '<div class="order-filter-selects">'+
    filterSelect('服务项目','service_id',[option('','全部项目'),...catalogOptions(catalog.services)])+
    filterSelect('服务人员安排','worker_id',[option('','全部安排'),option('unassigned','待安排'),...catalogOptions(catalog.workers)])+
    filterSelect('状态','status',[option('','全部状态'),...(records?[option('active','办理中')]:[]),
      ...Object.entries(catalog.status)
        .filter(([key])=>records || !terminalStatuses.includes(key)).map(([key,label])=>option(key,label))])+
    '</div></div>'+
    '<div class="order-filter-search"><label>搜索服务单<input name="keyword" maxlength="60" placeholder="输入单号、服务对象或项目"></label>'+
    filterFooter('reset-orders',records?'搜索':'筛选')+'</div></form>';
}

function fillFilters(id, values) {
  const form = document.getElementById(id);
  for (const field of form.querySelectorAll('select,input[name="keyword"]')) field.value = values[field.name] || '';
}

async function applyOrderFilters(form) {
  const mode=orderMode;
  const filters=Object.fromEntries(new FormData(form));
  const previous=orderLists[mode].filters;
  if(mode==='records'){
    if(filters.status==='active'){
      filters.bucket='active';
      delete filters.status;
    }
    if(filters.status==='closed' && previous.outcome==='failed') filters.outcome='failed';
  }
  const state=orderLists[mode]={filters,page:1};
  form.querySelector('.error').hidden=true;
  try {
    await list(mode);
  } catch(error) {
    if(form.isConnected && orderLists[mode]===state) showError(form,error.message);
  }
}

async function list(mode=orderMode) {
  const records=mode==='records';
  const residentRecords=records && user.role==='resident';
  const timeLabel=residentRecords?'服务时间':'预约时间';
  orderMode=mode;
  const state=orderLists[mode];
  const {filters,page:number}=state;
  const previousForm=records?app.querySelector('[data-view="records"] #filter-form'):null;
  const params=records?filters:{...filters,bucket:'active'};
  const request=++viewRequest;
  const data=await queryPage('orders',params,number);
  if(request!==viewRequest) return;
  resetContent();
  if(number>1 && !data.orders.length){
    state.page--;
    return list(mode);
  }
  const title=records?recordsLabel():user.role==='worker'?'我的任务':'服务办理';
  const subtitle=records?(filters.outcome==='failed'?'查看未履约的服务单。':'查看预约进度和服务详情。'):
    '查看仍在办理的服务单，可按服务日期、项目、人员和状态筛选。';
  const tools=residentRecords
    ? '<button class="primary" data-ui="services-view">预约服务</button>' : '';
  const tabs=[['','全部办理中'],...Object.entries(catalog.status).filter(([key])=>!terminalStatuses.includes(key))];
  const quick=records?'':'<div class="queue-tabs" role="group" aria-label="按状态快速筛选">'+
    tabs.map(([value,label])=>'<button class="quiet" data-ui="quick-status" data-status="'+value+
      '" aria-pressed="'+((filters.status||'')===value)+'">'+html(label)+'</button>').join('')+'</div>';
  const table='<div class="scroll order-table"><table><thead><tr><th scope="col">服务单</th><th scope="col">服务对象</th>'+
    '<th scope="col">'+timeLabel+'</th><th scope="col">状态</th><th scope="col">服务人员</th>'+
    '<th scope="col">操作</th></tr></thead><tbody>'+
    (data.orders.length?data.orders.map(o=>'<tr><td><strong>'+html(o.service_name)+'</strong><div class="muted row-code">'+
      code(o.id)+'</div></td><td>'+html(residentRecords?(o.elder_full_name || '姓名未登记'):o.elder_name)+
      '</td><td>'+(residentRecords?recordSlot(o.slot):localSlot(o.slot))+'</td><td>'+statusPill(o.status)+
      '</td><td>'+html(o.worker_name||'待安排')+'</td>'+
      '<td><div class="order-row-actions">'+orderLink(o,mode)+
      (!records && user.role!=='resident' && serviceChatAvailable(o)?chatLink(o):'')+'</div></td></tr>').join(''):
      '<tr><td colspan="6" class="muted">当前没有符合条件的服务单。</td></tr>')+'</tbody></table></div>';
  const pager='<div class="pager"><span>共 '+data.total+' 条</span><button class="quiet" data-ui="prev" '+
    (number<=1?'disabled':'')+'>上一页</button><button class="quiet" data-ui="next" '+
    (number*data.page_size>=data.total?'disabled':'')+'>下一页</button></div>';
  const focused=previousForm?.contains(document.activeElement)?document.activeElement:null;
  workspaceFrame(mode,title,subtitle,'<section class="panel">'+quick+orderFilterForm(mode,timeLabel)+table+pager+'</section>',tools);
  const unread = new Map(data.orders.map(order=>[order.id,order.contact_unread_messages]));
  for(const button of app.querySelectorAll('[data-ui="order-inbox"]')) updateUnread(button,unread.get(Number(button.dataset.oid)));
  watchOrderMessages(request,params,number);
  fillFilters('filter-form',records && filters.bucket==='active'?{...filters,status:'active'}:filters);
  const form=app.querySelector('#filter-form');
  const calendar=form.querySelector('[data-calendar]');
  const apply=()=>applyOrderFilters(form);
  closeCalendar=appointmentCalendar.mount(calendar,filters,records?apply:undefined);
  if(records) form.addEventListener('change',event=>{
    if(event.target.matches('select')) apply();
  });
  if(focused?.name) form.elements[focused.name]?.focus({preventScroll:true});
  else if(focused?.matches('.calendar-trigger')) calendar.querySelector('.calendar-trigger').focus({preventScroll:true});
}

function score(rating) {
  return '<span class="review-score"><span aria-hidden="true">'+
    '★'.repeat(rating)+'<span class="empty-stars">'+'★'.repeat(5-rating)+'</span></span>'+
    '<strong>'+rating+' / 5 分</strong></span>';
}

function residentReview(order) {
  if (order.review) {
    const review = order.review;
    return '<section class="panel"><h2>服务评价</h2>'+score(review.rating)+
      '<p class="review-comment">'+html(review.comment || '仅提交了评分。')+'</p>'+
      '<time class="muted" datetime="'+html(review.created_at)+'">'+timeStamp(review.created_at)+'</time></section>';
  }
  if (!order.can_review) return '';
  return '<section class="panel"><h2>评价本次服务</h2><form id="review-form">'+
    '<fieldset class="rating-field"><legend>满意度</legend><div class="rating-options">'+
    [1,2,3,4,5].map(value=>'<label><input type="radio" name="rating" value="'+value+'" required>'+
      '<span>'+value+' 分</span></label>').join('')+
    '</div></fieldset><label>评价与建议（选填）<textarea name="comment" rows="3" maxlength="500" '+
    'placeholder="可以说说服务做得好的地方，或你希望改进的事项"></textarea></label>'+
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">提交评价</button></div></form></section>';
}

function feedbackCard(review) {
  const states = Object.entries(catalog.followup_status);
  const followup = states.map(([key,label])=>'<option value="'+key+'"'+
    (key===review.followup_status?' selected':'')+'>'+label+'</option>').join('');
  return '<article class="feedback-card"><div class="feedback-card-head"><div>'+
    '<h3>'+html(review.service_name)+'</h3><p class="muted">'+code(review.order_id)+' · '+
    html(review.worker_name)+' · 预约 '+localSlot(review.slot)+'</p></div>'+
    '<span class="pill '+(review.followup_status==='pending'?'pending':'')+'">'+
    html(catalog.followup_status[review.followup_status])+'</span></div>'+
    score(review.rating)+'<p class="review-comment">'+html(review.comment || '居民仅提交了评分。')+'</p>'+
    '<div class="feedback-card-meta"><time class="muted" datetime="'+html(review.created_at)+'">'+
    timeStamp(review.created_at)+'</time><button class="text-button" data-order="'+review.order_id+
    '" data-from="feedback">查看服务单</button></div>'+
    '<details><summary>跟进记录</summary>'+
    '<form class="followup-form" data-order-id="'+review.order_id+'">'+
    '<label>跟进状态<select name="status">'+followup+'</select></label>'+
    '<label>改进或表扬记录<textarea name="note" rows="2" maxlength="500" '+
    'placeholder="记录回访、整改或值得推广的做法">'+html(review.followup_note)+'</textarea></label>'+
    (review.followed_at?'<p class="hint">最近更新 '+timeStamp(review.followed_at)+'</p>':'')+
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="primary">保存跟进</button></div></form>'+
    '</details></article>';
}

async function feedbackList() {
  const request = ++viewRequest;
  const data = await queryPage('feedback', feedbackFilters, feedbackPage);
  if (request !== viewRequest) return;
  if (feedbackPage > 1 && !data.reviews.length) {
    feedbackPage--;
    return feedbackList();
  }
  stopOrderChat();
  current = action = null;
  workspaceFrame('feedback','服务反馈','查看评价、跟进服务问题，并记录改进结果。',
    '<div class="stats">'+[['评价数',data.total],['平均评分',data.average===null?'—':data.average.toFixed(1)],
      ['3 分及以下',data.low_count],['未办结跟进',data.open_count]]
    .map(([label,value])=>'<div class="stat"><span>'+label+'</span><strong>'+value+'</strong></div>').join('')+'</div>'+
    '<section class="panel"><h2>服务反馈</h2><form id="feedback-filter" class="filter-grid" aria-label="服务反馈筛选">'+
    filterSelect('服务项目','service_id',[option('','全部项目'),...catalogOptions(catalog.services)])+
    filterSelect('服务人员','worker_id',[option('','全部人员'),...catalogOptions(catalog.workers)])+
    filterSelect('评分','rating',[option('','全部评分'),option('low','3 分及以下'),
      ...[5,4,3,2,1].map(n=>option(n,n+' 分'))])+
    filterSelect('跟进状态','followup',[option('','全部状态'),
      ...Object.entries(catalog.followup_status).map(([key,label])=>option(key,label))])+
    filterFooter('reset-feedback')+'</form>'+
    (data.reviews.length?'<div class="feedback-list">'+data.reviews.map(feedbackCard).join('')+'</div>':
      '<p class="muted empty-feedback">当前没有符合条件的居民评价。</p>')+
    '<div class="pager"><span>共 '+data.total+' 条</span><button class="quiet" data-ui="feedback-prev" '+
    (feedbackPage<=1?'disabled':'')+'>上一页</button><button class="quiet" data-ui="feedback-next" '+
    (feedbackPage*20>=data.total?'disabled':'')+'>下一页</button></div></section>');
  fillFilters('feedback-filter',feedbackFilters);
}
function actionForm() {
  if (!action) return '';
  const name = current.actions.find(x=>x.key===action).label;
  const worker = ['assign','reassign'].includes(action);
  const visit = action === 'visit';
  const reschedule = action === 'reschedule';
  const required = ['reject','reassign','decline','visit','reschedule'].includes(action);
  const hours = Array.from({length:10},(_,i)=>String(i+8).padStart(2,'0')+':00');
  const prompt=action==='start'?'到达服务地址后，确认开始本次服务。':action==='confirm'?
    (current.outcome==='failed'?'本次登记为未履约，确认后将结束服务单。':'请在本次上门服务结束后确认完成。'):'';
  return '<section class="panel"><h2>'+html(name)+'</h2>'+(prompt?'<p class="muted">'+html(prompt)+'</p>':'')+
    '<form id="action-form"><div class="fields">'+
    (worker ? '<label>服务人员<select name="worker_id" required>'+option('','请选择')+
      catalog.workers.filter(w=>w.id!==current.worker_id).map(w=>option(w.id,w.name)).join('')+'</select></label>' : '')+
    (visit ? '<label>履约结果<select name="outcome" required>'+option('','请选择')+
      Object.entries(outcomes).map(([k,v])=>option(k,v)).join('')+'</select></label>' : '')+
    (reschedule?'<label>新预约日期<input name="date" type="date" required value="'+html(current.slot.slice(0,10))+
      '"></label><label>新预约时间<select name="hour" required>'+hours.map(hour=>'<option'+
      (hour===current.slot.slice(11)?' selected':'')+'>'+hour+'</option>').join('')+'</select></label>':'')+
    '<label class="span">'+(visit?'履约记录':reschedule?'改约原因':required?'处理原因':'处理备注（选填）')+
    '<textarea name="note" rows="2" maxlength="240" '+(required?'required':'')+'></textarea></label></div>'+
    '<p class="error" role="alert" hidden></p><div class="form-actions"><button class="quiet" type="button" data-ui="cancel-action">返回</button>'+
    '<button class="primary">'+html(action==='confirm'?name:'确定'+name)+'</button></div></form></section>';
}
function chatPanel({contact,subtitle,orderId,area}) {
  const emojis=['😀','😊','👍','🙏','👌','❤️','🌷','🎉','🏠','✅','⏰','👋'];
  return '<section class="panel chat-panel visit-chat"><div class="chat-choices" hidden></div>'+
    '<p class="chat-prompt muted">正在加载联系人…</p><div class="chat-room" hidden>'+
    '<header class="visit-chat-header"><span class="chat-avatar" aria-hidden="true">'+chatInitial(contact)+'</span>'+
    '<div class="visit-chat-contact"><h2 class="chat-recipient">'+html(contact)+'</h2>'+
    '<p class="muted">'+html(subtitle)+'</p></div>'+
    (orderId?orderLink({id:orderId},area,'查看关联服务单'):'')+'</header>'+
    '<div class="chat-history" aria-label="聊天记录" tabindex="0">'+
    '<button class="quiet chat-older" type="button" hidden>查看更早消息</button>'+
    '<p class="chat-empty" hidden>还没有消息。</p><ol class="chat-entries"></ol></div>'+
    '<form class="chat-form"><div class="chat-attachment" hidden>'+
    '<img alt="待发送图片"><button type="button" class="quiet" data-chat-remove>移除图片</button></div>'+
    '<textarea aria-label="消息" name="body" rows="2" maxlength="1000" placeholder="输入消息…"></textarea>'+
    '<div class="chat-toolbar"><div class="chat-tools">'+
    '<button type="button" class="chat-icon-button" data-chat-emojis aria-label="表情" title="表情" '+
    'aria-expanded="false" aria-controls="chat-emoji-options">'+lineIcon(
      '<circle cx="12" cy="12" r="9"/><path d="M8 14a4.5 4.5 0 0 0 8 0M9 9.5h.01m5.99 0h.01"/>')+'</button>'+
    '<button type="button" class="chat-icon-button" data-chat-image aria-label="图片" title="图片">'+lineIcon(
      '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8" cy="9" r="1.25"/>'+
      '<path d="m3 16 4-4 3 3 5-5 6 6"/>')+'</button>'+
    '<input type="file" accept="image/jpeg,image/png,image/webp,image/gif" data-chat-file hidden></div>'+
    '<div class="chat-send-actions">'+
    '<button type="button" class="chat-icon-button" data-chat-voice aria-label="语音输入" '+
    'aria-pressed="false" title="语音输入">'+lineIcon(
      '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5.5 11v1a6.5 6.5 0 0 0 13 0v-1M12 18.5V22m-3 0h6"/>')+'</button>'+
    '<button type="submit" class="chat-icon-button chat-send" aria-label="发送" title="发送">'+lineIcon(
      '<path d="m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13"/>')+'</button></div></div>'+
    '<div class="chat-emoji-options" id="chat-emoji-options" aria-label="常用表情" hidden>'+
    emojis.map(emoji=>'<button type="button" class="quiet" data-emoji="'+emoji+'">'+emoji+'</button>').join('')+
    '</div></form></div><p class="chat-status" role="status"></p></section>';
}

function orderOverview(o, inDialog, message) {
  const serviceTime=user.role==='resident' && detailReturn==='records'
    ? ['服务时间',recordSlot(o.slot)] : ['预约时段',localSlot(o.slot)];
  const title=inDialog?'<h2 id="order-detail-dialog-title">'+html(o.service_name)+'</h2>':'<h1>'+html(o.service_name)+'</h1>';
  const exit=inDialog?closeServiceDialogButton:'<button class="quiet" data-ui="back">'+
    html(({feedback:'返回服务反馈',records:'返回'+recordsLabel(),inbox:'返回沟通中心',support:'返回联系客服',schedule:'返回日程排班',
      dashboard:'返回工作台'})[detailReturn] ||
      '返回服务列表')+'</button>';
  return '<div class="detail-head"><div><p class="context">服务单 '+code(o.id)+
    '</p>'+title+'</div>'+exit+'</div>'+
    '<p>'+statusPill(o.status)+'</p>'+
    (message?'<p class="detail-confirmation" role="status">'+html(message)+'</p>':'')+'<dl class="detail-data">'+
    [['服务对象',html(o.elder_name)],serviceTime,['服务人员',html(o.worker_name||'待安排')],
      ...(o.address?[['服务地址',html(o.address)]]:[]),
      ...(o.custom_service_detail?[['具体需求',html(o.custom_service_detail),true]]:[]),...(o.note?[['申请备注',html(o.note)]]:[]),
      ...(o.outcome?[['履约结果',html(outcomes[o.outcome])],['履约记录',html(o.visit_detail)]]:[])
    ].map(([k,v,wide])=>'<div'+(wide?' class="span order-custom-detail"':'')+'><dt>'+k+'</dt><dd>'+v+'</dd></div>').join('')+'</dl>'+
    '<div class="order-actions">'+o.actions.map(a=>'<button class="primary" data-action="'+html(a.key)+'">'+html(a.label)+'</button>').join('')+
    '<button class="quiet" data-ui="order-inbox" data-oid="'+o.id+'" data-worker-id="'+(o.worker_id??'')+'"'+(serviceChatAvailable(o)?'':' disabled')+'>'+
    (user.role==='worker'?'联系申请居民':'联系服务人员')+'</button>'+
    (!serviceChatAvailable(o) && user.role==='resident' && !terminalStatuses.includes(o.status)?
      '<span class="hint">服务人员接单后可联系。</span>':'')+
    (user.role==='resident' && terminalStatuses.includes(o.status)?'<button class="quiet" data-ui="rebook">再次预约</button>':'')+
    '</div>';
}

function orderTimeline(o) {
  return '<h2>处理记录</h2><ul class="timeline">'+o.events.map(e=>'<li><strong>'+
      html(eventLabels[e.action]||e.action)+'</strong> <small>'+html(e.actor_name)+' · '+timeStamp(e.happened_at)+
      '</small>'+(e.note?'<p>'+html(e.note)+'</p>':'')+'</li>').join('')+'</ul>';
}

function detail(dialog=app.querySelector('.order-detail-dialog[open]'), message='') {
  const o=current;
  const body='<section class="panel" id="order-overview">'+orderOverview(o,Boolean(dialog),message)+'</section>'+
    actionForm()+residentReview(o)+'<section class="panel">'+orderTimeline(o)+'</section>';
  if(dialog) dialog.innerHTML=body;
  else {
    stopOrderChat();
    workspaceFrame(detailReturn,'','',body);
  }
}

async function openOrderDialog(opener) {
  const dialog=serviceDialog(opener,'order-detail-dialog');
  const origin=opener.dataset.from;
  if(origin==='inbox' || origin==='support') dialog.classList.add('related-order-dialog');
  if(origin==='dashboard') dialog.addEventListener('close',()=>{
    if(dialog.dataset.updated && opener.isConnected) dashboard().catch(error=>toast(error.message));
  },{once:true});
  dialog.innerHTML='<header class="detail-head"><h2 id="order-detail-dialog-title">服务单详情</h2>'+
    closeServiceDialogButton+'</header><p class="muted" role="status">正在加载服务单…</p>';
  dialog.showModal();
  try {
    const order=await api('orders/'+opener.dataset.order);
    if(!dialog.open || !dialog.isConnected) return;
    current=order; detailReturn=origin; action=null;
    detail(dialog);
    dialog.querySelector('[data-dialog-cancel]').focus({preventScroll:true});
  } catch(error) {
    if(dialog.open && dialog.isConnected) dialog.querySelector('[role="status"]').textContent=error.message;
  }
}

async function returnToOrigin() {
  switch(detailReturn){
    case 'records': return list('records');
    case 'inbox':
    case 'support': return inboxView();
    case 'feedback': return feedbackList();
    case 'schedule': return dailySchedule();
    case 'dashboard': return dashboard();
    default: return list('orders');
  }
}

async function enter() {
  globalThis.elderDemo?.render(user);
  catalog=await api('catalog');
  feedbackFilters={}; feedbackPage=1;
  detailReturn='orders';
  resetWorkspace();
  renderAccount();
  await dashboard();
}
document.addEventListener('click', event=>{
  const button=event.target.closest('button:not(:disabled)');
  if(!button || button.hasAttribute('data-press')) return;
  button.setAttribute('data-press','');
  setTimeout(()=>button.removeAttribute('data-press'),320);
},true);

document.addEventListener('click', async event=>{
  if (!event.composedPath().some(node => node instanceof HTMLElement && node.hasAttribute('data-calendar'))) closeCalendar();
  const button = event.target.closest('button[data-ui],button[data-order],button[data-action],button[data-demo]');
  if (!button) return;
  if(button.closest('.service-dialog[aria-busy="true"]')) return;
  try {
    if (button.dataset.demo) {
      if(globalThis.elderDemo){
        await globalThis.elderDemo.select(button.dataset.demo);
        return;
      }
      const form=app.querySelector('#login-form');
      form.elements.username.value=button.dataset.demo;
      form.elements.password.value='Demo2027!';
      form.querySelector('button').focus();
      return;
    }
    if (button.dataset.order) {
      if(button.getAttribute('aria-haspopup')==='dialog'){
        await openOrderDialog(button);
        return;
      }
      const request = ++viewRequest;
      const order = await api('orders/'+button.dataset.order);
      if (request !== viewRequest || !button.isConnected) return;
      current = order; detailReturn = button.dataset.from || 'orders';
      action = null;
      detail();
      return;
    }
    if (button.dataset.action) {
      action = button.dataset.action; detail(); document.querySelector('#action-form').querySelector('select,textarea').focus(); return;
    }
    switch(button.dataset.ui) {
      case 'register': openLoginAccountDialog(button,true);break;
      case 'forgot-password': openLoginAccountDialog(button,false);break;
      case 'logout': ++viewRequest;await api('logout',{}); user=null;login();break;
      case 'profile-view': await profileView();break;
      case 'elders-view': await eldersView();break;
      case 'back': await returnToOrigin();break;
      case 'dashboard-view': await dashboard();break;
      case 'services-view': servicesView();break;
      case 'book-service': await openBooking(button,{service_id:Number(button.dataset.service)});break;
      case 'rebook': await openBooking(button,current);break;
      case 'close-service-dialog': button.closest('dialog').close();break;
      case 'orders-view': {
        const mode=user.role==='resident'?'records':'orders';
        orderLists[mode]={filters:mode==='records'?{bucket:'active'}:
          (button.dataset.status?{status:button.dataset.status}:{}),page:1};
        await list(mode);break;
      }
      case 'today-orders': {
        const summary=await api('workspace');
        orderLists.records={filters:{bucket:'active',start_date:summary.today,end_date:summary.today,date_preset:'今天'},page:1};
        await list('records');break;
      }
      case 'records-view':
        orderLists.records={filters:button.dataset.status?{status:button.dataset.status}:{},page:1};
        await list('records');break;
      case 'exception-view':
        orderLists.records={filters:{status:'closed',outcome:'failed'},page:1};await list('records');break;
      case 'quick-status': {
        const state=orderLists[orderMode];
        state.filters.status=button.dataset.status;
        state.page=1;
        await list();break;
      }
      case 'schedule-view': scheduleDay='';await dailySchedule();break;
      case 'schedule-prev': scheduleDay=scheduleDateShift(scheduleDay,-1);await dailySchedule();break;
      case 'schedule-next': scheduleDay=scheduleDateShift(scheduleDay,1);await dailySchedule();break;
      case 'schedule-today': scheduleDay='';await dailySchedule();break;
      case 'inbox-view':
      case 'support-orders':
        inboxArea=button.dataset.ui==='inbox-view'?'inbox':'support';
        inboxFilters={};inboxPage=1;inboxSelection=null;await inboxView();break;
      case 'support-view': await supportView();break;
      case 'order-inbox': {
        const area=user.role==='admin'?'support':'inbox';
        const oid=Number(button.dataset.oid);
        const key=(user.role==='admin'?'dispatch-':'visit-')+button.dataset.workerId;
        const orderDialog=button.closest('.order-detail-dialog');
        if(orderDialog && inboxArea===area && inboxSelection?.oid===oid && inboxSelection.key===key &&
            orderDialog.closest('.workspace-layout').dataset.view===area){
          orderDialog.close();
          break;
        }
        inboxArea=area;
        await inboxView(oid,key);
        break;
      }
      case 'inbox-prev': inboxPage--;await inboxView();break;
      case 'inbox-next': inboxPage++;await inboxView();break;
      case 'feedback-view': await feedbackList();break;
      case 'reset-orders':
        orderLists[orderMode]={filters:{},page:1};
        await list();break;
      case 'reset-feedback': feedbackFilters={};feedbackPage=1;await feedbackList();break;
      case 'feedback-prev': feedbackPage--;await feedbackList();break;
      case 'feedback-next': feedbackPage++;await feedbackList();break;
      case 'cancel-action': action=null;detail();break;
      case 'next':
        orderLists[orderMode].page++;
        await list();break;
      case 'prev':
        orderLists[orderMode].page--;
        await list();break;
    }
  } catch (err) {toast(err.message);}
});
app.addEventListener('submit', async event=>{
  event.preventDefault();
  const form=event.target;
  if(form.id==='filter-form'){
    await applyOrderFilters(form);
    return;
  }
  const fields=Object.fromEntries(new FormData(form));
  const submit=form.querySelector('button:not([type="button"])');
  const dialog=form.closest('.profile-editor');
  const cancel=dialog?.querySelector('[data-dialog-cancel]');
  const serviceModal=dialog?.classList.contains('service-dialog');
  if(submit.disabled || (serviceModal && dialog.hasAttribute('aria-busy'))) return;
  if(serviceModal) dialog.setAttribute('aria-busy','true');
  submit.disabled=true;
  if(cancel){
    cancel.disabled=true;
    form.querySelector('.error').hidden=true;
  }
  try {
    if(form.id==='inbox-filter'){
      inboxFilters=fields;inboxPage=1;inboxSelection=null;await inboxView();
    }
    if(form.id==='schedule-form'){
      scheduleDay=fields.day;scheduleWorker=fields.worker_id||'';await dailySchedule();
    }
    if(form.id==='feedback-filter'){
      feedbackFilters=fields;feedbackPage=1;await feedbackList();
    }
    if(form.id==='review-form'){
      const oid=current.id;
      const review=await api('orders/'+oid+'/review',{rating:Number(fields.rating),comment:fields.comment});
      if(current?.id===oid){
        current=review;
        detail(dialog,serviceModal?'评价已提交。':'');
      }
      if(!serviceModal) toast('评价已提交。');
    }
    if(form.classList.contains('followup-form')){
      await api('feedback/'+form.dataset.orderId,fields);
      if(form.isConnected) await feedbackList();
      toast('跟进记录已保存。');
    }
    if(form.id==='login-form' || form.id==='switch-form'){
      user=await api('login',fields);
      dialog?.close();
      await enter();
    }
    if(form.id==='register-form'){
      const recovery=await api('register',fields);
      showRecoveryCode(dialog,'注册成功',recovery);
    }
    if(form.id==='reset-password-form'){
      const recovery=await api('password/reset',fields);
      showRecoveryCode(dialog,'密码已重置',recovery);
    }
    if(form.id==='recovery-form'){
      const recovery=await api('profile/recovery',fields);
      showRecoveryCode(dialog,'新的密码恢复码',recovery);
    }
    if(form.id==='profile-form'){
      const updated=await api('profile',{...fields,age:fields.age===''?null:Number(fields.age)});
      if(user?.id===updated.id){user=updated;renderAccount();}
      if(dialog.isConnected){
        dialog.close();
        renderProfile(updated,true);
      }
      toast('资料已保存。');
    }
    if(form.id==='remove-elder-form'){
      const id=Number(form.dataset.elderId);
      await api('profile/elders/'+id+'/remove',{});
      if(dialog.isConnected){
        dialog.close();
        app.querySelector('.elder-dialog[open]')?.close();
        removeElderCard(id);
        toast('服务对象已删除。');
      }
    }
    if(form.id==='elder-form'){
      const id=form.dataset.elderId;
      const path='profile/elders'+(id?'/'+id:'');
      const saved=await api(path,{...fields,age:fields.age===''?null:Number(fields.age)});
      if(dialog.isConnected){
        dialog.close();
        app.querySelector('.elder-dialog[open]')?.close();
        try {
          await eldersView(saved.id);
          toast(id?'服务对象资料已保存。':'服务对象已添加。');
        } catch {
          toast('资料已保存。请重新打开服务对象查看。');
        }
      }
    }
    if(form.id==='password-form'){
      const username=user.username;
      await api('profile/password',fields);
      dialog.close();
      ++viewRequest;user=null;login(username);
      app.querySelector('#login-form [name="password"]').focus();
      toast('密码已更新。请使用新密码重新登录。');
    }
    if(form.id==='create-form'){
      const order=await api('orders',{
        elder_id:Number(fields.elder_id),service_id:Number(fields.service_id),slot:fields.date+'T'+fields.hour,note:fields.note,
        custom_service_name:fields.custom_service_name,custom_service_detail:fields.custom_service_detail
      });
      if(form.isConnected){
        dialog.close();
        current=order;action=null;
        orderLists.records={filters:{},page:1};
        detailReturn='records';detail(null);
        toast('申请已提交。');
      }
    }
    if(form.id==='action-form'){
      if(fields.worker_id)fields.worker_id=Number(fields.worker_id);
      if(action==='reschedule') fields.slot=fields.date+'T'+fields.hour;
      const result=await api('orders/'+current.id+'/'+action,fields);
      if(dialog?.classList.contains('order-detail-dialog')){
        dialog.dataset.updated='true';
        if(action==='decline'){
          dialog.close();
          if(detailReturn==='inbox' || detailReturn==='support'){
            inboxSelection=null;
            await inboxView();
          }
          toast('处理结果已保存。');
        } else {
          current=result;action=null;detail(dialog,'处理结果已保存。');
          dialog.querySelector('[data-dialog-cancel]').focus({preventScroll:true});
        }
      } else {
        if(action==='decline'){await list('orders');}else{current=result;action=null;detail();}
        toast('处理结果已保存。');
      }
    }
  } catch(err){showError(form,err.message);}
  finally{
    submit.disabled=false;
    if(cancel) cancel.disabled=false;
    if(serviceModal) dialog.removeAttribute('aria-busy');
  }
});
api('session').then(result=>{user=result;return user?enter():login();}).catch(err=>{
  app.textContent=err.message;
});
