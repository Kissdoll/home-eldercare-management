let orderMode = 'orders';
const orderLists = {
  orders:{filters:{},page:1}, records:{filters:{},page:1}
};
let inboxFilters = {}, inboxPage = 1, inboxSelection = null, inboxArea = 'inbox';
let scheduleDay = '', scheduleWorker = '';

const terminalStatuses = ['closed','rejected','cancelled'];

function resetWorkspace() {
  orderMode = 'orders';
  for(const state of Object.values(orderLists)){
    state.filters={};
    state.page=1;
  }
  inboxFilters = {}; inboxPage = 1; inboxSelection = null; inboxArea = 'inbox';
  scheduleDay = ''; scheduleWorker = '';
}

function recordsLabel() {
  return user.role==='worker'?'服务记录':'预约记录';
}

function workspaceFrame(active, title, description, body, tools='', titleControl='') {
  const orderName = user.role==='worker' ? '我的任务' : '服务办理';
  const menu = [
    ['dashboard','工作台','⌂'],
    ...(user.role==='resident'?[['services','预约服务','＋']]:[]),
    ...(user.role!=='resident'?[['orders',orderName,'▤'],['schedule','日程排班','▦']]:[]),
    ...(user.role==='admin'?[['feedback','服务反馈','☆']]:[]),
    ...(user.role!=='admin'?[['inbox','沟通中心',lineIcon(
      '<path d="M5 4h10a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H7l-4 3V6a2 2 0 0 1 2-2z"/>'+
      '<path d="M8 8h4m-4 3h6m-3 6a2 2 0 0 0 2 2h4l4 2V11a2 2 0 0 0-1-1.7"/>')]]:[]),
    ['support','联系客服',lineIcon(
      '<path d="M4 12V10a8 8 0 0 1 16 0v6a4 4 0 0 1-4 4h-3"/>'+
      '<rect x="3" y="10" width="4" height="7" rx="2"/><rect x="17" y="10" width="4" height="7" rx="2"/>'+
      '<path d="M10 20h3"/>')],
    ['records',recordsLabel(),'◷'],
    ['profile','个人中心','♙']
  ];
  app.classList.add('workspace-shell');
  app.innerHTML = '<div class="workspace-layout" data-view="'+active+'"><nav class="side-menu" aria-label="功能导航">'+
    '<div class="side-role">'+html(roleLabels[user.role])+'</div>'+
    menu.map(([key,label,icon])=>'<button class="side-link" data-ui="'+key+'-view"'+
      (key===active?' aria-current="page"':'')+'><span class="side-icon" aria-hidden="true">'+icon+
      '</span><span>'+html(label)+'</span></button>').join('')+'</nav>'+
    '<div class="workspace-main">'+(title?'<div class="workspace-heading"><div>'+
      (titleControl?'<div class="workspace-title"><h1>'+html(title)+'</h1>'+titleControl+'</div>':'<h1>'+html(title)+'</h1>')+
      (description?'<p>'+html(description)+'</p>':'')+(tools?'<div class="heading-actions">'+tools+'</div>':'')+'</div>'+
      (active==='dashboard'?'<div class="dashboard-visual" aria-hidden="true"></div>':'')+'</div>':'')+body+'</div></div>';
}

function resetContent() {
  stopOrderChat();
  current = action = null;
}

function orderLink(order, from, label='查看详情') {
  const opensDialog=(from==='dashboard' && user.role!=='admin') || from==='inbox' || from==='support';
  return '<button type="button" class="text-button" data-order="'+order.id+'" data-from="'+from+
    '"'+(opensDialog?' aria-haspopup="dialog"':'')+
    ' aria-label="'+html(label+' '+code(order.id))+'">'+html(label)+'</button>';
}

function serviceChatAvailable(order) {
  return Boolean(order.worker_id) &&
    (user.role==='admin' || ['accepted','submitted','closed'].includes(order.status));
}

