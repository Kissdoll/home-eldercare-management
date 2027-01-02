
const assistantExamples = {
  elder: ['我有哪些预约？', '今天有服务吗？', '上门前需要准备什么？', '我的投诉处理到哪了？'],
  family: ['家人有哪些预约？', '明天的服务安排', '给我一些预约建议', '查看我的投诉记录'],
  worker: ['今天有哪些任务？', '看看待接工单', '我今天的考勤状态？', '给我一些排班建议'],
  admin: ['看看我的办理记录', '有哪些超时待派工单？', '今天有哪些服务？', '给我一些派单建议'],
};
const assistantActionLabels = {
  'manual-dispatch-view': '打开人工派单队列', 'team-view': '打开派单工作群',
  'activity-view': '查看我的办理记录', 'records-view': '查看完整服务记录',
  'complaints-view': '打开保密投诉', 'support-view': '打开沟通中心',
};
let assistantConversation = {account: null, exchanges: [], intent: ''};

function assistantView() {
  const request = ++viewRequest;
  const accountKey = user.role + ':' + user.id;
  if (assistantConversation.account !== accountKey) {
    assistantConversation = {account: accountKey, exchanges: [], intent: ''};
  }
  resetContent();
  workspaceFrame('assistant', 'AI助手', '用日常说法查询服务记录、了解办理进度，或获取下一步建议。',
    '<div class="assistant-layout"><section class="panel assistant-avatar"><div class="assistant-avatar-head"><h2>数字服务助手</h2>' +
    '<label class="assistant-selector">形象<select name="avatar"><option value="haru">Haru 接待员</option>' +
    '<option value="hiyori">桃濑日和</option></select></label></div>' +
    '<div class="assistant-stage"><div class="assistant-avatar-placeholder"><span aria-hidden="true">◇</span>' +
    '<button type="button" class="primary" data-load-avatar>同意条款并加载形象</button></div></div>' +
    '<small class="muted">形象素材 © Live2D Inc. 使用受示例素材及 Cubism Core 条款约束。</small>' +
    '<p class="assistant-license"><a href="https://www.live2d.com/eula/live2d-sample-model-terms_en.html" target="_blank" rel="noopener">示例素材条款</a> · ' +
    '<a href="https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html" target="_blank" rel="noopener">Cubism Core 条款</a></p></section>' +
    '<section class="panel assistant-chat"><div class="panel-heading"><h2>与助手对话</h2>' +
    '<label class="assistant-voice"><input type="checkbox" data-assistant-voice>语音播报</label></div>' +
    '<div class="assistant-conversation" aria-live="polite"></div><div class="assistant-prompts">' +
    assistantExamples[user.role].map(question => '<button type="button" class="quiet" data-assistant-question="' + html(question) + '">' +
      html(question) + '</button>').join('') + '</div>' +
    '<form id="assistant-form"><label>你的问题<textarea name="question" rows="2" maxlength="400" required placeholder="例如：帮我查一下今天的服务安排"></textarea></label>' +
    '<p class="error" hidden role="alert"></p><div class="form-actions"><button type="submit" class="primary">发送</button></div></form></section></div>');
  const section = app.querySelector('.assistant-layout');
  const chat = section.querySelector('.assistant-conversation');
  const form = section.querySelector('#assistant-form');
  const field = form.elements.question;
  const send = form.querySelector('button[type="submit"]');
  const stage = section.querySelector('.assistant-stage');
  const selector = section.querySelector('[name="avatar"]');
  const voice = section.querySelector('[data-assistant-voice]');
  const speechAvailable = 'speechSynthesis' in window;
  voice.disabled = !speechAvailable;
  let loaded = false;

  function mountAvatar() {
    const frame = document.createElement('iframe');
    frame.title = 'Live2D 数字服务助手';
    frame.src = 'avatars/stage.html?model=' + encodeURIComponent(selector.value);
    stage.replaceChildren(frame);
    loaded = true;
  }

  function draw() {
    const exchanges = assistantConversation.exchanges;
    chat.innerHTML = '<p class="assistant-reply">你好！我可以查你有权查看的记录，也可以帮你梳理下一步。</p>' +
      exchanges.map(({question, reply}) => '<div class="assistant-question"><p>' + html(question) + '</p></div>' +
        (reply ? '<article class="assistant-reply"><p>' + html(reply.answer) + '</p>' +
          (reply.records.length ? '<ul>' + reply.records.map(item => '<li><strong>' + html(item.title) +
              '</strong><span>' + html(item.meta) + '</span>' +
              (item.id ? orderLink(item, 'assistant', code(item.id)) : '') + '</li>').join('') + '</ul>' : '') +
          '<p class="pre-wrap"><strong>' + html(reply.advice_source) + '　</strong>' + html(reply.advice) + '</p>' +
          '<button type="button" class="text-button" data-ui="' + html(reply.action) + '">' +
            html(assistantActionLabels[reply.action] || '打开相关板块') + '</button></article>' :
          '<p class="assistant-reply muted" role="status">正在查找相关记录…</p>')).join('');
    chat.scrollTop = chat.scrollHeight;
  }

  section.querySelector('[data-load-avatar]').onclick = mountAvatar;
  selector.onchange = () => { if (loaded) mountAvatar(); };
  section.querySelector('.assistant-prompts').onclick = event => {
    const choice = event.target.closest('[data-assistant-question]');
    if (choice && !send.disabled) {
      field.value = choice.dataset.assistantQuestion;
      form.requestSubmit();
    }
  };
  form.addEventListener('submit', async event => {
    event.preventDefault();
    event.stopPropagation();
    const question = field.value.trim();
    if (!question || send.disabled) return;
    const exchange = {question};
    assistantConversation.exchanges = [...assistantConversation.exchanges.slice(-19), exchange];
    send.disabled = true;
    form.querySelector('.error').hidden = true;
    field.value = '';
    draw();
    try {
      const reply = await api('assistant', {question, previous: assistantConversation.intent});
      if (request !== viewRequest || !section.isConnected) return;
      assistantConversation.intent = reply.intent;
      exchange.reply = reply;
      draw();
      if (voice.checked && speechAvailable) {
        const spoken = reply.answer + reply.advice;
        elderSpeech.speak(spoken);
        stage.querySelector('iframe')?.contentWindow.postMessage({
          type: 'eldercare-speaking', ms: spoken.length * 180,
        }, location.origin);
      }
    } catch (err) {
      if (request !== viewRequest || !section.isConnected) return;
      assistantConversation.exchanges.pop();
      field.value = question;
      draw();
      showError(form, err.message);
    } finally {
      const outgoing = assistantConversation.exchanges.indexOf(exchange);
      if (!exchange.reply && outgoing !== -1) assistantConversation.exchanges.splice(outgoing, 1);
      if (section.isConnected) send.disabled = false;
    }
  });
  draw();
}
