function profileNavigation(active) {
  const tabs = [
    ['profile','个人资料','profile-view'],
    ...(user.role==='resident'?[['elders','服务对象','elders-view']]:[]),
    ['records','查看'+recordsLabel(),'records-view']
  ];
  return '<nav class="profile-tabs" aria-label="个人中心导航">'+tabs.map(([key,label,view])=>
    '<button type="button" class="quiet" data-ui="'+view+'"'+(key===active?' aria-current="page"':'')+'>'+label+'</button>'
  ).join('')+'</nav>';
}

function renderAccount() {
  const name=html(user.name);
  const initial=html(Array.from(user.name.trim())[0] || '人');
  account.innerHTML='<span class="account-name">'+name+'</span>'+
    '<button type="button" class="account-avatar" data-ui="profile-view" aria-label="打开个人中心" title="打开个人中心">'+
    '<span aria-hidden="true">'+initial+'</span></button><button class="quiet" data-ui="logout">退出</button>';
}

function profileField(label, name, value, max, type, autocomplete, required=false) {
  return '<label>'+label+'<input type="'+type+'" name="'+name+'" value="'+html(value)+'" maxlength="'+max+'"'+
    ' autocomplete="'+autocomplete+'"'+(required?' required':'')+'></label>';
}

function profileSummary(profile) {
  const values = [
    ['姓名',profile.name],
    ['性别',profile.gender],
    ['年龄',profile.age == null ? '' : profile.age+' 岁'],
    ['账号',profile.username],
    ['电话号码',profile.phone],
    ['邮箱',profile.email]
  ];
  return '<h2>基本资料</h2><dl class="profile-details">'+values.map(([label,value])=>
    '<div><dt>'+label+'</dt><dd>'+html(value || '未填写')+'</dd></div>').join('')+'</dl>'+
    '<div class="profile-edit-action"><button class="primary" type="button" id="edit-profile">编辑资料</button></div>';
}

function openProfileDialog(opener, {title, formId, fields='', description='', confirm='确认', values={}, danger=false}) {
  const dialog=document.createElement('dialog');
  dialog.className='profile-editor';
  dialog.setAttribute('aria-labelledby',formId+'-title');
  dialog.innerHTML='<h2 id="'+formId+'-title">'+html(title)+'</h2>'+
    (description?'<p class="muted">'+html(description)+'</p>':'')+
    '<form id="'+formId+'"><div class="profile-editor-fields">'+fields+'</div>'+
    '<p class="error" role="alert" hidden></p><div class="form-actions">'+
    '<button class="primary'+(danger?' danger-action':'')+'" type="submit">'+html(confirm)+'</button>'+
    '<button class="quiet" type="button" data-dialog-cancel'+(danger?' autofocus':'')+'>取消</button></div></form>';
  for (const [name,value] of Object.entries(values)) dialog.querySelector('form').elements[name].value=value;
  const cancel=dialog.querySelector('[data-dialog-cancel]');
  cancel.onclick=()=>dialog.close();
  dialog.addEventListener('cancel',event=>{
    if (cancel.disabled) event.preventDefault();
  });
  dialog.addEventListener('close',()=>{
    dialog.remove();
    if (opener.isConnected) opener.focus();
  },{once:true});
  (opener.closest('.workspace-main') || app).append(dialog);
  dialog.showModal();
  return dialog.querySelector('form');
}

const profileGenders=['','男','女','其他','不便透露'];
const currentPasswordField='<label>当前密码<input name="current_password" type="password" required maxlength="96" autocomplete="current-password"></label>';
const newPasswordFields='<label>新密码<input name="new_password" type="password" required minlength="8" maxlength="96" autocomplete="new-password"></label>'+
  '<label>确认新密码<input name="confirm_password" type="password" required minlength="8" maxlength="96" autocomplete="new-password"></label>';

function openProfileEditor(profile, opener) {
  openProfileDialog(opener,{
    title:'编辑资料',formId:'profile-form',confirm:'保存修改',values:{gender:profile.gender},
    fields:profileField('姓名','name',profile.name,40,'text','name',true)+
      '<label>性别<select name="gender">'+profileGenders.map(value=>option(value,value || '未填写')).join('')+'</select></label>'+
      '<label>年龄<input type="number" name="age" min="0" max="150" step="1" value="'+html(profile.age)+'"></label>'+
      profileField('账号','username',profile.username,48,'text','username',true)+
      profileField('电话号码','phone',profile.phone,24,'tel','tel')+
      profileField('邮箱','email',profile.email,120,'email','email')
  });
}

