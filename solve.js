// Sandbox для qauth.js Qrator.
//
// Использование:
//   node solve.js <qrator_jsr_cookie> [qauth_path]
//
// Если qauth_path не задан — берётся recon_out/qauth.js (исходный сохранённый).
//
// Что делает:
//   1. Создаёт jsdom-страницу-заглушку (как у Qrator-challenge'а)
//   2. Шиммит navigator/screen/canvas/WebGL/AudioContext по записанному fingerprint
//   3. Перехватывает fetch и XMLHttpRequest
//   4. Загружает локальный qauth.js, даёт ему отработать
//   5. Когда qauth.js делает fetch на /__qrator/validate - перехватываем тело и печатаем в stdout
//
// Stdout: JSON {url, method, headers, body}
// Stderr: лог отладки

'use strict';

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const log = (...args) => console.error('[sandbox]', ...args);


const QRATOR_JSR = process.argv[2] || '';
if (!QRATOR_JSR) {
    log('FATAL: не передан qrator_jsr cookie');
    process.exit(2);
}

const FP_PATH = path.join(__dirname, 'recon_out', 'fingerprint.json');
const QAUTH_PATH = process.argv[3] || path.join(__dirname, 'recon_out', 'qauth.js');
const fp = JSON.parse(fs.readFileSync(FP_PATH, 'utf8'));
const qauthSrc = fs.readFileSync(QAUTH_PATH, 'utf8');
log('qauth source:', QAUTH_PATH, 'len=', qauthSrc.length);

const ORIGIN = 'https://lenta.com';


const challengeHTML = `<!DOCTYPE html>
<html><head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>
<link rel="icon" href="data:,"/>
<meta name="referrer" content="no-referrer" />
</head><body></body></html>`;

const dom = new JSDOM(challengeHTML, {
    url: ORIGIN + '/',
    referrer: ORIGIN + '/',
    contentType: 'text/html',
    pretendToBeVisual: true,
    runScripts: 'dangerously',
    resources: 'usable',
});
const window = dom.window;
const document = window.document;

// Кука как от Qrator. jsdom стрипит domain attribute и не сохраняет cookie на чужом scope,
// поэтому проще всего переопределить геттер document.cookie напрямую.
const COOKIE_STR = `qrator_jsr=${QRATOR_JSR.startsWith('qrator_jsr=') ? QRATOR_JSR.slice('qrator_jsr='.length) : QRATOR_JSR}`;
Object.defineProperty(window.document, 'cookie', {
    configurable: true,
    get() { return COOKIE_STR; },
    set(_) { /* qauth.js может попытаться поставить qrator_jsid - игнорируем */ },
});
log('cookie getter overridden, returns:', document.cookie);


const navProps = {
    userAgent: fp.navigator.userAgent,
    appVersion: fp.navigator.appVersion,
    appName: fp.navigator.appName,
    appCodeName: fp.navigator.appCodeName,
    platform: fp.navigator.platform,
    product: fp.navigator.product,
    productSub: fp.navigator.productSub,
    vendor: fp.navigator.vendor,
    vendorSub: fp.navigator.vendorSub,
    language: fp.navigator.language,
    languages: fp.navigator.languages,
    onLine: fp.navigator.onLine,
    cookieEnabled: fp.navigator.cookieEnabled,
    doNotTrack: fp.navigator.doNotTrack,
    hardwareConcurrency: fp.navigator.hardwareConcurrency,
    deviceMemory: fp.navigator.deviceMemory,
    maxTouchPoints: fp.navigator.maxTouchPoints,
    webdriver: false,
    pdfViewerEnabled: fp.navigator.pdfViewerEnabled,
};
for (const [k, v] of Object.entries(navProps)) {
    try {
        Object.defineProperty(window.navigator, k, { value: v, configurable: true, writable: false });
    } catch (e) { log('nav', k, 'fail:', e.message); }
}


function makePluginsArray(plugins) {
    const arr = plugins.map(p => {
        const plugin = { name: p.name, filename: p.filename, description: p.description, length: p.length };
        for (let i = 0; i < (p.mimeTypes || []).length; i++) plugin[i] = p.mimeTypes[i];
        return plugin;
    });
    arr.namedItem = name => arr.find(p => p.name === name) || null;
    arr.item = i => arr[i] || null;
    arr.refresh = () => {};
    return arr;
}
try {
    Object.defineProperty(window.navigator, 'plugins', { value: makePluginsArray(fp.navigator.plugins), configurable: true });
} catch (e) { log('plugins shim fail:', e.message); }


