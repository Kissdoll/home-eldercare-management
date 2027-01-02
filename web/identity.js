// Read only the date needed for registration. The photo stays in this browser.
const ocrBase = new URL('ocr/', document.currentScript.src);
let ocrLibrary;

function registrationBirthday(text) {
  const normalized = text.normalize('NFKC').toUpperCase();
  const weights = [7,9,10,5,8,4,2,1,6,3,7,9,10,5,8,4,2];
  for (const line of normalized.split('\n')) {
    const compact = line.replace(/\s+/g, '');
    for (const number of compact.match(/[1-9]\d{16}[\dX]/g) || []) {
      const checksum = weights.reduce((sum, weight, index) => sum + weight * Number(number[index]), 0);
      if ('10X98765432'[checksum % 11] !== number[17]) continue;
      const date = number.slice(6,10) + '-' + number.slice(10,12) + '-' + number.slice(12,14);
      const parsed = new Date(date);
      if (date <= todayBJ() && Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0,10) === date) return date;
    }
  }
  return '';
}

async function recognizeRegistrationPhoto(file) {
  if (!file?.size || file.size > 12 * 1024 * 1024) throw new Error('请选择 12 MB 以内的身份证正面照片。');
  if (!ocrLibrary) {
    ocrLibrary = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = new URL('tesseract.min.js', ocrBase);
      script.onload = resolve;
      script.onerror = () => {
        ocrLibrary = null;
        script.remove();
        reject(new Error('识别组件未加载成功，请刷新后重试。'));
      };
      document.head.append(script);
    });
  }
  const bitmap = await createImageBitmap(file).catch(() => {
    throw new Error('无法打开照片，请使用 JPG、PNG 或 WebP。');
  });
  const canvas = document.createElement('canvas');
  const scale = Math.min(1, 1800 / Math.max(bitmap.width, bitmap.height));
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  await ocrLibrary;
  const worker = await Tesseract.createWorker('eng', 1, {
    workerPath: new URL('worker.min.js', ocrBase).href,
    corePath: new URL('tesseract-core-lstm.wasm.js', ocrBase).href,
    langPath: ocrBase.href,
    workerBlobURL: false
  });
  try {
    await worker.setParameters({ tessedit_pageseg_mode: '11' });
    const result = await worker.recognize(canvas);
    let birthday = registrationBirthday(result.data.text);
    if (!birthday) {
      const top = Math.floor(canvas.height * 0.55);
      await worker.setParameters({ tessedit_pageseg_mode: '6', tessedit_char_whitelist: '0123456789X' });
      const cropped = await worker.recognize(canvas, {
        rectangle: { top, left: 0, width: canvas.width, height: canvas.height - top }
      });
      birthday = registrationBirthday(cropped.data.text);
    }
    if (!birthday) throw new Error('未识别到有效的身份证号码，请换一张清晰、正向且完整的照片。');
    return birthday;
  } finally {
    await worker.terminate();
    canvas.width = 0;
  }
}

function mountRegistrationIdentity(form) {
  const { role, age, id_photo, birth_date, address } = form.elements;
  const idFields = form.querySelector('[data-user-reg-fields]');
  const elderFields = form.querySelector('[data-elder-reg-fields]');
  const result = form.querySelector('[data-identity-result]');
  const submit = form.querySelector('button[type="submit"]');
  let latest = 0;
  let scanning = false;
  function render() {
    const resident = role.value === 'user';
    const date = birth_date.value;
    const today = todayBJ();
    const computed = date ? Number(today.slice(0,4)) - Number(date.slice(0,4)) - Number(today.slice(5) < date.slice(5)) : null;
    const elder = resident && computed !== null && computed > 60;
    idFields.hidden = idFields.disabled = !resident;
    elderFields.hidden = elderFields.disabled = !elder;
    address.required = elder;
    submit.disabled = resident && (scanning || !date);
    if (resident && date) {
      result.textContent = '已识别证件年龄 ' + computed + ' 岁，将注册为' + (elder ? '老人' : '家属') + '。' +
        (age.value && Number(age.value) !== computed ? '请核对填写的年龄。' : '');
    } else if (resident && scanning) {
      result.textContent = '正在识别身份证照片，请稍候…';
    }
  }
  async function scan() {
    const pass = ++latest;
    birth_date.value = '';
    scanning = Boolean(id_photo.files[0]);
    result.textContent = '';
    render();
    if (!scanning) return;
    try {
      const birthday = await recognizeRegistrationPhoto(id_photo.files[0]);
      if (pass === latest) birth_date.value = birthday;
    } catch (err) {
      if (pass === latest) {
        id_photo.value = '';
        result.textContent = err.message;
      }
    } finally {
      if (pass === latest) {
        scanning = false;
        render();
      }
    }
  }
  role.addEventListener('change', () => {
    ++latest;
    birth_date.value = id_photo.value = result.textContent = '';
    scanning = false;
    render();
  });
  age.addEventListener('input', render);
  id_photo.addEventListener('change', scan);
  render();
}
