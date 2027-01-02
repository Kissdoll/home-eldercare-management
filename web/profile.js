function profileNavigation(active) {
  if (user.role === 'worker') return '';
  if (isResidentRole(user.role)) return active==='profile'?'':profileBack();
  const tabs = [
    ['profile', '个人资料', 'profile-view'],
    ...(user.role === 'family' ? [['elders', '家人档案与授权', 'elders-view']] : []),
    ['records', '查看' + recordsLabel(), 'records-view']
  ];
  return '<nav class="profile-tabs" aria-label="个人中心导航">' + tabs.map(([key, label, view]) =>
    '<button type="button" class="quiet" data-ui="' + view + '"' + (key === active ? ' aria-current="page"' : '') + '>' + label + '</button>'
  ).join('') + '</nav>';
}

function renderAccount() {
  const name = html(user.name);
  const initial = html(Array.from(user.name.trim())[0] || '人');
  account.innerHTML = '<span class="account-name">' + name + ' · ' + html(roleLabels[user.role]) + '</span>' +
    '<button type="button" class="account-avatar" data-ui="profile-view" aria-label="打开个人中心" title="打开个人中心">' +
    '<span aria-hidden="true">' + initial + '</span></button><button class="quiet" data-ui="logout">退出登录</button>';
}

function profileField(label, name, value, max, type, autocomplete, required = false) {
  return '<label>' + label + '<input type="' + type + '" name="' + name + '" value="' + html(value) + '" maxlength="' + max + '"' +
    ' autocomplete="' + autocomplete + '"' + (required ? ' required' : '') + '></label>';
}

function profileValues(profile, detailed = false) {
  return [
    ['姓名', profile.name],
    ['身份角色', roleLabels[profile.role] || profile.role],
    ['性别', profile.gender],
    ['年龄', profile.age == null ? '' : profile.age + ' 岁'],
    ['账号', profile.username],
    ...(profile.role === 'admin' ? [['工号', profile.employee_number]] : []),
    ...(profile.role !== 'family' || detailed ? [['电话号码', formatPhone(profile.phone)]] : []),
    ...(profile.role !== 'elder' && (profile.role !== 'family' || detailed) ? [['邮箱', profile.email]] : []),
    ...(profile.role === 'family' ? [['居住地', profile.residence]] : []),
    ...(profile.role === 'family' && detailed ? [
      ['身份证号', profile.identity_number], ['婚姻状况', profile.marital_status],
      ['认证状态', identityStatusLabel(profile.identity_status)],
      ['提交认证时间', timeStamp(profile.submitted_at)], ['核验时间', timeStamp(profile.reviewed_at)],
    ] : []),
    ...(profile.role === 'elder' ? [['服务地址', profile.address], ['所在片区', profile.zone]] : []),
  ];
}

function profileDetailsList(values) {
  return '<dl class="profile-details">' + values.map(([label, value]) =>
    '<div><dt>' + label + '</dt><dd>' + html(value || '未填写') + '</dd></div>').join('') + '</dl>';
}

function openFamilyProfileDetails(profile, opener) {
  const dialog = serviceDialog(opener, 'family-profile-dialog');
  dialog.innerHTML = '<header class="detail-head"><h2 id="family-profile-dialog-title">资料详情</h2>' +
    closeServiceDialogButton + '</header>' + profileDetailsList(profileValues(profile, true)) +
    '<div class="form-actions"><button type="button" class="primary">编辑资料</button></div>';
  dialog.querySelector('.primary').onclick = event => openProfileEditor(profile, event.currentTarget).catch(err => toast(err.message));
  showCareDialog(dialog);
}

function profileSummary(profile) {
  let extra = '';
  if (profile.role === 'worker' && profile.worker_profile) {
    const wp = profile.worker_profile;
    extra = '<section class="panel"><h2>上岗资质与服务技能</h2><dl class="profile-details">' +
      [['服务片区', wp.zone], ['资质证书', wp.certificate_info], ['有效期至', wp.cert_valid_until],
        ['技能标签', wp.skills], ['每日接单上限', (wp.max_daily_orders || 6) + ' 单']].map(([l, v]) =>
        '<div><dt>' + l + '</dt><dd>' + html(v || '未登记') + '</dd></div>').join('') + '</dl></section>';
  }
  const certification = profile.role === 'family' ? '<div class="identity-status-row"><span class="tag-chip ' +
    (profile.identity_status === 'verified' ? 'good' : 'warn') + '">' + identityStatusLabel(profile.identity_status) + '</span> <span class="muted">' +
    html(profile.identity_status === 'verified' ? '已通过社区管理员核验' : profile.identity_status === 'pending' ? '资料已提交，等待社区管理员审核。' : '请在资料详情中补充认证信息。') + '</span></div>' : '';
  return '<section class="panel"><h2>' + (profile.role === 'elder' ? '我的资料' : '基本资料') + '</h2>' + certification + profileDetailsList(profileValues(profile)) +
    '<div class="profile-edit-action"><button class="primary" type="button" id="edit-profile">' +
    (profile.role === 'family' ? '查看详情' : '编辑资料') + '</button></div></section>' + extra;
}