for (const [k, v] of Object.entries(fp.screen)) {
    if (v == null) continue;
    try { Object.defineProperty(window.screen, k, { value: v, configurable: true }); } catch (e) {}
}
try { Object.defineProperty(window, 'innerWidth', { value: fp.window.innerWidth, configurable: true }); } catch (e) {}
try { Object.defineProperty(window, 'innerHeight', { value: fp.window.innerHeight, configurable: true }); } catch (e) {}
try { Object.defineProperty(window, 'outerWidth', { value: fp.window.outerWidth, configurable: true }); } catch (e) {}
try { Object.defineProperty(window, 'outerHeight', { value: fp.window.outerHeight, configurable: true }); } catch (e) {}
try { Object.defineProperty(window, 'devicePixelRatio', { value: fp.window.devicePixelRatio, configurable: true }); } catch (e) {}


const canvasProto = window.HTMLCanvasElement.prototype;
canvasProto.toDataURL = function () { return fp.canvas.dataURL; };
canvasProto.toBlob = function (cb) {
    const dataURL = fp.canvas.dataURL;
    const b = Buffer.from(dataURL.split(',')[1], 'base64');
    setTimeout(() => cb(new window.Blob([b], { type: 'image/png' })), 0);
};

// 2D context - minimal stub так чтобы методы не падали
const fakeCtx2D = {
    fillStyle: '#000', strokeStyle: '#000', font: '10px sans-serif', textBaseline: 'alphabetic',
    fillText() {}, strokeText() {}, fillRect() {}, strokeRect() {}, clearRect() {},
    beginPath() {}, closePath() {}, moveTo() {}, lineTo() {}, arc() {}, fill() {}, stroke() {},
    save() {}, restore() {}, translate() {}, rotate() {}, scale() {},
    measureText: (text) => ({ width: text.length * 7, actualBoundingBoxAscent: 10, actualBoundingBoxDescent: 2,
        actualBoundingBoxLeft: 0, actualBoundingBoxRight: text.length * 7 }),
    getImageData: (x, y, w, h) => ({ data: new Uint8ClampedArray(w * h * 4), width: w, height: h }),
    putImageData() {}, drawImage() {}, createLinearGradient: () => ({ addColorStop() {} }),
    createRadialGradient: () => ({ addColorStop() {} }),
    canvas: null,
    isPointInPath: () => false,
    setTransform() {}, transform() {}, resetTransform() {},
    globalAlpha: 1, globalCompositeOperation: 'source-over', lineWidth: 1, lineCap: 'butt', lineJoin: 'miter',
    miterLimit: 10, lineDashOffset: 0, shadowOffsetX: 0, shadowOffsetY: 0, shadowBlur: 0, shadowColor: 'rgba(0,0,0,0)',
    setLineDash() {}, getLineDash: () => [],
};

