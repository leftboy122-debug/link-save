// 사파리 북마크로 실행한다. 지금 보이는 페이지에서 영상 주소와 이미지를 찾아 저장 창을 띄운다.
// __SCRIPT__는 index.html이 save.py 주소로 바꾼다. 로그인 쿠키는 읽거나 보내지 않는다.
(() => {
  const ID = 'link-save-panel';
  document.getElementById(ID)?.remove();
  const images = new Map(), videos = new Map();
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
  function remember(url, kind, ref, area, priority) {
    if (!url) return;
    const score = area * 10 + priority;
    if (!videos.has(url) || videos.get(url).score < score)
      videos.set(url, {kind, ref, score});
  }
  function isPlayerSite(ref) {
    return /^darkgg\d+\.com$/i.test(new URL(ref).hostname);
  }
  function rememberPlayer(frame, ref, area) {
    if (frame.origin !== new URL(ref).origin || frame.pathname !== '/player.html') return;
    const source = frame.searchParams.get('src');
    const media = source && absolute(source, frame.href);
    if (media && new URL(media).origin === 'https://tech.watanabealone.site')
      remember(media, '본문 스트리밍', ref, area, 6);
  }
  function collect() {
    videos.clear();
    for (const [doc, win] of documents()) {
      if (!doc?.querySelectorAll) continue;
      const base = doc.baseURI;
      for (const img of doc.querySelectorAll('img')) {
        const lazy = img.dataset.src || img.dataset.original || img.dataset.lazySrc || img.dataset.url;
        const sources = img.dataset.srcset || img.srcset;
        const loaded = img.complete && img.naturalWidth;
        if (loaded && !lazy && !img.dataset.srcset && (img.naturalWidth < 200 || img.naturalHeight < 200)) continue;
        const candidate = (sources && biggest(sources)) || lazy || img.currentSrc || img.src;
        const u = candidate && absolute(candidate, base);
        if (u && !/\.(svg|ico)$/.test(path(u))) if (!images.has(u)) images.set(u, img);
      }
      const ref = doc.location.href;
      // 게시물 바깥의 자동 재생 광고를 본문으로 저장하지 않는다.
      const dedicated = isPlayerSite(ref);
      if (dedicated && path(ref) !== '/player.html') {
        for (const f of doc.querySelectorAll('iframe[src]')) {
          const frame = absolute(f.src, base);
          if (frame) rememberPlayer(new URL(frame), ref, Math.max(2, f.clientWidth * f.clientHeight));
        }
        continue;
      }
      const pageRef = dedicated ? new URL(ref).origin + '/player.html' : ref;
      if (dedicated) rememberPlayer(new URL(ref), pageRef, 1);
      let area = 0;
      for (const v of doc.querySelectorAll('video')) {
        const size = v.clientWidth * v.clientHeight;
        area = Math.max(area, size);
        for (const s of [v.currentSrc, v.src, ...[...v.querySelectorAll('source')].map(x => x.src)]) {
          const u = s && absolute(s, base);
          remember(u, !v.paused && s === v.currentSrc ? '재생 중' : '영상 파일', pageRef, size, s === v.currentSrc ? 5 : 2);
        }
      }
      for (const e of win.performance.getEntriesByType('resource')) {
        const u = absolute(e.name, base);
        if (u && (isStream(u) || isFile(u))) remember(u, isStream(u) ? '스트리밍' : '영상 파일', pageRef, area, isStream(u) ? 4 : 1);
      }
      if (dedicated) continue;
      for (const f of doc.querySelectorAll('iframe[src]')) {
        const u = absolute(f.src, base);
        let inside = false; try { inside = !!f.contentDocument; } catch {}
        if (u && (f.allowFullscreen || /embed|player|video/i.test(u))) remember(u, 'frame', ref, inside ? 0 : f.clientWidth * f.clientHeight, 0);
      }
    }
  }

  // 늦게 불러온 이미지가 섞여도 화면에 보이는 순서대로 이어 붙인다.
  function ordered() {
    const list = [...images];
    if (list.every(([, e]) => e.isConnected && e.ownerDocument === document))
      list.sort((a, b) => a[1].compareDocumentPosition(b[1]) & 4 ? -1 : 1);
    return list.map(([u]) => u);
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

  // ---------- 이미지 합치기 ----------
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  function plan(sizes, width, area) {
    const limit = Math.min(65000, Math.floor(area / width)), groups = [[]];
    let used = 0;
    sizes.forEach(([w, h], n) => {
      const height = Math.min(limit, Math.max(1, Math.round(h * width / w)));
      if (groups.at(-1).length && used + height > limit) { groups.push([]); used = 0; }
      groups.at(-1).push([n, height]); used += height;
    });
    return groups;
  }
  async function draw(blobs, width, group) {
    const canvas = document.createElement('canvas');
    canvas.width = width; canvas.height = group.reduce((s, g) => s + g[1], 0);
    const c = canvas.getContext('2d');
    try {
      if (!c) return null;
      c.fillStyle = '#fff'; c.fillRect(0, 0, canvas.width, canvas.height);
      if (c.getImageData(width - 1, canvas.height - 1, 1, 1).data[0] !== 255) return null; // 기기 한도를 넘었다
      let y = 0;
      for (const [n, h] of group) { const bmp = await createImageBitmap(blobs[n]); c.drawImage(bmp, 0, y, width, h); bmp.close(); y += h; }
      return await new Promise(r => canvas.toBlob(r, 'image/jpeg', .88));
    } catch { return null; } finally { canvas.width = canvas.height = 0; }
  }
  async function combine(all) {
    const blobs = [], sizes = [];
    for (const b of all) try { const bmp = await createImageBitmap(b); blobs.push(b); sizes.push([bmp.width, bmp.height]); bmp.close(); } catch {}
    if (!blobs.length) return [];
    const middle = Math.min(1440, sizes.map(s => s[0]).sort((a, b) => a - b)[sizes.length >> 1]);
    for (const area of [60e6, 16.7e6, 8e6]) { // 아이폰 기종마다 한 장에 담을 수 있는 크기가 다르다
      let width = middle, groups = plan(sizes, width, area);
      if (groups.length > 1 && width > 800) groups = plan(sizes, width = 800, area);
      const files = [];
      for (const g of groups) {
        const blob = await draw(blobs, width, g);
        if (!blob) break;
        files.push(new File([blob], `merged_${files.length + 1}.jpg`, {type: 'image/jpeg'}));
      }
      if (files.length === groups.length) return files;
    }
    return [];
  }

  // ---------- 화면 ----------
  function el(tag, style, text) { const e = document.createElement(tag); Object.assign(e.style, style); if (text) e.textContent = text; return e; }
  const font = '-apple-system,sans-serif';
  const small = {display: 'block', width: '100%', boxSizing: 'border-box', margin: '10px 0 0', padding: '10px', border: '0', background: 'none', color: '#5c6660', font: `15px/1.4 ${font}`, textAlign: 'center', textDecoration: 'none'};
  const main = {...small, padding: '17px', borderRadius: '14px', background: '#0b6b4f', color: '#fff', font: `600 18px/1.3 ${font}`};
  const panel = el('div', {position: 'fixed', left: '0', right: '0', bottom: '0', zIndex: '2147483647', maxHeight: '75vh', overflowY: 'auto', boxSizing: 'border-box', padding: '8px 16px 28px', background: '#f4f5f2', color: '#1b211e', borderTop: '1px solid #d9ddd8', borderRadius: '18px 18px 0 0'});
  panel.id = ID;
  const show = (...items) => panel.replaceChildren(...items, close);
  const close = el('button', small, '닫기');
  close.onclick = () => { stop = true; panel.remove(); };
  let stop = false;

  async function get(u) {
    let r;
    try { r = await fetch(u, {credentials: 'include'}); } catch { r = await fetch(u); }
    const blob = await r.blob();
    if (!r.ok || !/^(image|video)\//.test(blob.type) || /svg/.test(blob.type)) throw 0;
    return blob;
  }
  function shareNow(files, label) {
    const go = el('button', main, label);
    go.onclick = () => navigator.share({files}).catch(e => { if (e.name !== 'AbortError') go.textContent = '다시 눌러 주세요'; });
    return go;
  }

  async function videoButton([u, {ref}], label) {
    if (canShare && isFile(u) && new URL(u).origin === location.origin) {
      const b = el('button', main, label); // 같은 사이트의 파일은 로그인된 상태 그대로 받는다
      b.onclick = async () => {
        b.disabled = true; b.textContent = '받는 중...';
        try {
          const blob = await get(u);
          const ext = blob.type === 'video/quicktime' ? 'mov' : blob.type.split('/')[1];
          show(shareNow([new File([blob], 'video.' + ext, {type: blob.type})], '사진 앱에 저장'));
        } catch { const a = el('a', main, 'a-Shell로 저장'); a.href = await appLink({r: ref, v: [u]}); show(a); }
      };
      return b;
    }
    const a = el('a', main, label);
    a.href = await appLink({r: ref, v: [u]});
    return a;
  }

  // 끝까지 내려 이미지를 모두 불러오고, 받아서 합친 뒤 저장 버튼을 보여 준다.
  async function saveImages() {
    const b = el('button', main), enough = el('button', small, '여기까지만 저장');
    let done = false; enough.onclick = () => { done = true; };
    b.disabled = true; show(b, enough);
    const start = scrollY;
    for (let i = 0, still = 0; i < 400 && still < 5 && !done && !stop && images.size < 300; i++) {
      const before = scrollY;
      scrollBy(0, innerHeight * .8);
      await sleep(250);
      still = scrollY === before ? still + 1 : 0;
      collect(); b.textContent = `이미지 찾는 중... ${images.size}장`;
    }
    scrollTo(0, start);
    if (stop) return;
    const urls = ordered().slice(0, 300), blobs = [];
    show(b);
    let next = 0, count = 0, failed = 0;
    if (canShare) await Promise.all(Array.from({length: 6}, async () => {
      while (next < urls.length && !stop) {
        const n = next++;
        try { blobs[n] = await get(urls[n]); } catch { failed++; }
        b.textContent = `받는 중 ${++count}/${urls.length}`;
      }
    }));
    if (stop) return;
    const good = blobs.filter(Boolean), items = [];
    if (failed || !canShare) { // 사이트가 막은 이미지가 있으면 a-Shell에서 통째로 받아 합친다
      const a = el('a', main, `이미지 ${urls.length}장 합쳐서 저장 (a-Shell)`);
      a.href = await appLink({r: location.href, i: urls});
      items.push(a);
    }
    if (good.length) {
      b.textContent = '합치는 중...'; await sleep(50);
      const files = await combine(good);
      if (files.length) {
        const label = files.length > 1 ? `이미지 파일 ${files.length}개로 저장` : '사진 앱에 저장';
        items.push(shareNow(files, failed ? `받은 ${good.length}장만 합쳐서 저장` : label));
      }
    }
    show(...(items.length ? items : [el('p', small, '이미지를 합치지 못했습니다. 페이지를 새로고침한 뒤 다시 해 주세요.')]));
  }

  async function home() {
    if (/(^|\.)toptoon\.com$/.test(location.hostname) && location.pathname.startsWith('/alert/auth/login')) {
      show(el('p', small, '탑툰 로그인을 완료하고 회차 본문을 연 다음 ‘저장’을 다시 눌러 주세요.'));
      return;
    }
    const list = [...videos].sort((a,b) => b[1].score - a[1].score), items = [];
    const frame = list.find(v => v[1].kind === 'frame');
    if (list.length) {
      items.push(await videoButton(list[0], '영상 저장'));
      if (list.length > 1) {
        const other = el('button', small, `다른 영상 ${list.length - 1}개 보기`);
        other.onclick = async () => show(...await Promise.all(list.map((v, n) => videoButton(v, `영상 ${n + 1} (${v[1].kind === 'frame' ? '플레이어' : v[1].kind} · ${new URL(v[0]).hostname})`))));
        items.push(other);
      }
      if (frame) {
        const a = el('a', small, '안 되면: 플레이어만 열어 재생한 뒤 다시 누르기');
        a.href = frame[0]; a.target = '_blank'; a.rel = 'noopener'; items.push(a);
      }
    }
    if (isPlayerSite(location.href) && !list.length) items.push(el('p', small, '본문 영상을 재생한 다음 다시 찾아 주세요. 보호된 영상은 저장할 수 없습니다.'));
    if (images.size && !isPlayerSite(location.href)) { const b = el('button', main, '이미지 합쳐서 저장'); b.onclick = saveImages; items.push(b); }
    if (!items.length && /(^|\.)toptoon\.com$/.test(location.hostname)) {
      show(el('p', small, '저장할 이미지를 찾지 못했습니다. 로그인 후 회차가 열린 상태에서 다시 시도하세요. 보호된 회차는 지원하지 않습니다.'));
      return;
    }
    if (!items.length) items.push(el('p', small, '저장할 것을 찾지 못했습니다. 영상은 재생한 뒤 다시 눌러 주세요.'));
    const refresh = el('button', small, '영상 재생 후 다시 찾기');
    refresh.onclick = () => { collect(); home(); };
    show(...items, refresh);
  }

  collect();
  (document.fullscreenElement || document.body).append(panel);
  home();
})();