function openProfileDialog(opener, { title, formId, fields = '', description = '', confirm = '确认', values = {}, danger = false }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'profile-editor';
  dialog.setAttribute('aria-labelledby', formId + '-title');
  dialog.innerHTML = '<h2 id="' + formId + '-title">' + html(title) + '</h2>' +
    (description ? '<p class="muted">' + html(description) + '</p>' : '') +
    '<form id="' + formId + '"><div class="profile-editor-fields">' + fields + '</div>' +
    '<p class="error" role="alert" hidden></p><div class="form-actions">' +
    '<button class="primary' + (danger ? ' danger-action' : '') + '" type="submit">' + html(confirm) + '</button>' +
    '<button class="care-layer-close" type="button" aria-label="关闭" title="关闭" data-dialog-cancel' + (danger ? ' autofocus' : '') + '>×</button></div></form>';
  for (const [name, value] of Object.entries(values)) {
    if (dialog.querySelector('form').elements[name]) dialog.querySelector('form').elements[name].value = value;
  }
  const cancel = dialog.querySelector('[data-dialog-cancel]');
  cancel.onclick = () => dialog.close();
  dialog.addEventListener('cancel', event => {
    if (cancel.disabled) event.preventDefault();
  });
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (opener.isConnected) opener.focus({ preventScroll:true });
  }, { once: true });
  (opener.closest('.workspace-main') || app).append(dialog);
  showCareDialog(dialog);
  return dialog.querySelector('form');
}

const profileGenders = ['', '男', '女', '其他', '不便透露'];
const currentPasswordField = '<label>当前密码<input name="current_password" type="password" required maxlength="96" autocomplete="current-password"></label>';
const newPasswordFields = '<label>新密码<input name="new_password" type="password" required minlength="8" maxlength="96" autocomplete="new-password"></label>' +
  '<label>确认新密码<input name="confirm_password" type="password" required minlength="8" maxlength="96" autocomplete="new-password"></label>';

const familyMaritalStatuses = ['未婚','已婚','离异','丧偶','其他','不便透露'];
function identityStatusLabel(status) { return ({ incomplete:'待完善认证', pending:'待社区核验', verified:'已认证' })[status] || '待完善认证'; }

async function openProfileEditor(profile, opener) {
  const privateInfo = profile.role === 'elder' ? await api('profile/elder-private') : null;
  if (!opener.isConnected) return;
  const maritalStatus = privateInfo?.marital_status || profile.marital_status || '';
  const maritalField = '<label>婚姻状况<select name="marital_status">' +
    ['', ...new Set([...familyMaritalStatuses, maritalStatus].filter(Boolean))]
      .map(value => option(value, value || '请选择')).join('') + '</select></label>';
  const form = openProfileDialog(opener, {
    title: '编辑资料', formId: 'profile-form', confirm: profile.role === 'family' ? '保存并提交认证' : '保存修改', description: profile.role === 'family' ? '由社区管理员人工认证，未接入外部实名服务。请勿在课程公开演示中输入真实身份证号。' : '', values: { gender: profile.gender, marital_status: maritalStatus },
    fields: profileField('姓名', 'name', profile.name, 40, 'text', 'name', true) +
      '<label>性别<select name="gender">' + profileGenders.map(value => option(value, value || '未填写')).join('') + '</select></label>' +
      '<label>年龄<input type="number" name="age" min="0" max="150" step="1" value="' + html(profile.age) + '"></label>' +
      profileField('账号', 'username', profile.username, 48, 'text', 'username', true) +
      profileField('电话号码', 'phone', profile.phone, 24, 'tel', 'tel') +
      profileField('邮箱', 'email', profile.email, 120, 'email', 'email') +
      (profile.role === 'family' ? '<details class="extra-profile"><summary>按需补录家属认证资料</summary>'+profileField('身份证号', 'identity_number', profile.identity_number, 18, 'text', 'off') +
        profileField('居住地', 'residence', profile.residence, 160, 'text', 'street-address') +
        maritalField + '</details>' : '') +
      (profile.role === 'elder' ? profileField('居住服务地址', 'address', profile.address, 160, 'text', 'street-address', true) +
        profileField('所属片区', 'zone', profile.zone || '长青片区', 40, 'text', 'off') +
        '<fieldset class="span elder-private-fields"><legend>详细资料</legend>' +
        profileField('身份证号', 'identity_number', privateInfo.identity_number, 18, 'text', 'off') +
        maritalField +
        (privateInfo.identity_photo ? '<img class="elder-id-preview" alt="已保存的身份证正面照片">' +
          '<label class="checkbox-inline"><input type="checkbox" name="remove_identity_photo">删除已保存的照片</label>' : '') +
        '<label>身份证正面照片<input name="identity_photo" type="file" accept="image/jpeg,image/png,image/webp"></label>' +
        '<p class="muted">请勿在课程公开演示中上传真实身份证照片。</p></fieldset>' :
        profile.role === 'admin' ? '<label>工号<input value="' + html(profile.employee_number) + '" readonly></label>' : '')
  });
  if (privateInfo?.identity_photo) {
    const jpeg = Uint8Array.from(atob(privateInfo.identity_photo), char => char.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([jpeg], {type: 'image/jpeg'}));
    form.querySelector('.elder-id-preview').src = url;
    form.closest('dialog').addEventListener('close', () => URL.revokeObjectURL(url), {once: true});
  }
}