function chatLink(order) {
  return '<button type="button" class="text-button" data-ui="order-inbox" data-oid="'+order.id+
    '" data-worker-id="'+order.worker_id+'" aria-label="沟通 '+code(order.id)+'">沟通<span class="chat-badge" hidden></span></button>';
}

function formatDay(day) {
  return day ? html(day.replaceAll('-','/')) : '';
}

function scheduleDateShift(day, count) {
  const date = new Date(day+'T00:00:00Z');
  date.setUTCDate(date.getUTCDate()+count);
  return date.toISOString().slice(0,10);
}

function queueItems(items, from, empty='当前暂无待处理的服务单。') {
  return items.length?'<ul class="queue-list">'+items.map(o=>'<li><div class="queue-time">'+
    '<strong>'+html(o.slot.slice(11,16))+'</strong><span>'+html(o.slot.slice(5,10))+
    '</span></div><div class="queue-name"><strong>'+html(o.service_name)+'</strong><span>'+
    code(o.id)+' · '+html(o.elder_name)+(o.worker_name?' · '+html(o.worker_name):'')+
    '</span></div>'+statusPill(o.status)+orderLink(o,from)+'</li>').join('')+'</ul>':
    '<p class="workspace-empty">'+html(empty)+'</p>';
}

async function dashboard() {
  const request=++viewRequest;
  const data=await api('workspace');
  if (request!==viewRequest) return;
  resetContent();
  const count = key=>data.counts[key] || 0;
  const active = ['pending','approved','assigned','accepted','submitted'].reduce((sum,key)=>sum+count(key),0);
  const cards = user.role==='admin'
    ? [['待审核',count('pending'),'orders-view','pending'],['待派单',count('approved'),'orders-view','approved'],
       ['今日预约',data.today_total,'schedule-view'],['未履约',data.incomplete,'exception-view']]
    : user.role==='worker'
    ? [['待接单',count('assigned'),'orders-view','assigned'],['待上门',count('accepted'),'orders-view','accepted'],
       ['今日任务',data.today_total,'schedule-view'],['已完成',count('closed'),'records-view','closed']]
    : [['办理中',active,'orders-view'],['服务中',count('submitted'),'records-view','submitted'],
       ['已完成',count('closed'),'records-view','closed'],['今日预约',data.today_total,'today-orders']];
  const actions = user.role==='admin'
    ? [['打开排班','查看工作人员当天的上门安排和空闲时段。','schedule-view'],
       ['查看反馈','筛查居民评价并记录下一步跟进。','feedback-view']]
    : user.role==='resident'
    ? [['预约上门服务','选择服务项目、服务对象和预约时间。','services-view'],
       ['查看预约记录','查询预约进度、提交评价或发起再次预约。','records-view']]
    : [['查看日程','按时间查看自己的上门任务。','schedule-view'],
       ['查看'+recordsLabel(),'复核上门服务的进度和履约结果。','records-view']];
  const action = user.role==='resident'
    ? '<button class="primary" data-ui="services-view">预约服务</button>'
    : '<button class="primary" data-ui="schedule-view">查看日程</button>';
  workspaceFrame('dashboard',user.name+'，你好','今天 '+formatDay(data.today)+' · '+roleLabels[user.role],
    '<div class="summary-grid">'+cards.map(([label,n,view,state])=>'<button class="summary-card" data-ui="'+view+
      '"'+(state?' data-status="'+state+'"':'')+'><span>'+label+'</span><strong>'+n+
      '</strong><span class="summary-action" aria-hidden="true">›</span></button>').join('')+'</div>'+
    '<div class="dashboard-grid"><section class="panel"><div class="panel-heading"><h2>'+
    (user.role==='admin'?'优先待办':'近期服务')+
    '</h2><button class="text-button" data-ui="orders-view">查看全部</button></div>'+
    queueItems(data.queue,'dashboard')+'</section><section class="panel"><h2>常用操作</h2>'+
    [...actions,user.role==='admin'?['联系客服','回复居民和服务人员的消息。','support-view']:
      ['打开沟通中心','查看服务单对话和未读消息。','inbox-view']].map(([title,desc,view])=>
      '<button class="shortcut" data-ui="'+view+'"><strong>'+title+'</strong><span>'+desc+
      '</span></button>').join('')+'</section></div>',action);
}