function openAccountSettings(opener) {
  const dialog=document.createElement('dialog');
  dialog.className='profile-editor account-settings';
  dialog.setAttribute('aria-labelledby','account-settings-title');
  dialog.innerHTML='<header class="detail-head"><h2 id="account-settings-title">账号管理</h2>'+
    '<button class="quiet" type="button" data-settings-close autofocus>关闭</button></header><div class="profile-actions">'+
    '<button type="button" class="quiet" id="edit-password">修改密码</button>'+
    '<button type="button" class="quiet" id="issue-recovery">生成密码恢复码</button>'+
    '<button type="button" class="quiet" id="switch-account">切换账号</button>'+
    '<button type="button" class="quiet" data-ui="logout">退出登录</button></div>';
  dialog.querySelector('[data-settings-close]').onclick=()=>dialog.close();
  dialog.addEventListener('close',()=>{
    dialog.remove();
    if(opener.isConnected) opener.focus({preventScroll:true});
  },{once:true});

  const password=dialog.querySelector('#edit-password');
  password.onclick=()=>openProfileDialog(password,{
    title:'修改密码',formId:'password-form',description:'修改成功后，请使用新密码重新登录。',
    fields:currentPasswordField+newPasswordFields
  });

  const recovery=dialog.querySelector('#issue-recovery');
  recovery.onclick=()=>openProfileDialog(recovery,{
    title:'生成密码恢复码',formId:'recovery-form',confirm:'生成恢复码',
    description:'验证当前密码后生成恢复码。新恢复码生效后，旧码自动失效。',
    fields:currentPasswordField
  });

  const switchAccount=dialog.querySelector('#switch-account');
  switchAccount.onclick=()=>openProfileDialog(switchAccount,{
    title:'切换账号',formId:'switch-form',description:'验证通过后，将进入该账号的工作台。',
    fields:profileField('新登录账号','username','',48,'text','username',true)+
      profileField('该账号的密码','password','',96,'password','current-password',true)
  });
  opener.closest('.workspace-main').append(dialog);
  dialog.showModal();
}

function profileFrame(active, body) {
  const gear='<button class="quiet profile-settings-button" type="button" id="profile-settings" '+
    'aria-haspopup="dialog" aria-label="账号设置" title="账号设置">'+lineIcon(
      '<circle cx="12" cy="12" r="3"/><path d="m10 2-.5 2.5-2 .9L5 4.5 2.5 7l1 2.4-.9 2L.5 12v3l2.4.5.9 2-1 2.4L5 22l2.5-1 2 .9.5 2h4l.5-2 2-.9 2.5 1 2.2-2.1-1-2.4.9-2 2.4-.5v-3l-2.4-.6-.9-2 1-2.4L19 4.5l-2.5.9-2-.9L14 2z" transform="translate(1 0) scale(.92)"/>')+'</button>';
  workspaceFrame('profile','个人中心','',profileNavigation(active)+body,'',gear);
  const settings=app.querySelector('#profile-settings');
  settings.onclick=()=>openAccountSettings(settings);
}

function renderProfile(profile, focus=false) {
  profileFrame('profile','<div class="profile-content"><section class="panel">'+profileSummary(profile)+'</section></div>');
  const editor=app.querySelector('#edit-profile');
  editor.onclick=()=>openProfileEditor(profile,editor);
  if (focus) editor.focus();
}

function elderEditor(opener, elder={}) {
  const form=openProfileDialog(opener,{
    title:elder.id?'编辑服务对象':'添加服务对象',formId:'elder-form',confirm:'保存资料',values:{gender:elder.gender || ''},
    fields:'<div class="fields">'+
      profileField('真实姓名','full_name',elder.full_name,40,'text','off',true)+
      profileField('称呼','name',elder.name,40,'text','off')+
      profileField('与您的关系','relationship',elder.relationship,30,'text','off',true)+
      '<label>性别<select name="gender">'+profileGenders.map(value=>option(value,value || '未填写')).join('')+'</select></label>'+
      '<label>年龄<input type="number" name="age" min="0" max="150" step="1" value="'+html(elder.age)+'"></label>'+
      profileField('联系电话','phone',elder.phone,24,'tel','off')+
      '<div class="span">'+profileField('服务地址','address',elder.address,160,'text','off',true)+'</div>'+
      profileField('身份证号','identity_number',elder.identity_number,24,'text','off')+
      profileField('原单位','former_employer',elder.former_employer,120,'text','off')+
      profileField('婚姻状况','marital_status',elder.marital_status,30,'text','off')+
      profileField('子女所在地','children_location',elder.children_location,120,'text','off')+
      '<label class="span">身体状况<textarea name="health_status" rows="2" maxlength="500">'+html(elder.health_status)+'</textarea></label>'+
      '<label class="span">其他<textarea name="notes" rows="2" maxlength="500">'+html(elder.notes)+'</textarea></label></div>'
  });
  form.dataset.elderId=elder.id || '';
  form.closest('dialog').classList.add('elder-editor');
}

function elderDetailsSection(title, fields) {
  return '<section class="elder-detail-section"><h3>'+html(title)+'</h3><dl class="elder-detail-fields">'+
    fields.map(([label,value,wide])=>'<div'+(wide?' class="span"':'')+'><dt>'+html(label)+
      '</dt><dd>'+html(value || '未登记')+'</dd></div>').join('')+'</dl></section>';
}