function openAccountSettings(opener) {
  const dialog = document.createElement('dialog');
  dialog.className = 'profile-editor account-settings';
  dialog.setAttribute('aria-labelledby', 'account-settings-title');
  dialog.innerHTML = '<header class="detail-head"><h2 id="account-settings-title">账号管理</h2>' +
    '<button class="care-layer-close" type="button" aria-label="关闭" title="关闭" data-settings-close autofocus>×</button></header><div class="profile-actions">' +
    '<button type="button" class="quiet" id="edit-password">修改密码</button>' +
    '<button type="button" class="quiet" id="issue-recovery">生成密码恢复码</button>' +
    '<button type="button" class="quiet" id="switch-account">切换账号</button>' +
    '<button type="button" class="quiet" data-ui="logout">退出登录</button></div>';
  dialog.querySelector('[data-settings-close]').onclick = () => dialog.close();
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (opener.isConnected) opener.focus({ preventScroll: true });
  }, { once: true });

  const password = dialog.querySelector('#edit-password');
  password.onclick = () => openProfileDialog(password, {
    title: '修改密码', formId: 'password-form', description: '修改成功后，请使用新密码重新登录。',
    fields: currentPasswordField + newPasswordFields
  });

  const recovery = dialog.querySelector('#issue-recovery');
  recovery.onclick = () => openProfileDialog(recovery, {
    title: '生成密码恢复码', formId: 'recovery-form', confirm: '生成恢复码',
    description: '验证当前密码后生成恢复码。新恢复码生效后，旧码自动失效。',
    fields: currentPasswordField
  });

  const switchAccount = dialog.querySelector('#switch-account');
  switchAccount.onclick = () => openProfileDialog(switchAccount, {
    title: '切换账号', formId: 'switch-form', description: '验证通过后，将进入该账号的工作台。',
    fields: profileField('新登录账号', 'username', '', 48, 'text', 'username', true) +
      profileField('该账号的密码', 'password', '', 96, 'password', 'current-password', true)
  });
  opener.closest('.workspace-main').append(dialog);
  showCareDialog(dialog);
}

function profileFrame(active, body) {
  const gear = '<button class="quiet profile-settings-button" type="button" id="profile-settings" ' +
    'aria-haspopup="dialog" aria-label="账号设置" title="账号设置">' + lineIcon(
      '<circle cx="12" cy="12" r="3"/><path d="m10 2-.5 2.5-2 .9L5 4.5 2.5 7l1 2.4-.9 2L.5 12v3l2.4.5.9 2-1 2.4L5 22l2.5-1 2 .9.5 2h4l.5-2 2-.9 2.5 1 2.2-2.1-1-2.4.9-2 2.4-.5v-3l-2.4-.6-.9-2 1-2.4L19 4.5l-2.5.9-2-.9L14 2z" transform="translate(1 0) scale(.92)"/>') + '</button>';
  workspaceFrame(active === 'elders' ? 'elders' : 'profile', '个人中心', '', profileNavigation(active) + body, '', gear);
  const settings = app.querySelector('#profile-settings');
  settings.insertAdjacentText('beforeend','账号与密码设置');
  settings.setAttribute('aria-label','账号与密码设置');
  if(isResidentRole(user.role))settings.insertAdjacentHTML('afterend','<button type="button" class="quiet" data-care="audit">安全卡查看记录</button>');
  settings.onclick = () => openAccountSettings(settings);
}

function renderProfile(profile, focus = false, activity = null) {
  profileFrame('profile', '<div class="profile-content">' + profileSummary(profile) +
    (activity ? adminActivityPreview(activity) : '') + '</div>');
  const editor = app.querySelector('#edit-profile');
  editor.onclick = () => openProfileEditor(profile, editor);
  if (focus) editor.focus();
}

const familyRelationships = [
  ['亲属关系', ['子女','配偶','孙子女','父母','兄弟姐妹','其他亲属']],
  ['非血缘关系 / 受托协助', ['社区工作人员','邻居','朋友','朋友的子女','受托照护人','志愿者','其他非亲属']]
];
function relationshipFields(value='', wide=false, label='您与老人的关系（不限制血缘）') {
  const groups = familyRelationships.map(([name, items]) => '<optgroup label="' + html(name) + '">' + items.map(v => option(v,v)).join('') + '</optgroup>').join('');
  const known = familyRelationships.flatMap(x=>x[1]).includes(value);
  return '<label' + (wide?' class="span"':'') + '>' + html(label) + '<select name="relationship_choice" required>' +
    option('', '请选择关系') + groups + option('custom','自定义关系（含其他亲友）') + '</select></label>' +
    '<label' + (wide?' class="span"':'') + ' data-relationship-custom hidden>请说明关系<input name="relationship_custom" maxlength="30" value="' + html(!known ? value : '') + '" placeholder="例如：社区委托志愿者"></label>';
}
function mountRelationship(form, value='') {
  const select=form.elements.relationship_choice, custom=form.elements.relationship_custom;
  const known=familyRelationships.flatMap(x=>x[1]).includes(value);
  select.value = known ? value : value ? 'custom' : '';
  function sync() {
    const shown=select.value==='custom';
    custom.closest('label').hidden=!shown;
    custom.disabled=!shown; custom.required=shown;
  }
  select.addEventListener('change',sync); sync();
}
function relationshipPayload(form, fields) {
  const relationship=fields.relationship_choice==='custom' ? fields.relationship_custom?.trim() : fields.relationship_choice;
  if (!relationship) throw new Error('请填写您与老人的真实关系。');
  const {relationship_choice,relationship_custom,...rest}=fields;
  return {...rest, relationship};
}

