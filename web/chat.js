const orderChat = (() => {
  const POLL_MS = 4500;
  const TIME_GROUP_MS = 2*60*1000;
  const DAY_MS = 24*60*60*1000;
  const minuteFormat = new Intl.DateTimeFormat('zh-CN',{
    timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',
    hour:'2-digit',minute:'2-digit',hourCycle:'h23'
  });
  function messageDate(value) {
    const parts=Object.fromEntries(minuteFormat.formatToParts(value).map(({type,value})=>[type,value]));
    return {...parts,dayStart:Date.UTC(parts.year,parts.month-1,parts.day)};
  }

  function messageTime(date, today) {
    const time = date.hour+':'+date.minute;
    const daysAgo = (today.dayStart-date.dayStart)/DAY_MS;
    if(daysAgo===0) return time;
    if(daysAgo===1) return '昨天 '+time;
    if(daysAgo===2) return '前天 '+time;
    const day = date.month+'月'+date.day+'日 '+time;
    return date.year===today.year ? day : date.year+'年'+day;
  }

  const messageKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n => n.toString(16).padStart(2,'0')).join('');

  async function prepareImage(file) {
    if(file.size>10*1024*1024) throw new Error('请选择 10 MB 以内的图片。');
    const bitmap=await createImageBitmap(file);
    let jpeg;
    try {
      const ratio=Math.min(1,1600/Math.max(bitmap.width,bitmap.height));
      const canvas=document.createElement('canvas');
      canvas.width=Math.max(1,Math.round(bitmap.width*ratio));
      canvas.height=Math.max(1,Math.round(bitmap.height*ratio));
      const context=canvas.getContext('2d',{alpha:false});
      context.fillStyle='#fff';
      context.fillRect(0,0,canvas.width,canvas.height);
      context.drawImage(bitmap,0,0,canvas.width,canvas.height);
      jpeg=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.86));
    } finally {
      bitmap.close();
    }
    if(!jpeg || jpeg.size>2*1024*1024) throw new Error('请选一张更小的图片。');
    const encoded=await new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onload=()=>resolve(reader.result.split(',')[1]);
      reader.onerror=()=>reject(new Error('无法读取图片，请重新选择。'));
      reader.readAsDataURL(jpeg);
    });
    return {encoded,preview:URL.createObjectURL(jpeg)};
  }

  function mount(root, base, {api, escape, openFirst, initialThread, headingLabel, readOnOpen=false, onRead}) {
    const choices = root.querySelector('.chat-choices');
    const prompt = root.querySelector('.chat-prompt');
    const room = root.querySelector('.chat-room');
    const heading = root.querySelector('.chat-recipient');
    const history = root.querySelector('.chat-history');
    const entries = root.querySelector('.chat-entries');
    const empty = root.querySelector('.chat-empty');
    const older = root.querySelector('.chat-older');
    const form = root.querySelector('.chat-form');
    const input = form.elements.body;
    const send = form.querySelector('button[type="submit"],.form-actions button');
    const attachment=form.querySelector('.chat-attachment');
    const fileInput=form.querySelector('[data-chat-file]');
    const emojiPicker=form.querySelector('.chat-emoji-options');
    const emojiToggle=form.querySelector('[data-chat-emojis]');
    const voiceButton=form.querySelector('[data-chat-voice]');
    const notice = root.querySelector('.chat-status');
    const drafts = new Map();
    let active = null;
    let channelList = [];
    let lastChoices = '';
    let connected = true;
    let refreshing = false;
    let selectFirst = openFirst;
    let refreshingChannels = false;
    let image=null, imageRequest=0, voice=null, photoPreview=null, emojiGeometry;
    let today=messageDate(new Date());

    const isCurrent = state => connected && root.isConnected && active === state;
    const url = state => base+'/'+encodeURIComponent(state.key);

    function renderChoices() {
      const next = channelList.map(channel => '<button type="button" class="quiet" data-thread="'+
        escape(channel.key)+'" aria-pressed="'+(channel.key===active?.key)+'">'+escape(channel.label)+
        (channel.unread ? '<span class="chat-badge">'+channel.unread+' 条未读</span>' : '')+'</button>').join('');
      if (next === lastChoices) return;
      const key = choices.contains(document.activeElement) ? document.activeElement.dataset.thread : '';
      choices.innerHTML = next;
      lastChoices = next;
      if (key) choices.querySelector('[data-thread="'+key+'"]')?.focus();
    }

    function atBottom() {
      return history.scrollHeight-history.scrollTop-history.clientHeight < 25;
    }

    function roomVisible() {
      const rect = history.getBoundingClientRect();
      return !photoPreview?.open && !document.querySelector('.order-detail-dialog[open]') &&
        document.visibilityState === 'visible' && rect.bottom > 0 && rect.top < innerHeight;
    }

    function setNotice(message='') {
      notice.textContent = message;
    }

    function openPhoto(source, opener) {
      if(photoPreview?.open) return;
      const scroll=history.scrollTop;
      const viewport=[window.scrollX,window.scrollY];
      const dialog=document.createElement('dialog');
      dialog.className='chat-photo-dialog';
      dialog.setAttribute('aria-labelledby','chat-photo-title');
      dialog.innerHTML='<header><h2 id="chat-photo-title">图片预览</h2>'+
        '<button type="button" class="care-layer-close" aria-label="关闭" title="关闭" autofocus>×</button></header>'+
        '<div class="chat-photo-frame"><img alt="聊天图片放大预览"><p role="status" hidden>图片暂时无法加载。</p></div>';
      const enlarged=dialog.querySelector('img');
      enlarged.addEventListener('error',()=>{
        enlarged.hidden=true;
        dialog.querySelector('[role="status"]').hidden=false;
      },{once:true});
      enlarged.src=source;
      dialog.querySelector('button').onclick=()=>dialog.close();
      dialog.addEventListener('click',event=>{
        if(event.target!==dialog) return;
        const rect=dialog.getBoundingClientRect();
        if(event.clientX<rect.left || event.clientX>rect.right ||
            event.clientY<rect.top || event.clientY>rect.bottom) dialog.close();
      });
      dialog.addEventListener('close',()=>{
        if(photoPreview===dialog) photoPreview=null;
        dialog.remove();
        if(!connected || !opener.isConnected) return;
        opener.focus({preventScroll:true});
        history.scrollTop=scroll;
        window.scrollTo(...viewport);
      },{once:true});
      root.append(dialog);
      photoPreview=dialog;
      showCareDialog(dialog);
    }

    function createEntry(message, state) {
      const row = document.createElement('li');
      row.className = 'chat-entry'+(message.mine ? ' mine' : '');
      const sentAt = new Date(message.created_at);
      const date = messageDate(sentAt);
      row.dataset.sentAt = sentAt.getTime();
      row.dataset.day = date.dayStart;
      const roleTag = message.sender_role_label ? '<span class="chat-role-tag">'+escape(message.sender_role_label)+'</span>' : '';
      row.innerHTML = '<time class="chat-message-time" datetime="'+escape(message.created_at)+'">'+
        messageTime(date,today)+'</time><div class="chat-entry-message">'+
        '<span class="chat-avatar" role="img" aria-label="'+(message.mine?'我':'对方')+'">'+
        escape(Array.from(message.sender_name)[0] || '人')+'</span>'+
        '<div class="chat-bubble"><div class="muted chat-sender-meta">'+
        escape(message.sender_name)+roleTag+'</div><p class="chat-message-body"></p></div></div>';
      const body=row.querySelector('p');
      body.textContent=message.body;
      body.hidden=!message.body;
      if(message.image){
        const opener=document.createElement('button');
        opener.type='button';
        opener.className='chat-image-thumb';
        opener.setAttribute('aria-label','放大聊天图片');
        opener.setAttribute('aria-haspopup','dialog');
        const picture=document.createElement('img');
        const source='/api/'+url(state)+'/image/'+message.id;
        picture.alt='聊天图片';
        if(globalThis.elderDemoImage){
          opener.disabled=true;
          globalThis.elderDemoImage(source).then(imageURL=>{
            picture.src=imageURL;
            opener.disabled=false;
          }).catch(()=>{picture.alt='图片暂时无法加载。';});
        } else {
          picture.src=source;
        }
        picture.width=message.image.width;
        picture.height=message.image.height;
        opener.onclick=()=>openPhoto(picture.src,opener);
        opener.append(picture);
        row.querySelector('.chat-bubble').append(opener);
      }
      return row;
    }

    function refreshMessageDates() {
      const now=messageDate(new Date());
      if(now.dayStart===today.dayStart) return;
      today=now;
      for(const time of entries.querySelectorAll('time')){
        time.textContent=messageTime(messageDate(new Date(time.dateTime)),today);
      }
    }

    function groupTimes(rows, first=null) {
      for(const row of rows){
        const elapsed=first && row.dataset.sentAt-first.dataset.sentAt;
        const sameGroup=Boolean(first && row.dataset.day===first.dataset.day && elapsed>=0 && elapsed<TIME_GROUP_MS);
        row.querySelector('time').hidden=sameGroup;
        if(!sameGroup) first=row;
      }
      return first;
    }

    function insertMessages(messages, state, prepend=false) {
      if (!messages.length) return;
      refreshMessageDates();
      const rows = messages.map(message=>createEntry(message,state));
      if (prepend) {
        entries.prepend(...rows);
        state.timeGroup = groupTimes(entries.children);
      } else {
        state.timeGroup = groupTimes(rows,state.timeGroup);
        entries.append(...rows);
      }
    }

    function updateDisplay(state) {
      empty.hidden = entries.childElementCount > 0;
      older.hidden = !state.older;
    }

    async function markRead(state) {
      if (!isCurrent(state) || state.marking || (!state.readOnOpen && (!roomVisible() || !atBottom()))) return;
      if (state.last <= state.marked) {
        state.readOnOpen = false;
        return;
      }
      const last = state.last;
      state.marking = true;
      try {
        await api(url(state)+'/read',{last_id:last});
        if (isCurrent(state)) {
          state.marked = last;
          if (state.last === last) {
            state.readOnOpen = false;
            const channel = channelList.find(item => item.key === state.key);
            if (channel) channel.unread = 0;
            renderChoices();
          }
        }
        onRead?.();
        updateBadges();
      } catch (error) {
        if (isCurrent(state)) setNotice(error.message);
      } finally {
        state.marking = false;
      }
    }

    async function loadChannels() {
      if (refreshingChannels) return;
      refreshingChannels = true;
      try {
        const data = await api(base);
        if (!connected || !root.isConnected) return;
        channelList = data.channels;
        if (active && !channelList.some(channel => channel.key === active.key)) {
          active = null;
          room.hidden = true;
          prompt.hidden = false;
          setNotice('派单状态已变化。请选择当前可用的对话。');
        }
        renderChoices();
        prompt.textContent = channelList.length ? '选择联系人查看消息。' : '当前服务单暂无可用的联系人。';
        if (selectFirst && channelList.length) {
          selectFirst = false;
          const initial = initialThread ? channelList.find(channel=>channel.key===initialThread)
            : (channelList.find(channel=>channel.unread) || channelList[0]);
          if (initial) await selectChannel(initial);
          else setNotice('当前对话已变更，请从列表选择可用的会话。');
        }
      } finally {
        refreshingChannels = false;
      }
    }

    async function selectChannel(channel) {
      const state = {key:channel.key, first:0, last:0, marked:0, older:false,
        ready:false, sending:false, loadingOlder:false, readOnOpen};
      active = state;
      heading.textContent = headingLabel || channel.label;
      entries.replaceChildren();
      empty.hidden = true;
      older.hidden = true;
      prompt.hidden = true;
      room.hidden = false;
      input.value = drafts.get(state.key)?.body || '';
      send.disabled = true;
      setNotice('正在加载消息…');
      renderChoices();
      try {
        const data = await api(url(state));
        if (!isCurrent(state)) return;
        const messages = data.messages;
        insertMessages(messages,state);
        state.first = messages[0]?.id || 0;
        state.last = messages.at(-1)?.id || 0;
        state.older = data.more;
        state.ready = true;
        send.disabled = false;
        updateDisplay(state);
        history.scrollTop = history.scrollHeight;
        setNotice();
        await markRead(state);
      } catch (error) {
        if (isCurrent(state)) setNotice(error.message);
      }
    }

    async function loadOlder(state) {
      if (!isCurrent(state) || state.loadingOlder || !state.older) return;
      state.loadingOlder = true;
      older.disabled = true;
      try {
        const data = await api(url(state)+'?before='+state.first);
        if (!isCurrent(state)) return;
        const height = history.scrollHeight;
        const scrollTop = history.scrollTop;
        insertMessages(data.messages,state,true);
        state.first = data.messages[0]?.id || state.first;
        state.older = data.more;
        updateDisplay(state);
        history.scrollTop = scrollTop+history.scrollHeight-height;
      } catch (error) {
        if (isCurrent(state)) setNotice(error.message);
      } finally {
        state.loadingOlder = false;
        older.disabled = false;
      }
    }

    async function refreshMessages(state, opened=false) {
      if (!isCurrent(state) || !state.ready || photoPreview?.open) return;
      if (opened) state.readOnOpen=true;
      if (refreshing) return;
      refreshing = true;
      try {
        let more;
        do {
          const data = await api(url(state)+'?after='+state.last);
          if (!isCurrent(state)) return;
          const stick = !photoPreview?.open && atBottom();
          insertMessages(data.messages,state);
          state.first ||= data.messages[0]?.id || 0;
          state.last = data.messages.at(-1)?.id || state.last;
          updateDisplay(state);
          if (stick || state.readOnOpen) history.scrollTop = history.scrollHeight;
          more = data.more;
        } while (more && isCurrent(state));
        await markRead(state);
      } catch (error) {
        if (isCurrent(state)) setNotice(error.message);
      } finally {
        refreshing = false;
      }
    }

    choices.addEventListener('click',event => {
      const button = event.target.closest('[data-thread]');
      const channel = channelList.find(item => item.key===button?.dataset.thread);
      if (channel && (active?.key !== channel.key || !active.ready)) selectChannel(channel);
    });
    older.onclick = () => loadOlder(active);
    history.addEventListener('scroll', () => {
      if (active?.ready) markRead(active);
    });
    function insertText(value) {
      const start=input.selectionStart;
      const end=input.selectionEnd;
      const available=input.maxLength-input.value.length+end-start;
      let added='';
      for(const character of value){
        if(added.length+character.length>available) break;
        added+=character;
      }
      input.setRangeText(added,start,end,'end');
      input.focus();
    }

    function clearImage() {
      imageRequest++;
      if(image) URL.revokeObjectURL(image.preview);
      image=null;
      if(attachment){
        attachment.querySelector('img').removeAttribute('src');
        attachment.hidden=true;
      }
    }

    if(fileInput){
      form.querySelector('[data-chat-image]').onclick=()=>{if(active?.ready) fileInput.click();};
      fileInput.onchange=async ()=>{
        const file=fileInput.files[0];
        fileInput.value='';
        const state=active;
        if(!file || !state?.ready) return;
        const request=++imageRequest;
        setNotice('正在准备图片…');
        try {
          const selected=await prepareImage(file);
          if(!isCurrent(state) || request!==imageRequest){
            URL.revokeObjectURL(selected.preview);
            return;
          }
          clearImage();
          image=selected;
          attachment.querySelector('img').src=image.preview;
          attachment.hidden=false;
          setNotice();
        } catch(error) {
          if(isCurrent(state) && request===imageRequest) setNotice(error instanceof DOMException?
            '无法读取这张图片，请重新选择。':error.message);
        }
      };
      form.querySelector('[data-chat-remove]').onclick=()=>{clearImage();setNotice();};
      const placeEmojis=()=>{
        const box=emojiToggle.getBoundingClientRect(), r=emojiPicker.getBoundingClientRect();
        const margin=8, vw=document.documentElement.clientWidth, vh=window.innerHeight;
        const above=box.top-r.height-6;
        emojiPicker.style.left=Math.max(margin,Math.min(box.left,vw-r.width-margin))+'px';
        emojiPicker.style.top=Math.max(margin,Math.min(above>=margin?above:box.bottom+6,vh-r.height-margin))+'px';
      };
      const showEmojis=show=>{
        emojiGeometry?.abort();
        emojiPicker.hidden=!show;
        emojiToggle.setAttribute('aria-expanded',show);
        if(show){
          placeEmojis(); emojiGeometry=new AbortController();
          const opts={signal:emojiGeometry.signal,passive:true};
          window.addEventListener('resize',placeEmojis,opts);
          window.addEventListener('scroll',placeEmojis,opts);
          document.addEventListener('pointerdown',e=>{
            if(!emojiPicker.contains(e.target)&&!emojiToggle.contains(e.target))showEmojis(false);
          },{signal:emojiGeometry.signal});
        }
      };
      emojiToggle.onclick=()=>{
        showEmojis(emojiPicker.hidden);
        if (!emojiPicker.hidden) emojiPicker.querySelector('[data-emoji-close]').focus({preventScroll:true});
      };
      emojiPicker.onclick=event=>{
        if (event.target.closest('[data-emoji-close]')) {
          showEmojis(false); emojiToggle.focus({preventScroll:true}); return;
        }
        const emoji=event.target.closest('[data-emoji]')?.dataset.emoji;
        if(!emoji) return;
        insertText(emoji);
        showEmojis(false);
      };
      form.addEventListener('keydown',event=>{
        if(event.key==='Escape' && !emojiPicker.hidden){
          showEmojis(false);
          emojiToggle.focus();
          event.preventDefault();
        }
      });

      voiceButton.onclick=()=>{
        if(voice){voice.stop();return;}
        const state=active;
        if(!state?.ready) return;
        const Recognition=window.SpeechRecognition || window.webkitSpeechRecognition;
        if(!Recognition){setNotice('当前浏览器不支持语音输入。');input.focus();return;}
        const recognition=new Recognition();
        recognition.lang='zh-CN';
        recognition.interimResults=false;
        recognition.onresult=event=>{
          if(!isCurrent(state)) return;
          const transcript=Array.from(event.results).map(result=>result[0].transcript).join('');
          insertText(transcript);
          setNotice('已转为文字，可修改后发送。');
        };
        recognition.onerror=event=>{
          if(isCurrent(state)) setNotice(event.error==='not-allowed'?
            '请在浏览器中允许麦克风权限。':'语音识别未完成，请重试或手动输入。');
        };
        const finish=()=>{
          if(voice===recognition) voice=null;
          voiceButton.setAttribute('aria-pressed','false');
          if(notice.textContent==='正在听写，再点一次可停止。') setNotice();
        };
        recognition.onend=finish;
        try {
          recognition.start();
          voice=recognition;
          voiceButton.setAttribute('aria-pressed','true');
          setNotice('正在听写，再点一次可停止。');
        } catch {
          finish();
          setNotice('无法启动语音输入，请检查麦克风权限。');
        }
      };
    }
    form.addEventListener('submit',async event => {
      event.preventDefault();
      event.stopPropagation();
      const state = active;
      if (!state?.ready || state.sending) return;
      const body = input.value;
      const sendingImage=image;
      if (!body.trim() && !sendingImage) {
        setNotice('请输入消息或选择图片。');
        input.focus();
        return;
      }
      const previous = drafts.get(state.key);
      const draft = previous?.body===body && previous.image===sendingImage ? previous : {body,image:sendingImage,id:messageKey()};
      drafts.set(state.key,draft);
      state.sending = true;
      send.disabled = true;
      try {
        setNotice();
        await api(url(state),{body,request_id:draft.id,...(sendingImage?{image:sendingImage.encoded}:{})});
        if (drafts.get(state.key)===draft) drafts.delete(state.key);
        if (isCurrent(state)) {
          if (input.value===body) input.value = '';
          if (sendingImage && image===sendingImage) clearImage();
          history.scrollTop = history.scrollHeight;
          await refreshMessages(state);
        }
      } catch (error) {
        if (isCurrent(state)) setNotice(error.message);
      } finally {
        state.sending = false;
        if (isCurrent(state)) send.disabled = false;
      }
    });

    async function tick() {
      if (!root.isConnected) {
        stop();
        return;
      }
      if (document.visibilityState !== 'visible' || photoPreview?.open) return;
      refreshMessageDates();
      try {
        await loadChannels();
        if (active?.ready) await refreshMessages(active);
      } catch (error) {
        if (connected && root.isConnected) setNotice(error.message);
      }
    }

    const timer = setInterval(tick,POLL_MS);
    function stop() {
      connected = false;
      clearInterval(timer);
      emojiGeometry?.abort();
      if(voice) voice.abort();
      if(photoPreview?.open) photoPreview.close();
      clearImage();
    }
    tick();
    return {stop, readCurrent:()=>{if(active?.ready) refreshMessages(active,true);}};
  }

  return {mount, prepareImage};
})();