// WebGL context shim
const webglParams = {
    0x1F00: fp.webgl.vendor,              
    0x1F01: fp.webgl.renderer,       
    0x1F02: fp.webgl.version,           
    0x8B8C: fp.webgl.shadingLanguageVersion,  
    0x0D33: fp.webgl.maxTextureSize,       
    0x84E8: fp.webgl.maxRenderbufferSize,  
    0x0D3A: fp.webgl.maxViewportDims,         
    0x846D: fp.webgl.aliasedPointSizeRange,  
    0x846E: fp.webgl.aliasedLineWidthRange,  
    0x9245: fp.webgl.unmaskedVendor,        
    0x9246: fp.webgl.unmaskedRenderer,     
};
function makeWebGL() {
    return {
        VENDOR: 0x1F00, RENDERER: 0x1F01, VERSION: 0x1F02, SHADING_LANGUAGE_VERSION: 0x8B8C,
        MAX_TEXTURE_SIZE: 0x0D33, MAX_RENDERBUFFER_SIZE: 0x84E8, MAX_VIEWPORT_DIMS: 0x0D3A,
        ALIASED_POINT_SIZE_RANGE: 0x846D, ALIASED_LINE_WIDTH_RANGE: 0x846E,
        getParameter(p) { return webglParams[p] !== undefined ? webglParams[p] : 0; },
        getExtension(name) {
            if (name === 'WEBGL_debug_renderer_info') {
                return { UNMASKED_VENDOR_WEBGL: 0x9245, UNMASKED_RENDERER_WEBGL: 0x9246 };
            }
            return null;
        },
        getSupportedExtensions() { return fp.webgl.extensions || []; },
        createBuffer: () => ({}), createProgram: () => ({}), createShader: () => ({}),
        createTexture: () => ({}), createFramebuffer: () => ({}), createRenderbuffer: () => ({}),
        bindBuffer() {}, bindTexture() {}, bindFramebuffer() {}, bindRenderbuffer() {},
        bufferData() {}, texImage2D() {}, texParameteri() {}, viewport() {},
        clearColor() {}, clear() {}, enable() {}, disable() {},
        shaderSource() {}, compileShader() {}, attachShader() {}, linkProgram() {}, useProgram() {},
        getShaderParameter: () => true, getProgramParameter: () => true,
        getShaderInfoLog: () => '', getProgramInfoLog: () => '',
        getAttribLocation: () => 0, getUniformLocation: () => ({}),
        vertexAttribPointer() {}, enableVertexAttribArray() {}, disableVertexAttribArray() {},
        drawArrays() {}, drawElements() {}, readPixels() {},
        uniform1f() {}, uniform1i() {}, uniform2f() {}, uniform2i() {}, uniform3f() {}, uniform3i() {},
        uniform4f() {}, uniform4i() {}, uniformMatrix2fv() {}, uniformMatrix3fv() {}, uniformMatrix4fv() {},
        canvas: null,
    };
}

const origGetContext = canvasProto.getContext;
canvasProto.getContext = function (type) {
    if (type === '2d') {
        const ctx = Object.create(fakeCtx2D);
        ctx.canvas = this;
        return ctx;
    }
    if (type === 'webgl' || type === 'experimental-webgl' || type === 'webgl2') {
        const ctx = makeWebGL();
        ctx.canvas = this;
        return ctx;
    }
    return null;
};

let captured = null;
let resolveCapture;
const captureP = new Promise(r => { resolveCapture = r; });

const realFetch = (url, opts) => {
    return new Promise((resolve, reject) => {
        log('fetch (passthrough denied):', url);
        reject(new Error('fetch shim: not implemented for ' + url));
    });
};

window.fetch = function (url, opts) {
    const u = (typeof url === 'string') ? url : (url && url.url) || String(url);
    log('fetch ->', u, opts && opts.method);
    if (u.includes('/__qrator/validate')) {
        captured = {
            url: u.startsWith('http') ? u : ORIGIN + u,
            method: (opts && opts.method) || 'GET',
            headers: (opts && opts.headers) || {},
            body: (opts && opts.body) || null,
        };
        log('CAPTURED validate fetch:', captured.url, 'body len:', captured.body && captured.body.length);
        resolveCapture(captured);
        return Promise.resolve({
            ok: true, status: 200, statusText: 'OK',
            headers: new window.Headers(),
            text: () => Promise.resolve(''),
            json: () => Promise.resolve({}),
            arrayBuffer: () => Promise.resolve(new ArrayBuffer(0)),
        });
    }
    return realFetch(u, opts);
};

const RealXHR = window.XMLHttpRequest;
class FakeXHR {
    constructor() {
        this.readyState = 0; this.status = 0; this.responseText = ''; this.response = '';
        this._headers = {}; this.responseHeaders = '';
    }
    open(method, url, async) { this._method = method; this._url = url; this.readyState = 1; }
    setRequestHeader(k, v) { this._headers[k] = v; }
    send(body) {
        const u = this._url || '';
        log('XHR ->', this._method, u);
        if (u.includes('/__qrator/validate')) {
            captured = { url: u.startsWith('http') ? u : ORIGIN + u, method: this._method, headers: this._headers, body };
            log('CAPTURED validate XHR:', captured.url, 'body len:', body && body.length);
            resolveCapture(captured);
        }
        this.readyState = 4; this.status = 200; this.responseText = ''; this.response = '';
        if (this.onreadystatechange) try { this.onreadystatechange(); } catch (e) {}
        if (this.onload) try { this.onload(); } catch (e) {}
    }
    abort() {}
    getAllResponseHeaders() { return ''; }
    getResponseHeader() { return null; }
    addEventListener(ev, h) { this['on' + ev] = h; }
}
window.XMLHttpRequest = FakeXHR;

