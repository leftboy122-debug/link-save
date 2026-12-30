const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const src = fs.readFileSync('bookmark.js','utf8');
const html = fs.readFileSync('index.html','utf8').split('<script>')[1].split('</script>')[0];
new vm.Script(html);
const frame = 'https://example.org/player.html';
const stream = 'https://example.org/main.m3u8?x=1';
function mock(href, width, urls, frames=[]) {
  const video = {clientWidth:width, clientHeight:width, currentSrc:'blob:test',querySelectorAll:()=>[]};
  return {document:{location:{href},baseURI:href,getElementById:()=>null,
    querySelectorAll:key=>key==='video'?[video]:key.startsWith('iframe')?frames:[]},
    performance:{getEntriesByType:()=>urls.map(name=>({name}))}};
}
const urls = [], child = mock(frame,950,urls);
const window = mock('https://example.org/',163,Array.from({length:10},(_,i)=>'https://example.org/'+i+'.mp4'),[{src:frame,contentWindow:child,contentDocument:child.document}]);
const context = {window, document:window.document, URL};
vm.runInNewContext(src.slice(0,src.indexOf('  // 늦게'))+'this.scan=()=>{collect();return [...videos].sort((a,b)=>b[1].score-a[1].score)};})();',context);
assert.equal(context.scan().length,11);
urls.push(stream);
const [url, data] = context.scan()[0];
assert.equal(url,stream);
assert.equal(data.ref,frame);
urls.pop();
assert(!context.scan().some(([url])=>url===stream));
window.document.location.href = 'https://darkgg13.com/kor/example';
child.document.location.href = 'https://darkgg13.com/player.html';
assert.equal(context.scan().length, 0);
urls.push(stream);
assert.equal(context.scan().length, 1);
assert.equal(context.scan()[0][1].ref, child.document.location.href);

const playlist = 'https://tech.watanabealone.site/sample/master.txt';
const iframe = window.document.querySelectorAll('iframe')[0];
iframe.src = 'https://darkgg13.com/player.html?src='+encodeURIComponent(playlist);
iframe.clientWidth = 1350;
iframe.clientHeight = 720;
assert.equal(context.scan()[0][0],playlist);
iframe.src = 'https://example.org/player.html?src='+encodeURIComponent(playlist);
assert(!context.scan().some(([url])=>url===playlist));

async function submit(value) {
  const nodes = {url:{value}}, location = {href:'https://example.org/'};
  const document = {
    createElement:()=>({}), querySelectorAll:()=>[],
    getElementById:id=>nodes[id]??={replaceChildren(){},append(a){this.link=a.href}}
  };
  await vm.runInNewContext(html+';save()', {URL,document,location,TextEncoder,btoa,
    fetch:async()=>({ok:true,text:async()=>src})});
  assert.match(location.href,/^ashell:/);
  const encoded = decodeURIComponent(location.href).split('--b64=')[1];
  assert.equal(Buffer.from(encoded,'base64url').toString(), value);
  return nodes.source.link;
}
(async()=>{
  const comic = 'https://toptoon.com/comic/ep_view/example/121/rent';
  assert.equal(await submit(comic),comic);
  assert.equal(await submit('https://darkgg12.com/kor/테스트?token=a'),'https://darkgg13.com/kor/'+encodeURIComponent('테스트'));
  assert.equal(await submit('https://example.org/movie.mp4'),undefined);
  console.log('OK');
})();
