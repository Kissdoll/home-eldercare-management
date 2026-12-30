const appointmentCalendar = (() => {
  const presets = ['全部时间', '今天', '昨天', '近7天', '近30天', '本月', '上月', '自定义'];
  const parse = iso => new Date(iso + 'T00:00:00Z');
  const format = date => date.toISOString().slice(0, 10);
  const monthStart = iso => iso.slice(0, 7) + '-01';
  const beijingToday = () => {
    const date = new Date(Date.now() + 8 * 60 * 60 * 1000);
    return format(date);
  };

  function shiftDay(iso, amount) {
    const date = parse(iso);
    date.setUTCDate(date.getUTCDate() + amount);
    return format(date);
  }

  function shiftMonth(iso, amount) {
    const date = parse(monthStart(iso));
    date.setUTCMonth(date.getUTCMonth() + amount);
    return format(date);
  }

  function range(preset, today) {
    switch (preset) {
      case '今天': return [today, today];
      case '昨天': return [shiftDay(today, -1), shiftDay(today, -1)];
      case '近7天': return [shiftDay(today, -6), today];
      case '近30天': return [shiftDay(today, -29), today];
      case '本月': return [monthStart(today), shiftDay(shiftMonth(today, 1), -1)];
      case '上月': return [shiftMonth(today, -1), shiftDay(monthStart(today), -1)];
      default: return ['', ''];
    }
  }

  function monthHtml(first, today, start, end, choosingEnd) {
    const offset = (parse(first).getUTCDay() + 6) % 7;
    const days = Number(shiftDay(shiftMonth(first, 1), -1).slice(-2));
    const cells = Array.from({length: days}, (_, index) => {
      const value = first.slice(0, 8) + String(index + 1).padStart(2, '0');
      const endpoint = value === start || value === end;
      const inRange = start && end && value >= start && value <= end;
      return '<button type="button" data-day="' + value + '" aria-label="' + value +
        '" aria-pressed="' + Boolean(inRange || endpoint) + '"' +
        (choosingEnd && value < start ? ' disabled' : '') +
        ' class="calendar-day' + (endpoint ? ' endpoint' : '') +
        (inRange ? ' in-range' : '') + (value === today ? ' today' : '') + '">' + (index + 1) + '</button>';
    });
    return '<section><h3>' + first.slice(0, 4) + '年' + Number(first.slice(5, 7)) +
      '月</h3><div class="calendar-days">' +
      ['一', '二', '三', '四', '五', '六', '日'].map(x => '<span>' + x + '</span>').join('') +
      '<span></span>'.repeat(offset) + cells.join('') + '</div></section>';
  }

  function mount(root, selected, onCommit) {
    const trigger = root.querySelector('.calendar-trigger');
    const panel = root.querySelector('.calendar-panel');
    const today = beijingToday();
    const startInput = root.querySelector('[name="start_date"]');
    const endInput = root.querySelector('[name="end_date"]');
    const presetInput = root.querySelector('[name="date_preset"]');
    let month, choosing, start, end;
    let geometryEvents;
    function placePanel() {
      if (!panel.isConnected) { geometryEvents?.abort(); return; }
      const margin=10, box=trigger.getBoundingClientRect();
      const vw=document.documentElement.clientWidth, vh=window.innerHeight;
      const small=vw<=600;
      // On a small screen place the picker centrally rather than below the fold.
      const width=Math.min(small ? 480 : 700, vw-2*margin);
      panel.style.width=width+'px';
      panel.style.maxHeight=Math.max(1,vh-2*margin)+'px';
      const height=panel.getBoundingClientRect().height;
      const top=small ? (vh-height)/2 :
        (box.bottom+7+height<=vh-margin ? box.bottom+7 : box.top-height-7);
      panel.style.left=Math.max(margin, Math.min(small ? (vw-width)/2 : box.left, vw-width-margin))+'px';
      panel.style.top=Math.max(margin,Math.min(top, vh-height-margin))+'px';
    }

    function updateLabel() {
      const [from, to] = [startInput.value, endInput.value];
      root.querySelector('#appointment-range').textContent = from && to ? from + ' 至 ' + to : '全部时间';
    }

    function close(focus = false) {
      geometryEvents?.abort();
      panel.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
      if (focus) trigger.focus();
    }

    function draw(focusSelector) {
      const active = choosing ? '自定义' : presetInput.value;
      panel.innerHTML = '<div class="care-dialog-head"><strong>' + panel.getAttribute('aria-label') + '</strong>' +
        '<button type="button" class="care-layer-close" aria-label="关闭" title="关闭" data-calendar-close>×</button></div>' +
        '<div class="calendar-scroll"><div class="calendar-presets" aria-label="快捷日期">' +
        presets.map(label => '<button type="button" data-preset="' + label + '" aria-pressed="' +
          (active === label) + '">' + label + '</button>').join('') +
        '</div><div class="calendar-content"><div class="calendar-header">' +
        '<button type="button" data-month="-1" aria-label="上个月">‹</button><span aria-live="polite">' +
        (choosing ? (start ? '请选择结束日期' : '请选择开始日期') : '点击日期选择范围') +
        '</span><button type="button" data-month="1" aria-label="下个月">›</button></div>' +
        '<div class="calendar-months">' + monthHtml(month, today, start, end, choosing && !end) +
        monthHtml(shiftMonth(month, 1), today, start, end, choosing && !end) + '</div>' +
        '<p class="calendar-footer">' + (start ? start + (end ? ' 至 ' + end : ' 至 待选择') : '不限日期') +
        ' · 北京时间</p></div></div>';
      placePanel();
      if (focusSelector) panel.querySelector(focusSelector)?.focus({preventScroll:true});
    }

    function commit(preset, picked) {
      [startInput.value, endInput.value] = picked;
      presetInput.value = preset;
      updateLabel();
      close(true);
      onCommit?.();
    }

    startInput.value = selected.start_date || '';
    endInput.value = selected.end_date || '';
    presetInput.value = selected.date_preset || '全部时间';
    updateLabel();
    trigger.onclick = () => {
      if (!panel.hidden) {
        close();
        return;
      }
      start = startInput.value;
      end = endInput.value;
      choosing = false;
      month = monthStart(start || today);
      panel.hidden = false;
      trigger.setAttribute('aria-expanded', 'true');
      geometryEvents?.abort();
      geometryEvents=new AbortController();
      const opts={signal:geometryEvents.signal,passive:true};
      window.addEventListener('resize',placePanel,opts);
      window.addEventListener('scroll',placePanel,opts);
      draw('[data-preset][aria-pressed="true"]');
    };

    root.addEventListener('focusout', event => {
      if (!root.contains(event.relatedTarget) && event.relatedTarget) close();
    });
    root.addEventListener('keydown', event => {
      if (event.key === 'Escape' && !panel.hidden) {
        event.preventDefault();
        close(true);
      }
    });
    panel.onclick = event => {
      const button = event.target.closest('button');
      if (!button) return;
      if (button.hasAttribute('data-calendar-close')) { close(true); return; }
      const {preset, month: shift, day} = button.dataset;
      if (preset === '自定义') {
        choosing = true;
        start = end = '';
        draw('[data-day="' + month + '"]');
      } else if (preset) {
        commit(preset, range(preset, today));
      } else if (shift) {
        const next = shiftMonth(month, Number(shift));
        if (next >= '1900-01-01' && next < '2100-01-01') month = next;
        draw('[data-month="' + shift + '"]');
      } else if (day && (!choosing || !start)) {
        choosing = true;
        start = day;
        end = '';
        draw('[data-day="' + day + '"]');
      } else if (day && day >= start) {
        commit('自定义', [start, day]);
      }
    };
    return () => close();
  }

  return {mount};
})();
