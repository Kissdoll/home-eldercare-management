
(async () => {
  const models = {
    haru: {file: 'haru/haru.model3.json', tap: 'Tap'},
    hiyori: {file: 'hiyori/hiyori.model3.json', tap: 'TapBody'},
  };
  const selected = models[new URLSearchParams(location.search).get('model')] || models.haru;
  const stage = document.querySelector('#avatar-stage');
  const status = document.querySelector('#avatar-status');
  let app, model, observer;
  let speakingUntil = 0;
  try {
    app = new PIXI.Application({backgroundAlpha: 0, antialias: true, resolution: Math.min(devicePixelRatio || 1, 2), autoDensity: true});
    stage.append(app.view);
    model = await PIXI.live2d.Live2DModel.from(selected.file, {autoInteract: false});
    app.stage.addChild(model);
    const size = {width: model.width, height: model.height};
    const fit = () => {
      app.renderer.resize(Math.max(1, stage.clientWidth), Math.max(1, stage.clientHeight));
      const scale = Math.min(app.screen.width * 1.05 / size.width, app.screen.height * 1.22 / size.height);
      model.scale.set(scale);
      model.position.set((app.screen.width - size.width * scale) / 2, 6);
    };
    observer = new ResizeObserver(fit);
    observer.observe(stage);
    fit();
    status.hidden = true;
    document.body.dataset.avatarReady = 'true';
    stage.addEventListener('pointerup', () => model.motion(selected.tap, 0));
    window.addEventListener('message', event => {
      if (event.origin === location.origin && event.source === parent && event.data?.type === 'eldercare-speaking') {
        speakingUntil = Date.now() + Math.min(Math.max(0, Number(event.data.ms) || 0), 25000);
      }
    });
    model.internalModel.on('beforeModelUpdate', () => {
      if (Date.now() < speakingUntil) {
        const mouth = 0.16 + 0.38 * Math.abs(Math.sin(performance.now() / 75));
        model.internalModel.coreModel.setParameterValueById('ParamMouthOpenY', mouth);
      }
    });
  } catch {
    status.textContent = '当前无法显示数字人，可以继续使用文字和语音问答。';
  }
  window.addEventListener('pagehide', () => {
    observer?.disconnect();
    app?.destroy(true, {children: true, texture: true, baseTexture: true});
  }, {once: true});
})();