class FakeOfflineAudioContext {
    constructor(channels, length, sampleRate) {
        this.sampleRate = sampleRate || fp.audio.sampleRate || 44100;
        this.length = length;
        this.destination = {
            channelCount: fp.audio.channelCount, channelCountMode: fp.audio.channelCountMode,
            channelInterpretation: fp.audio.channelInterpretation, maxChannelCount: fp.audio.maxChannelCount,
            numberOfInputs: fp.audio.numberOfInputs, numberOfOutputs: fp.audio.numberOfOutputs,
        };
        this.currentTime = 0;
    }
    createOscillator() { return { type: 'sine', frequency: { value: 0 }, connect() {}, start() {}, stop() {}, disconnect() {} }; }
    createAnalyser() { return { fftSize: 2048, frequencyBinCount: 1024, getFloatFrequencyData() {}, getByteFrequencyData() {}, connect() {}, disconnect() {} }; }
    createGain() { return { gain: { value: 1 }, connect() {}, disconnect() {} }; }
    createDynamicsCompressor() { return { threshold:{value:0}, knee:{value:0}, ratio:{value:0}, attack:{value:0}, release:{value:0}, connect(){}, disconnect(){} }; }
    createScriptProcessor() { return { connect(){}, disconnect(){}, onaudioprocess:null }; }
    startRendering() {
        return Promise.resolve({
            length: this.length, sampleRate: this.sampleRate, numberOfChannels: 1,
            getChannelData: () => new Float32Array(this.length),
        });
    }
    suspend() { return Promise.resolve(); }
    resume() { return Promise.resolve(); }
}
window.OfflineAudioContext = FakeOfflineAudioContext;
window.webkitOfflineAudioContext = FakeOfflineAudioContext;
window.AudioContext = class extends FakeOfflineAudioContext { constructor() { super(2, 0, 44100); } };
window.webkitAudioContext = window.AudioContext;


if (!window.crypto || !window.crypto.subtle) {
    const { webcrypto } = require('node:crypto');
    Object.defineProperty(window, 'crypto', { value: webcrypto, configurable: true });
    log('crypto.subtle injected via node:crypto');
}


window.addEventListener('error', (e) => {
    log('[window.error]', e.message, 'at', e.filename, e.lineno);
});
window.addEventListener('unhandledrejection', (e) => {
    log('[unhandled]', e.reason && (e.reason.stack || e.reason.message || String(e.reason)));
});

const origST = window.setTimeout;
const origSI = window.setInterval;
let stCount = 0;
window.setTimeout = function (fn, ms, ...args) {
    stCount++;
    if (stCount <= 30) log(`setTimeout(${ms || 0}ms) #${stCount}`);
    return origST(fn, ms, ...args);
};
window.setInterval = function (fn, ms, ...args) {
    log(`setInterval(${ms}ms)`);
    return origSI(fn, ms, ...args);
};

const noop = () => {};
window.console = { log: noop, warn: noop, info: noop, debug: noop, error: noop, trace: noop, dir: noop, group: noop, groupEnd: noop, table: noop, assert: noop };


log('about to inject qauth.js, length:', qauthSrc.length);
try {
    const script = document.createElement('script');
    script.textContent = qauthSrc;
    document.head.appendChild(script);
    log('qauth.js script tag inserted, setTimeouts so far:', stCount);
    const keys = Object.keys(window).filter(k => !['navigator','document','console','window','self','location','localStorage','sessionStorage'].includes(k));
    log('window keys after qauth.js (sample):', keys.slice(0, 20));
} catch (e) {
    log('qauth.js error:', e.message, e.stack);
}


const TIMEOUT_MS = 15000;
Promise.race([
    captureP,
    new Promise((_, rej) => setTimeout(() => rej(new Error('TIMEOUT waiting for /__qrator/validate fetch')), TIMEOUT_MS)),
]).then(c => {
    process.stdout.write(JSON.stringify(c, null, 2) + '\n');
    process.exit(0);
}).catch(e => {
    log('FAILED:', e.message);
    process.exit(1);
});