function servicesNavigation() {
  return '<nav class="profile-tabs" aria-label="预约服务导航">'+
    '<button type="button" class="quiet" data-ui="services-view" aria-current="page">服务项目</button>'+
    '<button type="button" class="quiet" data-ui="records-view">我的预约记录</button></nav>';
}

function servicesView() {
  if (user.role!=='resident') return;
  ++viewRequest;
  resetContent();
  const cards = catalog.services.map(service=>'<button type="button" class="service-card" data-ui="book-service" data-service="'+
    service.id+'" aria-haspopup="dialog" aria-label="'+(service.custom?'其它，填写自定义服务需求':'预约'+html(service.name))+'"><strong class="service-card-title">'+html(service.name)+
    '</strong><span class="service-card-description">'+html(service.description)+'</span>'+
    '<span class="service-card-action">'+(service.custom?'填写服务需求':'预约'+html(service.name))+'</span></button>').join('');
  workspaceFrame('services','预约上门服务','请选择所需服务，并为已关联的服务对象提交申请。',
    servicesNavigation()+'<div class="service-search"><label>搜索服务项目<input type="search" id="service-search" '+
    'placeholder="例如：理发、家具维修" autocomplete="off" maxlength="60"></label></div>'+
    '<div class="service-grid">'+cards+'</div><p id="service-empty" class="panel workspace-empty" hidden>没有找到匹配的服务项目。</p>');
  const serviceCards=app.querySelectorAll('.service-card');
  const search=app.querySelector('#service-search');
  search.addEventListener('input',()=>{
    const value=search.value.trim().toLocaleLowerCase();
    let visible=false;
    serviceCards.forEach((card,index)=>{
      const service=catalog.services[index];
      card.hidden=!((service.name+' '+service.description).toLocaleLowerCase().includes(value));
      if(!card.hidden) visible=true;
    });
    app.querySelector('#service-empty').hidden=visible;
  });
}

function chatInitial(name) {
  return html(Array.from(name?.trim() || '人')[0]);
}

function renderInboxRows(data) {
  const list=rootInbox().querySelector('.inbox-results');
  const rows=data.threads;
  const active=document.activeElement?.dataset;
  const oldId=active?.inboxOid, oldThread=active?.threadKey;
  const markup=rows.length?rows.map(t=>{
    const selected=inboxSelection?.oid===t.order_id && inboxSelection?.key===t.thread_key;
    const contact=t.contact_name || t.label;
    return '<button type="button" class="inbox-item" data-ui="select-thread" data-inbox-oid="'+t.order_id+
      '" data-thread-key="'+html(t.thread_key)+'" data-contact="'+html(contact)+'" data-service-name="'+html(t.service_name)+
      '" aria-pressed="'+selected+'">'+'<span class="chat-avatar" aria-hidden="true">'+chatInitial(contact)+'</span>'+
      '<span class="inbox-entry"><span class="inbox-item-head"><strong>'+html(contact)+'</strong>'+
      (t.unread?'<span class="chat-badge">'+t.unread+' 条未读</span>':'')+'</span>'+
      '<span class="inbox-meta">'+code(t.order_id)+' · '+html(t.service_name)+'</span>'+
      '<span class="inbox-preview">'+html(t.preview || '暂无消息')+'</span></span></button>';
  }).join(''):'<p class="workspace-empty">没有符合条件的对话。</p>';
  if (list.dataset.rendered!==markup) {
    list.innerHTML=markup;
    list.dataset.rendered=markup;
    if (oldId) [...list.querySelectorAll('button')].find(x=>x.dataset.inboxOid===oldId &&
      x.dataset.threadKey===oldThread)?.focus({preventScroll:true});
  }
  const footer=rootInbox().querySelector('.inbox-pagination');
  footer.querySelector('span').textContent='共 '+data.total+' 个对话';
  footer.querySelector('[data-ui="inbox-prev"]').disabled=inboxPage<=1;
  footer.querySelector('[data-ui="inbox-next"]').disabled=inboxPage*20>=data.total;
}