function consentEvidenceHtml() { return '<fieldset class="span consent-evidence"><legend>老人本人同意凭证（必填，二选一）</legend>' +
  '<p class="muted">请由老人本人自愿确认：同意本申请人为其代办养老服务，并在授权范围内查看相关资料。凭证仅供社区管理员核验，核验通过后授权才生效。</p>' +
  '<label>凭证方式<select name="evidence_kind">' + option('signature','手写电子签名') + option('video','老人同意视频') + '</select></label>' +
  '<div data-evidence-signature><p class="muted">请老人本人使用鼠标、触控笔或手指在下方签名。</p><canvas class="consent-signature" width="640" height="200" aria-label="老人手写电子签名区"></canvas><button type="button" class="quiet" data-signature-clear>清空重签</button></div>' +
  '<div data-evidence-video hidden><p class="muted">请录制老人本人清楚表达同意的视频（建议 10–30 秒，最大 8 MB）。如浏览器不支持录制，可上传已录制好的 MP4 / WebM 文件。</p>' +
  '<div class="flex-wrap-8"><button type="button" class="quiet" data-record-video>开始录制</button><button type="button" class="quiet" data-stop-video disabled>结束录制</button></div>' +
  '<label>上传同意视频<input type="file" accept="video/mp4,video/webm" data-video-file></label><video class="consent-preview" controls playsinline hidden></video><p class="muted" data-video-status role="status"></p></div>' +
  '<label class="checkbox-inline"><input type="checkbox" name="consent_confirm" required> 我确认凭证由老人本人自愿提供，并同意提交社区管理员核验。</label></fieldset>'; }

