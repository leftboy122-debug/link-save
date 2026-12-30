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
console.log('OK');