function rootInbox() {
  return app.querySelector('.inbox-layout');
}

function watchChatList(parent, request, load, render) {
  let revision=0, polling=false;
  const isOpen=()=>request===viewRequest && parent.isConnected;
  async function refresh(){
    if(!isOpen()) return;
    const started=++revision;
    try {
      const data=await load();
      if(isOpen() && started===revision) render(data);
    } catch {
      // Keep the current list until the next successful refresh.
    }
  }
  const timer=setInterval(async ()=>{
    if(!isOpen()){clearInterval(timer);return;}
    if(polling || document.visibilityState!=='visible') return;
    polling=true;
    await refresh();
    polling=false;
  },5000);
  return refresh;
}

function setInboxConversation(selection, onRead) {
  stopOrderChat();
  const pane=rootInbox().querySelector('.inbox-conversation');
  if (!selection) {
    pane.innerHTML=inboxArea==='inbox'?
      '<section class="panel inbox-placeholder"><h2>暂无可显示的对话</h2></section>':
      '<section class="panel inbox-placeholder"><h2>选择一个对话</h2></section>';
    return;
  }
  pane.innerHTML=chatPanel({contact:selection.contact,subtitle:code(selection.oid)+' · '+selection.service,
    orderId:selection.oid,area:inboxArea});
  const chat=orderChat.mount(pane.querySelector('.chat-panel'),'orders/'+selection.oid+'/chat',{
    api,escape:html,openFirst:true,initialThread:selection.key,headingLabel:selection.contact,readOnOpen:true,onRead
  });
  stopOrderChat=chat.stop;
  return chat.readCurrent;
}

async function inboxView(orderId, key) {
  const support=inboxArea==='support';
  const path=support?'support/orders':'inbox';
  if(orderId) {
    inboxFilters={keyword:code(orderId),order_id:orderId};
    inboxPage=1;
    inboxSelection=null;
  }
  const request=++viewRequest;
  const data=await queryPage(path,inboxFilters,inboxPage);
  if(request!==viewRequest) return;
  resetContent();
  if(orderId || (!support && !inboxSelection)){
    const first=key ? data.threads.find(t=>t.thread_key===key) : data.threads[0];
    if(first) inboxSelection={oid:first.order_id,key:first.thread_key,
      contact:first.contact_name || first.label,service:first.service_name};
    else if(orderId) toast('当前服务单的对话暂不可用。');
  }
  workspaceFrame(inboxArea,support?'联系客服':'沟通中心',support?'':'查看居民与接单服务人员的对话。',
    (support?supportTabs('orders'):'')+'<div class="inbox-layout visit-inbox"><section class="panel inbox-sidebar"><form id="inbox-filter">'+
    '<label>查找对话<input name="keyword" maxlength="60" placeholder="搜索单号、服务或人员" value="'+html(inboxFilters.keyword||'')+
    '"></label><div class="inbox-filters"><label class="checkbox"><input type="checkbox" name="unread" value="1"'+
    (inboxFilters.unread?' checked':'')+'>只看未读</label><button class="quiet">查找</button></div>'+
    '<p class="error" hidden role="alert"></p></form><div class="inbox-results"></div>'+
    '<div class="inbox-pagination"><button class="quiet" data-ui="inbox-prev" aria-label="上一页对话">‹</button><span></span>'+
    '<button class="quiet" data-ui="inbox-next" aria-label="下一页对话">›</button></div></section>'+
    '<div class="inbox-conversation"></div></div>');
  renderInboxRows(data);
  const parent=rootInbox();
  const refreshRows=watchChatList(parent,request,()=>queryPage(path,inboxFilters,inboxPage),renderInboxRows);
  let readCurrent=setInboxConversation(inboxSelection,refreshRows);
  const results=parent.querySelector('.inbox-results');
  results.addEventListener('click',event=>{
    const button=event.target.closest('[data-ui="select-thread"]');
    if(!button) return;
    const {inboxOid,threadKey,contact,serviceName}=button.dataset;
    const oid=Number(inboxOid);
    if(inboxSelection?.oid===oid && inboxSelection.key===threadKey){
      readCurrent?.();
      return;
    }
    inboxSelection={oid,key:threadKey,contact,service:serviceName};
    for(const entry of results.querySelectorAll('.inbox-item')) entry.setAttribute('aria-pressed',entry===button);
    readCurrent=setInboxConversation(inboxSelection,refreshRows);
  });
}