function mountConsentEvidence(form) {
  const canvas=form.querySelector('.consent-signature');
  const ctx=canvas.getContext('2d'); let drawing=false, hasStroke=false, last;
  ctx.lineCap='round'; ctx.lineJoin='round'; ctx.lineWidth=3; ctx.strokeStyle='#163d31';
  const clear=()=>{ctx.clearRect(0,0,canvas.width,canvas.height); hasStroke=false;};
  form.querySelector('[data-signature-clear]').onclick=clear;
  const point=e=>{const r=canvas.getBoundingClientRect();return [(e.clientX-r.left)*canvas.width/r.width,(e.clientY-r.top)*canvas.height/r.height];};
  canvas.addEventListener('pointerdown',e=>{if(e.button!==0 && e.pointerType==='mouse')return; e.preventDefault(); drawing=true;last=point(e);canvas.setPointerCapture(e.pointerId);});
  canvas.addEventListener('pointermove',e=>{if(!drawing)return; e.preventDefault();const next=point(e); if(Math.hypot(next[0]-last[0],next[1]-last[1])>1){ctx.beginPath();ctx.moveTo(...last);ctx.lineTo(...next);ctx.stroke();last=next;hasStroke=true;}});
  ['pointerup','pointercancel','lostpointercapture'].forEach(name=>canvas.addEventListener(name,()=>{drawing=false;}));
  const choice=form.elements.evidence_kind, sig=form.querySelector('[data-evidence-signature]'), videoBox=form.querySelector('[data-evidence-video]');
  const video=videoBox.querySelector('video'), status=videoBox.querySelector('[data-video-status]'), file=videoBox.querySelector('[data-video-file]');
  const start=videoBox.querySelector('[data-record-video]'), stop=videoBox.querySelector('[data-stop-video]');
  let blob=null, videoReady=false, stream=null, recorder=null, url=null, timer=null, generation=0;
  function cleanupStream() {clearTimeout(timer); if(stream)stream.getTracks().forEach(t=>t.stop()); stream=null; video.srcObject=null; start.disabled=false;stop.disabled=true;}
  function showVideo(b) {
    if(url)URL.revokeObjectURL(url); url=null; blob=null;videoReady=false;video.pause();video.removeAttribute('src');video.hidden=true;
    if(!b)return;
    const mime=b.type.split(';')[0];
    if(!['video/webm','video/mp4'].includes(mime)||!b.size||b.size>8*1024*1024){status.textContent='请提供不超过 8 MB 的 MP4 或 WebM 视频。';return;}
    blob=b;url=URL.createObjectURL(b);video.src=url;video.muted=false;video.hidden=false;status.textContent='正在检查视频…';
    const expectedUrl=url;
    const ok=()=>{if(url===expectedUrl){videoReady=true;status.textContent='同意视频已就绪，可先播放确认。';}};
    video.addEventListener('loadedmetadata',ok,{once:true});
    video.addEventListener('error',()=>{if(url===expectedUrl){videoReady=false;status.textContent='视频无法播放，请重新录制或上传。';}},{once:true});
    if(video.readyState>=1)ok();
  }
  const stopRecording=()=>{if(recorder?.state==='recording')recorder.stop();else cleanupStream();};
  stop.onclick=stopRecording;
  start.onclick=async()=>{
    const token=++generation;start.disabled=true;status.textContent='正在请求摄像头和麦克风权限…';
    if(!navigator.mediaDevices?.getUserMedia||!globalThis.MediaRecorder){start.disabled=false;status.textContent='当前浏览器不支持录制，请上传视频。';return;}
    try{
      const source=await navigator.mediaDevices.getUserMedia({video:true,audio:true});
      if(token!==generation||!form.isConnected||choice.value!=='video'){source.getTracks().forEach(t=>t.stop());start.disabled=false;return;}
      stream=source; showVideo(null); video.srcObject=stream;video.muted=true;video.hidden=false; await video.play().catch(()=>{});
      const mime=['video/webm;codecs=vp8,opus','video/webm','video/mp4'].find(t=>MediaRecorder.isTypeSupported(t));
      recorder=new MediaRecorder(stream,mime?{mimeType:mime,videoBitsPerSecond:500000}:undefined);const chunks=[];
      recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data); if(chunks.reduce((n,b)=>n+b.size,0)>8*1024*1024)stopRecording();};
      recorder.onstop=()=>{cleanupStream();if(token===generation && form.isConnected && choice.value==='video')showVideo(new Blob(chunks,{type:(recorder.mimeType||'video/webm').split(';')[0]}));};
      recorder.onerror=()=>{cleanupStream();status.textContent='录制失败，请上传视频。';};
      recorder.start(1000);stop.disabled=false;status.textContent='录制中，最长 30 秒。';timer=setTimeout(stopRecording,30000);
    }catch(e){cleanupStream();status.textContent='无法录制，请检查权限或上传视频。';}
  };
  file.addEventListener('change',()=>{generation++;stopRecording();showVideo(file.files[0]);});
  function sync(){const mode=choice.value;sig.hidden=mode!=='signature';videoBox.hidden=mode!=='video';if(mode!=='video'){generation++;stopRecording();}}
  choice.addEventListener('change',sync);sync();
  let disposed=false;
  const observer=new MutationObserver(()=>{if(!form.isConnected)dispose();});
  function dispose(){if(disposed)return;disposed=true;generation++;observer.disconnect();stopRecording();cleanupStream();video.pause();video.removeAttribute('src');video.load();if(url)URL.revokeObjectURL(url);url=null;blob=null;}
  observer.observe(app,{childList:true,subtree:true});
  form.closest('dialog').addEventListener('close',dispose,{once:true});
  form.consentEvidence=async()=>{
    if(!form.elements.consent_confirm.checked)throw new Error('请确认老人本人自愿同意。');
    if(choice.value==='signature'){
      if(!hasStroke)throw new Error('请老人本人手写签名。');
      const data=canvas.toDataURL('image/png').split(',')[1];
      if(data.length>500*1024*4/3)throw new Error('签名文件过大，请重新签名。');
      return {kind:'signature',mime:'image/png',data};
    }
    if(recorder?.state==='recording'||stream)throw new Error('请先结束录制。');
    if(!blob||!videoReady)throw new Error('请录制或上传可正常播放的老人同意视频。');
    const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(new Error('无法读取视频，请重新选择。'));reader.readAsDataURL(blob);});
    return {kind:'video',mime:blob.type.split(';')[0],data};
  };
}

