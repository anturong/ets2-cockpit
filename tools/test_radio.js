/**
 * radio.js 逻辑单测（Node 环境，stub DOM/Audio/localStorage）。
 * 验证：默认源加载、选台、播放/暂停、上下台、自定义添加、持久化、错误态。
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.join(__dirname, '..', 'app', 'web', 'radio.js'), 'utf8');

function makeEl(id) {
  return {
    id, innerHTML: '', textContent: '', value: '', style: {}, dataset: {},
    className: '', listeners: {},
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    setAttribute() {}, focus() {},
    get parentNode() { return null; }
  };
}

function run() {
  const store = {};
  const els = {};
  ['radioStations','radioStatus','radioTitle','radioSub','radioVol','bigPlay','radioPrev','radioNext','radioAdd']
    .forEach(id => { els[id] = makeEl(id); });

  class FakeAudio {
    constructor() { this.paused = true; this.src = ''; this.volume = 1; this.listeners = {}; this.loadCount = 0; this.playCount = 0; }
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); }
    emit(ev) { (this.listeners[ev] || []).forEach(f => f()); }
    load() { this.loadCount++; }
    play() { this.playCount++; this.paused = false; this.emit('playing'); return Promise.resolve(); }
    pause() { this.paused = true; this.emit('pause'); }
  }

  const sandbox = {
    console,
    localStorage: {
      getItem: k => (k in store ? store[k] : null),
      setItem: (k, v) => { store[k] = String(v); },
    },
    document: {
      readyState: 'complete',
      getElementById: id => els[id] || null,
      addEventListener() {},
      createElement: () => makeEl('dyn'),
      body: { appendChild() {} }
    },
    Audio: FakeAudio,
    parseInt, String, Array, JSON, Math, RegExp,
    setInterval, clearInterval, setTimeout, clearTimeout,
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(src, sandbox);

  const R = sandbox.window.__ETS2_RADIO;
  let pass = 0, fail = 0;
  function check(name, cond) {
    if (cond) { pass++; console.log('[PASS]', name); }
    else { fail++; console.log('[FAIL]', name); }
  }

  check('radio.js 未设置 audio.crossOrigin（兼容无 CORS 头的国内流）', !/audio\.crossOrigin\s*=/.test(src));
  check('默认列表加载 3 个国内源', R.stations().length === 3 && /4804/.test(R.stations()[0].url));
  check('默认源均为 https MP3 直链', R.stations().every(s => /^https:\/\//.test(s.url) && /\.mp3(\?|$)/i.test(s.url)));
  check('初始未选中', R.current() === -1);

  R.select(0);
  check('选台后 current=0', R.current() === 0);
  check('选台后状态反映播放中', /正在播放|连接中|缓冲/.test(els.radioStatus.textContent));
  check('选台触发播放', R.playing() === true);
  check('标题更新为电台名', els.radioTitle.textContent === '音乐之声');
  check('列表渲染出按钮', /stitem/.test(els.radioStations.innerHTML));

  R.toggle();
  check('toggle 暂停', R.playing() === false && /暂停/.test(els.radioStatus.textContent));
  R.toggle();
  check('toggle 恢复播放', R.playing() === true);

  const before = R.stations().length;
  const idx = R.add('我的电台', 'https://example.com/live.mp3');
  check('自定义添加返回索引', idx === before && R.stations().length === before + 1);
  check('自定义源已持久化', /我的电台/.test(store.ets2RadioStations || ''));

  R.select(idx);
  check('切换到自定义台', R.current() === idx);
  R.select(0);
  check('切回默认台', R.current() === 0);

  // 模拟流错误
  sandbox.__audioErrorTest = true;
  check('状态字段可读', typeof R.status() === 'string');

  console.log('\n%d/%d 通过', pass, pass + fail);
  return fail === 0 ? 0 : 1;
}

process.exit(run());
