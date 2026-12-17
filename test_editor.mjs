// Exercise the actual page boot code without a video or a listening server.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {runInNewContext} from 'node:vm';

const html = readFileSync(new URL('./editor.html', import.meta.url), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function element() {
  return {
    children: [], dataset: {}, classList: {toggle() {}}, setAttribute() {},
    removeAttribute(key) {delete this[key]}, pause() {}, load() {},
    append(...children) {this.children.push(...children)},
    replaceChildren() {this.children = []}
  };
}

async function boot(url, reply) {
  const requests = [];
  const elements = Object.fromEntries([...html.matchAll(/<[^>]*\bid="([^"]+)"[^>]*>/g)]
    .map(([tag, id]) => [id, {...element(), hidden: tag.includes(' hidden'), textContent: ''}]));
  elements.video.readyState = 0;
  elements.format.value = html.match(/<option value="(\w+)"/)[1];
  const location = new URL(url);
  const document = {getElementById: id => elements[id], createElement: element};
  runInNewContext(script, {
    location, document, setTimeout, clearTimeout,
    fetch: async (path, options) => {
      requests.push(new URL(path, location).href);
      if (!reply) throw new TypeError('Failed to fetch');
      return typeof reply === 'function' ? reply(path, options) : reply;
    }
  });
  await new Promise(resolve => setImmediate(resolve));
  return {requests, elements, document};
}

test('opening editor.html from disk never fetches a file URL', async () => {
  const {requests, elements} = await boot('file:///example/dance-fancam/editor.html');
  assert.deepEqual(requests, []);
  assert.equal(elements.editor.hidden, true);
  assert.equal(elements.launch.hidden, false);
  assert.match(html, /群舞直拍\.app/);
});

test('a stopped preview gives restart instructions and keeps the editor hidden', async () => {
  const {requests, elements} = await boot('http://127.0.0.1:9000/session/');
  assert.deepEqual(requests, ['http://127.0.0.1:9000/session/state']);
  assert.equal(elements.launch.hidden, false);
  assert.equal(elements.editor.hidden, true);
  assert.match(elements.reason.textContent, /服务/);
});

test('the local server initializes the editor and both formats', async () => {
  const info = {width: 1280, height: 720, duration: 29.6};
  const views = ['full','close'].flatMap(mode => [1,2,3].map(id =>
    ({id, mode, w: 300, h: 400, zoom: 1, dx: 0, dy: 0})));
  const {elements} = await boot('http://127.0.0.1:9000/session/', Response.json({info, views, key:'a1', job:{stage:'idle'}}));
  assert.equal(elements.launch.hidden, true);
  assert.equal(elements.editor.hidden, false);
  assert.equal(elements.video.src, 'video/a1');
  assert.equal(elements.grid.children.length, 3);
  assert.equal(elements.modes.children.length, 2);
  assert.equal(elements.save.textContent, '导出 6 条直拍');
});

test('choose, then drop on the same page, process directly without playing anything', async () => {
  const calls = [];
  const {elements,document} = await boot('http://127.0.0.1:9000/session/', (route, options) => {
    if (route === 'state') return Response.json({job:{stage:'idle'}});
    if (route === 'status') return Response.json({stage:'done',count:6,folder:'Desktop/output'});
    calls.push({route,options});
    return Response.json({accepted:true},{status:202});
  });
  assert.equal(elements.importer.hidden,false);
  const file = {name:'group.MP4',size:170};
  elements.file.files=[file];
  const first = elements.file.onchange();
  assert.equal(elements.choose.disabled,true);
  await first;
  assert.equal(elements.file.value,'');
  assert.equal(elements.choose.disabled,false);
  assert.equal(calls[0].options.body,file);
  assert.equal(calls[0].options.headers['Content-Type'],'application/octet-stream');
  assert.equal(calls[0].route,'import/both');
  assert.match(elements.notice.textContent,/处理完成.*6.*Desktop/);
  elements.format.value='full';
  let prevented=false;
  await document.ondrop({preventDefault(){prevented=true},dataTransfer:{files:[{name:'second.mov',size:130}]}});
  assert.equal(prevented,true);
  assert.equal(calls[1].route,'import/full');
  assert.equal(elements.editor.hidden,true);
  assert.equal(elements.video.src,undefined);
});

test('invalid input and processing failure allow another selection', async () => {
  const {elements,requests} = await boot('http://127.0.0.1:9000/session/', route => {
    if (route==='state') return Response.json({job:{stage:'idle'}});
    return Response.json({error:'文件损坏'},{status:400});
  });
  elements.file.files=[{name:'a.jpg',size:10}];
  await elements.file.onchange();
  assert.equal(requests.length,1);
  elements.file.files=[{name:'a.mp4',size:123}];
  await elements.file.onchange();
  assert.match(elements.notice.textContent,/文件损坏/);
  assert.equal(elements.choose.disabled,false);
  assert.equal(elements.meter.hidden,true);
});

test('direct AI enhancement keeps the entire video and skips preview', async () => {
  const {elements,requests,document} = await boot('http://127.0.0.1:9000/session/', route => {
    if(route==='state')return Response.json({job:{stage:'idle'}});
    if(route==='status')return Response.json({stage:'done',count:1,folder:'Desktop/test'});
    return Response.json({accepted:true},{status:202});
  });
  elements.format.value='single';
  elements.quality.value='off';
  elements.format.onchange();
  assert.equal(elements.quality.value,'detail');
  await document.ondrop({preventDefault(){},dataTransfer:{files:[{name:'01.mp4',size:125}]}});
  assert.ok(requests[1].endsWith('/import/detail-single'));
  assert.equal(elements.video.src,undefined);
  assert.equal(elements.quality.disabled,false);
  assert.match(elements.notice.textContent,/处理完成.*1/);
  elements.quality.value='fast';
  elements.format.value='full';
  elements.file.files=[{name:'group.mov',size:234}];
  await elements.file.onchange();
  assert.ok(requests[3].endsWith('/import/fast-full'));
});