function elderEditor(opener, elder = {}) {
  const brief = elder.visit_brief || {};
  const form = openProfileDialog(opener, {
    title: elder.id ? '编辑家人档案与入户安全卡' : '添加未开通账号的家人', formId: 'elder-form', confirm: '保存资料',
    description: elder.id ? '' : '亲属或非亲属均可申请成为受托代办人。提交老人本人同意凭证后，由社区管理员核验；通过后方可代办服务。',
    values: { gender: elder.gender || '', preferred_worker_gender: brief.preferred_worker_gender || '' },
    fields: '<div class="fields">' +
      profileField('真实姓名', 'full_name', elder.full_name, 40, 'text', 'off', true) +
      profileField('称呼', 'name', elder.name, 40, 'text', 'off') +
      relationshipFields(elder.relationship || '') +
      '<label>性别<select name="gender">' + profileGenders.map(value => option(value, value || '未填写')).join('') + '</select></label>' +
      '<label>年龄<input type="number" name="age" min="0" max="150" step="1" value="' + html(elder.age) + '"></label>' +
      profileField('联系电话', 'phone', elder.phone, 24, 'tel', 'off') +
      profileField('服务地址', 'address', elder.address, 160, 'text', 'off', true) +
      profileField('所属片区', 'zone', elder.zone || '长青片区', 40, 'text', 'off') +
      '<details class="span extra-profile"><summary>按需补录个人资料（选填）</summary>' +
      profileField('身份证号', 'identity_number', elder.identity_number, 24, 'text', 'off') +
      profileField('原单位', 'former_employer', elder.former_employer, 120, 'text', 'off') +
      profileField('婚姻状况', 'marital_status', elder.marital_status, 30, 'text', 'off') +
      profileField('子女所在地', 'children_location', elder.children_location, 120, 'text', 'off') +
      '<label class="span">身体状况<textarea name="health_status" rows="2" maxlength="500">' + html(elder.health_status) + '</textarea></label>' +
      '<label class="span">其他私密备注（护工不可见）<textarea name="notes" rows="2" maxlength="500">' + html(elder.notes) + '</textarea></label>' +
      '</details>' + preferenceFields(brief) +
      '<div class="span"><h3 class="sub-heading">最小必要入户安全卡（仅接单护工上门期间可见）</h3></div>' +
      profileField('门禁与门铃说明', 'access_info', brief.access_info, 240, 'text', 'off') +
      profileField('行动能力说明', 'mobility_level', brief.mobility_level, 160, 'text', 'off') +
      profileField('沟通与听觉偏好', 'communication_pref', brief.communication_pref, 160, 'text', 'off') +
      '<label>偏好服务人员性别<select name="preferred_worker_gender">' +
      ['', '女', '男'].map(v => option(v, v || '无特殊偏好')).join('') + '</select></label>' +
      '<label class="span">环境风险提示（防滑、宠物等）<input name="safety_risks" maxlength="240" value="' + html(brief.safety_risks) + '"></label>' +
      '<label class="span">给服务人员的交接摘要<textarea name="handover_note" rows="2" maxlength="300">' + html(brief.handover_note) + '</textarea></label>' +
      (elder.id ? '' : consentEvidenceHtml()) + '</div>'
  });
  mountRelationship(form,elder.relationship || '');
  if (!elder.id) mountConsentEvidence(form);
  form.dataset.elderId = elder.id || '';
  form.closest('dialog').classList.add('elder-editor');
}

function openLinkElderDialog(opener) {
  const form = openProfileDialog(opener, {
    title: '关联已有老人账号', formId: 'link-elder-form', confirm: '发送绑定申请',
    description: '如老人已开通本人账号（例如演示账号 elder 或 elder2），输入老人账号即可发起关联，须老人本人登录确认后生效。',
    fields: profileField('老人的登录账号', 'elder_username', '', 48, 'text', 'off', true) +
      relationshipFields('')
  });
  mountRelationship(form);
}

function elderDetailsSection(title, fields) {
  return '<section class="elder-detail-section"><h3>' + html(title) + '</h3><dl class="elder-detail-fields">' +
    fields.map(([label, value, wide]) => '<div' + (wide ? ' class="span"' : '') + '><dt>' + html(label) +
      '</dt><dd>' + html(value || '未登记') + '</dd></div>').join('') + '</dl></section>';
}

async function openElderDetails(elder, opener) {
  const dialog = document.createElement('dialog');
  dialog.className = 'profile-editor elder-dialog';
  dialog.setAttribute('aria-labelledby', 'elder-dialog-title');
  const canEdit = (elder.consent_status === 'active' || (elder.consent_status === 'pending_verify' && !elder.evidence_kind)) && Boolean(elder.can_view_health);
  dialog.innerHTML = '<header class="elder-dialog-header"><div>' +
    '<h2 id="elder-dialog-title">' + html(elderDisplayName(elder)) + '</h2>' +
    '<p class="muted">' + html(elder.consent_label) + (elder.has_account ? ' · 已开通老人本人账号' : ' · 未开通老人账号') + '</p></div>' +
    '<div class="elder-dialog-actions"><button type="button" class="primary" data-edit-elder aria-haspopup="dialog" disabled>编辑</button>' +
    '<button type="button" class="quiet danger-action" data-remove-elder aria-haspopup="dialog">解除关联</button>' +
    '<button type="button" class="care-layer-close" aria-label="关闭" title="关闭" data-elder-close autofocus>×</button></div></header>' +
    '<div class="elder-dialog-body">' + elderDetailsSection('基本资料', [
      ['称呼', elder.name], ['与您的关系', elder.relationship], ['性别', elder.gender],
      ['年龄', elder.age == null ? '' : elder.age + ' 岁'], ['所属片区', elder.zone],
      ['联系电话', formatPhone(elder.phone)], ['服务地址', elder.address, true]
    ]) + '<div class="elder-detail-extra" aria-busy="true">' +
    '<p class="muted" role="status">正在加载详细资料…</p></div></div>';
  dialog.querySelector('[data-elder-close]').onclick = () => dialog.close();
  const remove = dialog.querySelector('[data-remove-elder]');
  remove.onclick = () => {
    const form = openProfileDialog(remove, {
      title: '是否确认解除关联？', formId: 'remove-elder-form', danger: true,
      description: '「' + elderDisplayName(elder) + '」将从您的代办服务对象中移除。原服务单可在预约记录中查看。'
    });
    form.dataset.elderId = elder.id;
  };
  dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (opener.isConnected) opener.focus({ preventScroll: true });
  }, { once: true });
  opener.closest('.workspace-main').append(dialog);
  showCareDialog(dialog);

  const extra = dialog.querySelector('.elder-detail-extra');
  try {
    const details = await api('profile/elders/' + elder.id);
    if (!dialog.open || !dialog.isConnected) return;
    const brief = details.visit_brief;
    extra.innerHTML = elderDetailsSection('身份与家庭', [
      ['身份证号', details.identity_number], ['原单位', details.former_employer],
      ['婚姻状况', details.marital_status], ['子女所在地', details.children_location]
    ]) + elderDetailsSection('身体状况与备注', [
      ['身体状况', details.health_status, true], ['其他', details.notes, true]
    ]) + (brief ? elderDetailsSection('最小必要入户安全卡', [
      ['门禁与入户', brief.access_info, true], ['行动能力', brief.mobility_level],
      ['沟通偏好', brief.communication_pref], ['性别偏好', brief.preferred_worker_gender || '无'],
      ['勿扰时间',brief.quiet_from?brief.quiet_from+' 至 '+brief.quiet_to:'无'],['紧急联系人',brief.emergency],
      ['环境风险', brief.safety_risks, true], ['交接摘要', brief.handover_note, true]
    ]) : '');
    const edit = dialog.querySelector('[data-edit-elder]');
    if (canEdit) {
      edit.onclick = () => elderEditor(edit, { ...elder, ...details });
      edit.disabled = false;
    }
  } catch (error) {
    if (dialog.open && dialog.isConnected) extra.querySelector('[role="status"]').textContent = error.message;
  } finally {
    extra.removeAttribute('aria-busy');
  }
}

