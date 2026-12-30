// 사파리 북마크로 실행한다. 지금 보이는 페이지에서 영상 주소와 이미지를 찾아 저장 창을 띄운다.
// __SCRIPT__는 index.html이 save.py 주소로 바꾼다. 로그인 쿠키는 읽거나 보내지 않는다.
(() => {
  const ID = 'link-save-panel';
  document.getElementById(ID)?.remove();
  const images = new Set(), videos = new Map();
  const canShare = (() => { try { return navigator.canShare({files: [new File(['x'], 'x.jpg', {type: 'image/jpeg'})]}); } catch { return false; } })();

  const absolute = (u, base) => { try { const x = new URL(u, base); return /^https?:$/.test(x.protocol) ? x.href : null; } catch { return null; } };
  const path = u => new URL(u).pathname.toLowerCase();
  const isStream = u => /\.(m3u8|mpd)$/.test(path(u));
  const isFile = u => /\.(mp4|m4v|mov|webm)$/.test(path(u));

  function documents(win = window, out = []) {
    try {
      out.push([win.document, win]);
      for (const f of win.document.querySelectorAll('iframe')) if (f.contentWindow) documents(f.contentWindow, out);
    } catch {} // 다른 사이트의 iframe은 들여다볼 수 없다
    return out;
  }
  function biggest(srcset) {
    const all = [...srcset.matchAll(/(\S+)(?:\s+([\d.]+)[wx])?\s*(?:,\s+|,?$)/g)];
    return all.sort((a, b) => (b[2] || 1) - (a[2] || 1))[0]?.[1].replace(/,$/, '');
  }
  function collect() {
    for (const [doc, win] of documents()) {
      if (!doc?.querySelectorAll) continue;
      const base = doc.baseURI;
      for (const img of doc.querySelectorAll('img')) {
        const lazy = img.dataset.src || img.dataset.original || img.dataset.lazySrc || img.dataset.url;
        const loaded = img.complete && img.naturalWidth;
        if (loaded && !lazy && (img.naturalWidth < 200 || img.naturalHeight < 200)) continue;
        const u = absolute((img.srcset && biggest(img.srcset)) || lazy || img.currentSrc || img.src, base);
        if (u && !/\.(svg|ico)$/.test(path(u))) images.add(u);
      }
      for (const v of doc.querySelectorAll('video')) {
        for (const s of [v.currentSrc, v.src, ...[...v.querySelectorAll('source')].map(x => x.src)]) {
          const u = s && absolute(s, base);
          if (u) videos.set(u, '재생 중인 영상');
        }
      }
      for (const e of win.performance.getEntriesByType('resource')) {
        const u = absolute(e.name, base);
        if (u && (isStream(u) || isFile(u)) && !videos.has(u)) videos.set(u, isStream(u) ? '스트리밍 영상' : '영상 파일');
      }
      for (const f of doc.querySelectorAll('iframe[src]')) {
        const u = absolute(f.src, base);
        let inside = false; try { inside = !!f.contentDocument; } catch {}
        if (u && !inside && !videos.has(u) && (f.allowFullscreen || /embed|player|video/i.test(u))) videos.set(u, 'frame');
      }
    }
  }

  // ---------- a-Shell로 넘기기 ----------
  async function appLink(data) {
    let bytes = new TextEncoder().encode(JSON.stringify(data));
    try {
      bytes = new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer());
    } catch {} // 오래된 iOS에서는 압축하지 않고 넘긴다
    let s = ''; for (const b of bytes) s += String.fromCharCode(b);
    const code = btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    return 'ashell:' + encodeURIComponent(`curl -sfL __SCRIPT__ -o ~/Documents/save.py\npython3 ~/Documents/save.py --page=${code}`);
  }

  // ---------- 화면 ----------
  function el(tag, style, text) { const e = document.createElement(tag); Object.assign(e.style, style); if (text) e.textContent = text; return e; }
  const button = {display: 'block', width: '100%', boxSizing: 'border-box', margin: '8px 0 0', padding: '14px', border: '1px solid #d9ddd8', borderRadius: '12px', background: '#fff', color: '#1b211e', font: '600 16px/1.3 -apple-system,sans-serif', textAlign: 'center', textDecoration: 'none'};
  const main = {...button, background: '#0b6b4f', color: '#fff', borderColor: '#0b6b4f'};
  const note = {margin: '10px 0 0', font: '14px/1.5 -apple-system,sans-serif', color: '#5c6660', overflowWrap: 'anywhere'};
  const panel = el('div', {position: 'fixed', left: '0', right: '0', bottom: '0', zIndex: '2147483647', maxHeight: '75vh', overflowY: 'auto', boxSizing: 'border-box', padding: '16px 16px 32px', background: '#f4f5f2', color: '#1b211e', borderTop: '1px solid #d9ddd8', borderRadius: '18px 18px 0 0', textAlign: 'left'});
  panel.id = ID;
  const add = (tag, style, text) => { const e = el(tag, style, text); panel.append(e); return e; };

  async function draw() {
    panel.replaceChildren();
    const referer = location.href;
    add('div', {font: '700 18px/1.4 -apple-system,sans-serif'}, '링크 저장');
    const list = [...videos].slice(0, 8);
    let n = 0;
    for (const [u, kind] of list) {
      const host = new URL(u).hostname;
      if (kind === 'frame') {
        const a = add('a', button, `끼워 넣은 영상 저장 (${host})`);
        a.href = await appLink({r: referer, v: [u]});
        const open = add('a', note, '위 버튼이 안 되면 여기를 눌러 플레이어만 연 뒤, 재생하고 북마크를 다시 누르세요.');
        open.href = u;
      } else if (isFile(u) && canShare && new URL(u).origin === location.origin) {
        shareButton(`영상 ${++n} 저장`, [u], main); // 같은 사이트의 파일은 로그인된 상태 그대로 받는다
      } else {
        add('a', n ? button : main, `영상 ${++n} 저장 (${kind})`).href = await appLink({r: referer, v: [u]});
      }
    }
    if (!list.length) add('p', note, '영상을 찾지 못했습니다. 영상을 재생한 뒤 북마크를 다시 눌러 주세요.');
    if (images.size) {
      if (canShare) shareButton(`사진 ${images.size}장 저장`, [...images], list.length ? button : main);
      else add('a', button, `사진 ${images.size}장 저장`).href = await appLink({r: referer, i: [...images]});
    }
    const more = add('button', button, '끝까지 내려서 사진 더 찾기');
    more.onclick = async () => {
      more.disabled = true;
      panel.replaceChildren(more); // 찾는 동안에는 저장 버튼을 치운다
      for (let i = 0, still = 0; i < 400 && still < 5; i++) {
        const before = scrollY;
        scrollBy(0, innerHeight * .8);
        await new Promise(r => setTimeout(r, 250));
        still = scrollY === before ? still + 1 : 0;
        collect(); more.textContent = `찾는 중... 사진 ${images.size}장`;
      }
      draw();
    };
    add('button', button, '닫기').onclick = () => panel.remove();
  }

  // 페이지 안에서 바로 받아 한 번에 공유한다. 사이트가 막은 것은 a-Shell로 넘긴다.
  function shareButton(label, urls, style) {
    const b = add('button', style, label);
    const status = add('p', {...note, display: 'none'});
    b.onclick = async () => {
      b.disabled = true;
      const files = [], failed = [];
      for (const [i, u] of urls.entries()) {
        b.textContent = `받는 중 ${i + 1}/${urls.length}`;
        try {
          let r;
          try { r = await fetch(u, {credentials: 'include'}); } catch { r = await fetch(u); }
          const blob = await r.blob();
          if (!r.ok || !/^(image|video)\//.test(blob.type) || /svg/.test(blob.type)) throw 0;
          const ext = blob.type.split('/')[1].replace('jpeg', 'jpg').replace('quicktime', 'mov');
          files.push(new File([blob], `save_${String(i + 1).padStart(3, '0')}.${ext}`, {type: blob.type}));
        } catch { failed.push(u); }
      }
      b.style.display = 'none';
      if (files.length) {
        const go = el('button', main, `${files.length}개 사진 앱에 저장`);
        go.onclick = () => navigator.share({files}).catch(e => { if (e.name !== 'AbortError') { status.style.display = 'block'; status.textContent = '공유 창을 열지 못했습니다. 버튼을 다시 눌러 주세요.'; } });
        b.before(go);
      }
      if (failed.length) {
        const video = isFile(urls[0]);
        const a = el('a', files.length ? button : main, `${files.length ? '나머지 ' : ''}${failed.length}개 a-Shell로 저장`);
        a.href = await appLink({r: location.href, [video ? 'v' : 'i']: failed});
        b.before(a);
      }
    };
  }

  collect();
  (document.fullscreenElement || document.body).append(panel);
  draw();
})();