async function openElderDetails(elder, opener) {
  const dialog=document.createElement('dialog');
  dialog.className='profile-editor elder-dialog';
  dialog.setAttribute('aria-labelledby','elder-dialog-title');
  dialog.innerHTML='<header class="elder-dialog-header"><div>'+
    '<h2 id="elder-dialog-title">'+html(elder.full_name || elder.name)+'</h2>'+
    '<p class="muted">服务对象资料</p></div>'+
    '<div class="elder-dialog-actions"><button type="button" class="primary" data-edit-elder aria-haspopup="dialog" disabled>编辑</button>'+
    '<button type="button" class="quiet danger-action" data-remove-elder aria-haspopup="dialog">删除</button>'+
    '<button type="button" class="quiet" data-elder-close autofocus>关闭</button></div></header>'+
    '<div class="elder-dialog-body">'+elderDetailsSection('基本资料',[
      ['称呼',elder.name],['与您的关系',elder.relationship],['性别',elder.gender],
      ['年龄',elder.age==null?'':elder.age+' 岁'],['联系电话',elder.phone,true],['服务地址',elder.address,true]
    ])+'<div class="elder-detail-extra" aria-busy="true">'+
    '<p class="muted" role="status">正在加载详细资料…</p></div></div>';
  dialog.querySelector('[data-elder-close]').onclick=()=>dialog.close();
  const remove=dialog.querySelector('[data-remove-elder]');
  remove.onclick=()=>{
    const form=openProfileDialog(remove,{
      title:'是否确认删除？',formId:'remove-elder-form',danger:true,
      description:'「'+(elder.full_name || elder.name)+'」将从您的服务对象和预约选项中移除。原服务单可在预约记录中查看。'
    });
    form.dataset.elderId=elder.id;
  };
  dialog.addEventListener('click',event=>{
    if (event.target===dialog) dialog.close();
  });
  dialog.addEventListener('close',()=>{
    dialog.remove();
    if (opener.isConnected) opener.focus({preventScroll:true});
  },{once:true});
  opener.closest('.workspace-main').append(dialog);
  dialog.showModal();

  const extra=dialog.querySelector('.elder-detail-extra');
  try {
    const details=await api('profile/elders/'+elder.id);
    if (!dialog.open || !dialog.isConnected) return;
    extra.innerHTML=elderDetailsSection('身份与家庭',[
      ['身份证号',details.identity_number],['原单位',details.former_employer],
      ['婚姻状况',details.marital_status],['子女所在地',details.children_location]
    ])+elderDetailsSection('身体状况与备注',[
      ['身体状况',details.health_status,true],['其他',details.notes,true]
    ]);
    const edit=dialog.querySelector('[data-edit-elder]');
    edit.onclick=()=>elderEditor(edit,{...elder,...details});
    edit.disabled=false;
  } catch (error) {
    if (dialog.open && dialog.isConnected) extra.querySelector('[role="status"]').textContent=error.message;
  } finally {
    extra.removeAttribute('aria-busy');
  }
}

const emptyElderList = '<section class="panel"><p class="workspace-empty">当前账号尚未关联服务对象。</p></section>';

function removeElderCard(id) {
  const card=app.querySelector('.elder-card[data-elder-id="'+id+'"]');
  if(!card) return;
  const grid=card.parentElement;
  const next=card.nextElementSibling || card.previousElementSibling;
  card.remove();
  if(!grid.childElementCount) grid.outerHTML=emptyElderList;
  (next || app.querySelector('#add-elder'))?.focus({preventScroll:true});
}

async function eldersView(focusId) {
  if(user.role!=='resident') return;
  const request=++viewRequest;
  const elders=await api('profile/elders');
  if(request!==viewRequest) return;
  resetContent();
  const cards=elders.map(elder=>{
    const name=elder.full_name || elder.name;
    const summary=[elder.gender,elder.age==null?'':elder.age+' 岁',elder.relationship].filter(Boolean).join(' · ');
    return '<button type="button" class="panel elder-card" data-elder-id="'+elder.id+'" aria-haspopup="dialog" '+
      'aria-label="查看'+html(name)+'的详细资料"><span class="elder-card-heading">'+
      '<span class="chat-avatar" aria-hidden="true">'+chatInitial(name)+'</span><span><strong>'+html(name)+'</strong>'+
      '<span class="elder-card-summary">'+html(summary)+'</span></span></span>'+
      '<span class="elder-card-address"><span>服务地址</span><span>'+html(elder.address || '未登记')+'</span></span>'+
      '<span class="elder-card-link">查看详情'+lineIcon('<path d="m9 6 6 6-6 6"/>')+'</span></button>';
  }).join('');
  profileFrame('elders','<div class="elder-list-heading"><h2>服务对象</h2>'+
    '<button type="button" class="primary" id="add-elder" aria-haspopup="dialog">添加服务对象</button></div>'+
    (cards?'<div class="elder-grid">'+cards+'</div>':emptyElderList));
  const add=app.querySelector('#add-elder');
  add.onclick=()=>elderEditor(add);
  app.querySelectorAll('[data-elder-id]').forEach((button,index)=>{
    button.onclick=()=>openElderDetails(elders[index],button);
  });
  if(focusId) app.querySelector('[data-elder-id="'+focusId+'"]')?.focus();
}

async function profileView() {
  const request=++viewRequest;
  const profile=await api('profile');
  if (request!==viewRequest) return;
  resetContent();
  renderProfile(profile);
}