function supportTabs(active) {
  return '<nav class="profile-tabs" aria-label="客服导航">'+
    '<button class="quiet" data-ui="support-view"'+(active==='general'?' aria-current="page"':'')+'>在线咨询</button>'+
    '<button class="quiet" data-ui="support-orders"'+(active==='orders'?' aria-current="page"':'')+'>服务单沟通</button></nav>';
}

function renderSupportAccounts(parent, accounts) {
  const list=parent.querySelector('.inbox-results');
  const selected=parent.querySelector('.support-conversation').dataset.accountId;
  const keyword=parent.querySelector('#support-search')?.value.trim().toLocaleLowerCase() || '';
  const markup=accounts.filter(item=>item.name.toLocaleLowerCase().includes(keyword)).map(item=>
    '<button type="button" class="inbox-item" data-ui="support-contact" data-support-id="'+item.id+
    '" data-contact="'+html(item.name)+'" aria-pressed="'+(selected===String(item.id))+'">'+
    '<span class="chat-avatar" aria-hidden="true">'+chatInitial(item.name)+'</span><span class="inbox-entry">'+
    '<span class="inbox-item-head"><strong>'+html(item.name)+'</strong>'+
    (item.unread?'<span class="chat-badge">'+item.unread+' 条未读</span>':'')+'</span>'+
    '<span class="inbox-preview">'+html(item.preview || '暂无消息')+'</span></span></button>').join('') ||
    '<p class="workspace-empty">'+(keyword?'没有找到匹配的联系人。':'暂无在线咨询。')+'</p>';
  if(list.dataset.rendered!==markup){
    const active=document.activeElement?.dataset.supportId;
    list.innerHTML=markup;
    list.dataset.rendered=markup;
    if(active) list.querySelector('[data-support-id="'+active+'"]')?.focus({preventScroll:true});
  }
}

async function supportView() {
  const request=++viewRequest;
  const admin=user.role==='admin';
  let accounts=await api('support/accounts');
  if(request!==viewRequest) return;
  resetContent();
  workspaceFrame('support','联系客服','',supportTabs('general')+
    '<div class="inbox-layout visit-inbox support-inbox"><section class="panel inbox-sidebar">'+
    (admin?'<label for="support-search">查找联系人</label><input id="support-search" type="search" maxlength="60" placeholder="输入联系人姓名">':
      '<h2>在线咨询</h2>')+'<div class="inbox-results"></div></section>'+
    '<div class="inbox-conversation support-conversation"><section class="panel inbox-placeholder">'+
    '<h2>暂无可显示的咨询</h2></section></div></div>');
  const parent=rootInbox();
  const pane=parent.querySelector('.support-conversation');
  const results=parent.querySelector('.inbox-results');
  let readCurrent;
  const refreshAccounts=watchChatList(parent,request,()=>api('support/accounts'),items=>{
    accounts=items;
    renderSupportAccounts(parent,accounts);
    if(!pane.dataset.accountId && accounts.length) openContact(accounts[0].id,accounts[0].name);
  });
  function openContact(accountId, name) {
    if(Number(pane.dataset.accountId)===accountId){
      readCurrent?.();
      return;
    }
    stopOrderChat();
    pane.dataset.accountId=accountId;
    for(const button of results.querySelectorAll('[data-support-id]')){
      button.setAttribute('aria-pressed',Number(button.dataset.supportId)===accountId);
    }
    pane.innerHTML=chatPanel({contact:name,subtitle:admin?'在线咨询':'社区上门服务咨询'});
    const chat=orderChat.mount(pane.querySelector('.chat-panel'),'support/'+accountId+'/chat',{
      api,escape:html,openFirst:true,initialThread:'general',headingLabel:name,readOnOpen:true,onRead:refreshAccounts
    });
    stopOrderChat=chat.stop;
    readCurrent=chat.readCurrent;
  }
  renderSupportAccounts(parent,accounts);
  if(accounts.length) openContact(accounts[0].id,accounts[0].name);
  parent.querySelector('#support-search')?.addEventListener('input',()=>renderSupportAccounts(parent,accounts));
  results.addEventListener('click',event=>{
    const button=event.target.closest('[data-support-id]');
    if(button) openContact(Number(button.dataset.supportId),button.dataset.contact);
  });
}