const emptyElderList = '<section class="panel"><p class="workspace-empty">当前账号尚未关联服务对象。</p></section>';

function removeElderCard(id) {
  const card = app.querySelector('.elder-card[data-elder-id="' + id + '"]');
  if (!card) return;
  const grid = card.parentElement;
  const next = card.nextElementSibling || card.previousElementSibling;
  card.remove();
  if (!grid.childElementCount) grid.outerHTML = emptyElderList;
  (next || app.querySelector('#add-elder'))?.focus({ preventScroll: true });
}

function elderCards(elders) {
  return elders.map(elder => {
    const name = elderDisplayName(elder);
    const summary = [elder.gender, elder.age == null ? '' : elder.age + ' 岁', elder.relationship].filter(Boolean).join(' · ');
    const badgeCls = elder.consent_status === 'active' ? 'good' : elder.consent_status === 'revoked' ? 'danger' : 'warn';
    return '<button type="button" class="panel elder-card" data-elder-id="' + elder.id + '" aria-haspopup="dialog" ' +
      'aria-label="查看' + html(name) + '的详细资料"><span class="elder-card-heading">' +
      '<span class="chat-avatar" aria-hidden="true">' + chatInitial(name) + '</span><span><strong>' + html(name) + '</strong>' +
      '<span class="elder-card-summary">' + html(summary) + '</span></span></span>' +
      '<span class="badge-row"><span class="tag-chip ' + badgeCls + '">' + html(elder.consent_label) + '</span>' +
      (elder.zone ? '<span class="tag-chip">' + html(elder.zone) + '</span>' : '') + '</span>' +
      '<span class="elder-card-address"><span>服务地址</span><span>' + html(elder.address || '未登记 / 尚未授权') + '</span></span>' +
      '<span class="elder-card-link">查看详情' + lineIcon('<path d="m9 6 6 6-6 6"/>') + '</span></button>';
  }).join('');
}
function elderListContent(elders, preview=false) {
  const items=preview?[...elders].sort((a,b)=>Number(b.id)-Number(a.id)).slice(0,3):elders;
  const cards=elderCards(items);
  return '<section class="family-elder-section"><div class="elder-list-heading"><div class="title-with-more"><h2>家人档案与授权</h2>' +
    (preview ? '<button type="button" class="profile-more-link" data-ui="elders-view">查看更多</button>' : '') +
    '<span class="muted small-meta">共 '+elders.length+' 位</span></div>' +
    '<div class="flex-wrap-8"><button type="button" class="quiet" id="link-elder" aria-haspopup="dialog">关联已有老人账号</button>' +
    '<button type="button" class="primary" id="add-elder" aria-haspopup="dialog">新增未开通账号的老人</button></div></div>' +
    (cards ? '<div class="elder-grid">' + cards + '</div>' : emptyElderList) +
    '</section>';
}
function bindElderCards(elders, focusId) {
  const add=app.querySelector('#add-elder'), linkBtn=app.querySelector('#link-elder');
  if(add)add.onclick=()=>elderEditor(add);
  if(linkBtn)linkBtn.onclick=()=>openLinkElderDialog(linkBtn);
  app.querySelectorAll('.elder-card[data-elder-id]').forEach(button=>{
    const elder=elders.find(e=>String(e.id)===button.dataset.elderId);
    if(elder)button.onclick=()=>openElderDetails(elder,button);
  });
  if(focusId) app.querySelector('.elder-card[data-elder-id="'+focusId+'"]')?.focus();
}
async function eldersView(focusId) {
  if(user.role!=='family')return;
  const request=++viewRequest;
  const elders=await api('profile/elders');
  if(request!==viewRequest)return;
  resetContent();
  profileFrame('elders',elderListContent(elders));
  bindElderCards(elders,focusId);
}
function recentFamilyRecords(data) {
  const rows=data.orders.slice(0,10);
  return '<section class="panel family-recent"><div class="elder-list-heading"><h2>预约记录</h2><div class="title-with-more"><span class="muted small-meta">最近 '+rows.length+' 条</span>' +
    '<button class="profile-more-link" type="button" data-ui="family-records-view">查看更多</button></div></div>' +
    (rows.length?'<ul class="family-record-list">'+rows.map(o=>'<li><div><strong>'+html(o.service_name)+'</strong><span class="muted">'+html(elderDisplayName(o))+' · '+recordSlot(o.slot)+' · '+code(o.id)+'</span></div>'+statusPill(o.status, o.outcome)+orderLink(o,'family-profile')+'</li>').join('')+'</ul>':'<p class="workspace-empty">暂无预约记录。</p>') +
    '</section>';
}
async function profileView(focus=false) {
  const request=++viewRequest;
  if(user.role==='family') {
    const [profile,elders,records]=await Promise.all([api('profile'),api('profile/elders'),queryPage('orders',{recent:1},1)]);
    if(request!==viewRequest)return;
    resetContent();
    profileFrame('profile','<div class="family-profile-stack">'+profileSummary(profile)+elderListContent(elders,true)+recentFamilyRecords(records)+'</div>');
    const editor = app.querySelector('#edit-profile');
    editor.onclick = () => openFamilyProfileDetails(profile, editor);
    bindElderCards(elders);
    if(focus)editor.focus();
    return;
  }
  if(user.role==='elder') {
    const [profile,access,records]=await Promise.all([api('profile'),api('elder/consents'),queryPage('orders',{recent:1},1)]);
    if(request!==viewRequest)return;
    resetContent();
    profileFrame('profile','<div class="elder-profile-stack">'+profileSummary(profile)+elderConsentContent(access)+recentElderRecords(records)+'</div>');
    const editor=app.querySelector('#edit-profile');editor.onclick=()=>openProfileEditor(profile,editor).catch(err=>toast(err.message));
    const workerSelect=app.querySelector('#elder-brief-form [name="preferred_worker_id"]');
    workerSelect.value=String(access.visit_brief?.preferred_worker_id || '');
    if(focus)editor.focus();
    return;
  }
  if (user.role === 'worker') {
    const [profile, data] = await Promise.all([api('profile'), queryPage('orders', {recent: 1, bucket: 'history'}, 1)]);
    if (request !== viewRequest) return;
    resetContent();
    const records = data.orders.slice(0, 5);
    profileFrame('profile', '<div class="family-profile-stack">' + profileSummary(profile) +
      '<section class="panel family-recent"><div class="elder-list-heading"><h2>最近服务记录</h2>' +
      '<button class="profile-more-link" type="button" data-ui="records-view">查看更多</button></div>' +
      (records.length ? '<ul class="family-record-list">' + records.map(order =>
        '<li><div><strong>' + html(order.service_name) + '</strong><span class="muted">' + code(order.id) +
        ' · ' + recordSlot(order.slot) + '</span></div>' + statusPill(order.status, order.outcome) +
        orderLink(order, 'worker-profile') + '</li>').join('') + '</ul>' : '<p class="muted">暂无已结束的服务记录。</p>') +
      '</section></div>');
    const editor = app.querySelector('#edit-profile');
    editor.onclick = () => openProfileEditor(profile, editor).catch(err => toast(err.message));
    if (focus) editor.focus();
    return;
  }
  const [profile, activity] = await Promise.all([api('profile'), user.role === 'admin' ? api('admin/activity') : null]);
  if(request!==viewRequest)return;
  resetContent();renderProfile(profile,focus,activity);
}


function recentElderRecords(data) {
  const rows=data.orders.slice(0,5);
  return '<section class="panel elder-record-preview"><div class="elder-section-head"><div><h2>查看我的服务记录</h2><p class="muted">最近 '+rows.length+' 条，按登记时间从新到旧排列。</p></div>'+
    '<button class="quiet" type="button" data-ui="elder-records-view" aria-label="查看更多服务记录">查看更多</button></div>'+
    (rows.length?'<ul class="family-record-list">'+rows.map(o=>'<li><div><strong>'+html(o.service_name)+'</strong><span class="muted">'+recordSlot(o.slot)+' · '+code(o.id)+'</span></div>'+statusPill(o.status, o.outcome)+orderLink(o,'elder-profile')+'</li>').join('')+'</ul>':'<p class="workspace-empty">还没有服务记录。预约服务后，可以在这里查看进度。</p>')+'</section>';
}