async function dailySchedule() {
  if(user.role==='resident') return;
  const request=++viewRequest;
  const params=new URLSearchParams();
  if(scheduleDay) params.set('day',scheduleDay);
  if(scheduleWorker) params.set('worker_id',scheduleWorker);
  const data=await api('schedule?'+params.toString());
  if(request!==viewRequest) return;
  resetContent();
  scheduleDay=data.day;
  const pending=data.orders.filter(o=>!o.worker_id);
  const booked=data.orders.filter(o=>o.worker_id);
  const hours=Array.from({length:10},(_,i)=>String(8+i).padStart(2,'0')+':00');
  const clock=hours.map(hour=>{
    const slot=booked.filter(o=>o.slot.slice(11)===hour);
    return '<li class="schedule-slot"><time>'+hour+'</time><div>'+
      (slot.length?slot.map(o=>'<div class="schedule-appointment"><div><strong>'+html(o.service_name)+'</strong><span>'+
        code(o.id)+' · '+html(o.elder_name)+' · '+html(o.worker_name)+'</span></div>'+statusPill(o.status)+
        orderLink(o,'schedule')+'</div>').join(''):'<span class="muted">暂无安排</span>')+'</div></li>';
  }).join('');
  const description=user.role==='admin'?'按预约日期查看安排。待审核或待派单的服务可从待安排列表进入办理。'
    :'按预约日期查看派给自己的任务和上门安排。';
  workspaceFrame('schedule','日程排班',description,
    '<section class="panel schedule-toolbar"><form id="schedule-form">'+
    '<div class="schedule-nav"><button type="button" class="quiet" data-ui="schedule-prev" aria-label="前一天">‹</button>'+
    '<label>预约日期<input type="date" required name="day" value="'+html(data.day)+'"></label>'+
    '<button type="button" class="quiet" data-ui="schedule-next" aria-label="后一天">›</button>'+
    '<button type="button" class="quiet" data-ui="schedule-today">今天</button></div>'+
    (user.role==='admin'?filterSelect('服务人员','worker_id',[option('','全部人员'),...catalogOptions(catalog.workers)]):'')+
    '<button class="primary">查看日程</button><p class="error" role="alert" hidden></p></form></section>'+
    '<div class="schedule-layout'+(user.role==='worker'?' solo':'')+'"><section class="panel"><h2>已安排 · '+booked.length+'</h2><ol class="schedule-clock">'+clock+
    '</ol></section>'+(user.role==='admin'?'<section class="panel"><h2>待安排 · '+pending.length+'</h2>'+
    queueItems(pending,'schedule','当日暂无待安排服务。')+'</section>':'')+'</div>');
  if(user.role==='admin') app.querySelector('#schedule-form').elements.worker_id.value=scheduleWorker;
}
