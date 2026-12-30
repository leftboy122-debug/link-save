"""복사한 링크의 동영상/사진을 아이폰에 저장한다. a-Shell 앱에서 실행한다.
보통은 index.html의 버튼이 이 파일을 내려받아 실행한다.

  python3 save.py           복사해 둔 링크 받기
  python3 save.py 링크      링크를 직접 적기
  python3 save.py -a        소리만 받기 (m4a)
  python3 save.py -p        사진만 받기
  python3 save.py -u        다운로드 엔진 업데이트
"""
import argparse
import base64
import binascii
import importlib
import json
import os
import re
import shutil
import site
import subprocess
import sys
import time
import zlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse

ROOT = Path(__file__).resolve().parent / "LinkSave"
NEW = ROOT / "new"      # 이번에 받은 파일
OLD = ROOT / "old"      # 지난번에 받은 파일. 7일 뒤 지운다.
IMAGE_EXT = {"jpg", "jpeg", "png", "gif", "webp", "avif", "heic"}
VIDEO_EXT = {"mp4", "mov", "m4v"}
MAX_IMAGES = 300
MAX_HEIGHT, MAX_PIXELS = 65_000, 60_000_000  # JPEG 한 장이 담을 수 있는 높이와 메모리 한도
MIN_IMAGE_BYTES = 15_000  # 아이콘, 버튼 그림은 건너뛴다
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1")
H264 = '[vcodec~="^(avc|h264|hev|hvc)"]'
IS_IOS = sys.platform == "ios" or "/Containers/Data/Application/" in str(ROOT)


def install():
    print("다운로드 엔진을 설치합니다. 1~3분쯤 걸립니다...")
    os.system("pip install --user --upgrade --disable-pip-version-check yt-dlp gallery-dl")
    site.addsitedir(site.getusersitepackages())
    importlib.invalidate_caches()


def load_engines():
    global yt_dlp, gallery_dl, requests
    for attempt in range(2):
        try:
            import gallery_dl
            import gallery_dl.config
            import gallery_dl.extractor
            import gallery_dl.job
            import requests
            import yt_dlp
            return
        except ImportError:
            if attempt:
                sys.exit("설치를 마치지 못했습니다. a-Shell을 완전히 닫았다가 다시 실행해 주세요.")
            install()


def find_link(text):
    m = re.search(r"https?://[^\s<>\"']+", text or "")
    return m.group(0) if m else None


def clipboard():
    try:
        return subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def prepare_folders():
    NEW.mkdir(parents=True, exist_ok=True)
    OLD.mkdir(exist_ok=True)
    for f in OLD.iterdir():
        if f.is_file() and f.stat().st_mtime < time.time() - 7 * 86400:
            f.unlink()
    for f in NEW.iterdir():
        if f.is_file():
            if f.suffix in (".part", ".ytdl"):
                f.unlink()
            else:
                os.utime(f)
                f.replace(OLD / f.name)


def new_files():
    return {f for f in NEW.iterdir() if f.is_file() and f.suffix not in (".part", ".ytdl")}


def clean(message):
    message = re.sub(r"\x1b\[[0-9;]*m", "", str(message)).removeprefix("ERROR: ")
    return re.split(r"\(caused by|; please report|\. {1,2}See ", message)[0].strip()[:300]


# ---------- 동영상 ----------

def is_picture(info, *, incomplete=False):
    formats = info.get("formats") or [info]
    if all((f.get("ext") or "").lower() in IMAGE_EXT for f in formats):
        return "사진"
    if info.get("is_live"):
        return "실시간 방송은 끝난 뒤에 받을 수 있습니다"


def save_video(url, audio_only=False, referer=None):
    """실패하면 이유를, 성공하면 None을 돌려준다."""
    options = {
        "outtmpl": str(NEW / "%(title).60B_%(id).20B.%(ext)s"),
        "noplaylist": True, "playlist_items": "1-10", "quiet": True, "no_warnings": True,
        "progress": True, "noprogress": False, "match_filter": is_picture,
        "skip_unavailable_fragments": False, "merge_output_format": "mp4", "concurrent_fragment_downloads": 4,
        "http_chunk_size": 10 << 20, "retries": 10, "fragment_retries": 10,
        "color": {"stdout": "no_color", "stderr": "no_color"},
        # 아이폰 사진 앱이 읽는 형식을 먼저 고른다.
        "format": (f"bv*{H264}+ba[ext=m4a]/b{H264}/b[ext=mp4]/bv*+ba/b/bv*"),
        "format_sort": ["res:1080", "vcodec:h264", "acodec:aac"],
    }
    if referer:
        site_root = "{0.scheme}://{0.netloc}".format(urlparse(referer))
        options["http_headers"] = {"Referer": requests.utils.requote_uri(referer), "Origin": site_root, "User-Agent": UA}
        options["outtmpl"] = str(NEW / f"video_{time.strftime('%m%d_%H%M%S')}_%(id).20B.%(ext)s")
    if audio_only:
        options["format"] = "ba[ext=m4a]/ba/b"
        options["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]
    try:
        with yt_dlp.YoutubeDL(options) as y:
            y.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as e:
        return clean(e)
    return None


def make_iphone_ready(path):
    """H.264/HEVC + AAC mp4가 아니면 바꾼다."""
    probe = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path)],
                           capture_output=True, text=True, errors="replace").stderr
    video, audio = re.search(r"Video: (\w+)[^\n]*", probe), re.search(r"Audio: (\w+)", probe)
    if not video:
        return
    codec, line = video.group(1), video.group(0)
    video_ok = codec in ("h264", "hevc") and "yuv444" not in line and "yuv422" not in line
    audio_ok = not audio or audio.group(1) in ("aac", "mp3")
    if video_ok and audio_ok and path.suffix == ".mp4" and (codec == "h264" or "hvc1" in line):
        return
    print("아이폰용으로 변환합니다. 영상이 길면 오래 걸립니다...")
    out = path.with_name(path.stem + "_tmp.mp4")
    if video_ok:
        encoders = [["copy"] + (["-tag:v", "hvc1"] if codec == "hevc" else [])]
    else:
        encoders = [["h264_videotoolbox", "-b:v", "6M", "-pix_fmt", "yuv420p"],
                    ["libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]]
    for encoder in encoders:
        code = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?",
             "-c:v", *encoder, "-c:a", "copy" if audio_ok else "aac", "-movflags", "+faststart",
             str(out)], capture_output=True).returncode
        if code == 0 and out.exists() and out.stat().st_size:
            path.unlink()
            out.replace(path.with_suffix(".mp4"))
            return
    out.unlink(missing_ok=True)
    print("변환하지 못해 원본 그대로 두었습니다. 사진 앱에는 들어가지 않을 수 있습니다.")


# ---------- 사진 ----------

def save_gallery(url):
    """인스타그램, X, 핀터레스트 등 gallery-dl이 지원하는 사이트. 받은 것이 있으면 True."""
    if not gallery_dl.extractor.find(url):
        return False
    before = new_files()
    c = gallery_dl.config
    c.set((), "base-directory", str(NEW))
    c.set(("extractor",), "directory", [])
    c.set(("extractor",), "image-range", f"1-{MAX_IMAGES}")
    c.set(("extractor",), "image-filter", f"extension.lower() in {IMAGE_EXT!r}")
    try:
        gallery_dl.job.DownloadJob(url).run()
    except Exception as e:
        print("사진 확인 실패:", clean(e))
    return bool(new_files() - before)


class PageImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found, self.in_picture = [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "picture":
            self.in_picture = True
        elif tag == "meta" and a.get("property") in ("og:image", "og:image:secure_url"):
            self.found.append(a.get("content"))
        elif tag == "img" or (tag == "source" and self.in_picture):
            sources = re.findall(r"(\S+)(?:\s+([\d.]+)[wx])?\s*(?:,\s+|,?$)",
                                 a.get("srcset") or a.get("data-srcset") or "")
            if sources:
                self.found.append(max(sources, key=lambda s: float(s[1] or 1))[0].rstrip(","))
            else:
                self.found.append(a.get("data-src") or a.get("data-original") or a.get("src"))
        elif tag == "a" and extension(a.get("href") or "") in IMAGE_EXT:
            self.found.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "picture":
            self.in_picture = False


def extension(url):
    return Path(unquote(urlparse(url).path)).suffix.lower().lstrip(".")


def get(url, referer=None):
    r = requests.get(url, headers={"User-Agent": UA, "Referer": requests.utils.requote_uri(referer or url)}, timeout=30)
    r.raise_for_status()
    return r


def post_kind(url):
    parts = urlparse(url)
    host = parts.hostname or ""
    if re.fullmatch(r"(?:[\w-]+\.)*toptoon\.com", host) and parts.path.startswith("/comic/ep_view/"):
        return "comic"
    if re.fullmatch(r"darkgg\d+\.com", host) and parts.path.startswith("/kor/"):
        return "video"
    return None


class PlayerSource(HTMLParser):
    """같은 사이트의 본문 플레이어가 직접 지정한 공개 재생 주소만 선택한다."""
    source = None

    def handle_starttag(self, tag, attrs):
        if tag != "iframe" or self.source:
            return
        frame = urlparse(urljoin(self.page_url, dict(attrs).get("src") or ""))
        if (frame.scheme != "https" or frame.netloc != urlparse(self.page_url).netloc
                or frame.path != "/player.html"):
            return
        candidate = parse_qs(frame.query).get("src", [""])[0]
        media = urlparse(candidate)
        if media.scheme == "https" and media.netloc == "tech.watanabealone.site":
            self.source = candidate

    def __init__(self, response):
        super().__init__()
        self.page_url = response.url
        self.feed(response.text)
        self.close()


def resolve_post(url, kind):
    """로그인 안내나 홈 화면을 본문으로 처리하지 않는다."""
    original = urlparse(url)
    response = get(url)
    final = urlparse(response.url)
    if kind == "comic":
        if "login" in final.path.lower() or "/alert/auth/login" in response.text.lower():
            sys.exit(explain("login"))
        if post_kind(response.url) != kind or final.path.rstrip("/") != original.path.rstrip("/"):
            sys.exit("요청한 회차가 열리지 않았습니다. 사파리에서 회차와 열람 권한을 확인해 주세요.")
    else:
        # 확인된 도메인 이전만 처리하고 기존 쿼리나 토큰은 전달하지 않는다.
        if (original.hostname == "darkgg12.com" and final.hostname == "darkgg13.com"
                and final.scheme == "https" and final.path in ("", "/")):
            response = get("https://darkgg13.com" + original.path)
            final = urlparse(response.url)
        if (post_kind(response.url) != kind or final.scheme != "https"
                or unquote(final.path).rstrip("/") != unquote(original.path).rstrip("/")):
            sys.exit("요청한 게시물 대신 다른 페이지가 열렸습니다. 본문에서 새 링크를 복사해 주세요.")
    return response


def write_image(response, number, smallest):
    kind = response.headers.get("Content-Type", "").split(";")[0].lower()
    ext = {"jpeg": "jpg"}.get(kind[6:], kind[6:])
    if not kind.startswith("image/") or ext not in IMAGE_EXT or len(response.content) < smallest:
        return False
    (NEW / f"photo_{time.strftime('%m%d_%H%M%S')}_{number:03}.{ext}").write_bytes(response.content)
    return True


def save_page_images(url):
    """일반 웹페이지의 사진. 저장한 수를 돌려준다."""
    try:
        page = get(url)
    except requests.RequestException as e:
        print("페이지를 열지 못했습니다:", clean(e))
        return 0
    if page.headers.get("Content-Type", "").lower().startswith("image/"):
        return int(write_image(page, 1, 0))
    if "html" not in page.headers.get("Content-Type", "").lower():
        return 0
    if "charset" not in page.headers.get("Content-Type", "").lower():
        page.encoding = page.apparent_encoding
    parser = PageImages()
    parser.feed(page.text)
    links = [urljoin(page.url, s.strip()) for s in parser.found if s]
    links = [u for u in dict.fromkeys(links)
             if u.startswith("http") and extension(u) not in ("svg", "ico")][:MAX_IMAGES]
    return save_images(links, page.url, MIN_IMAGE_BYTES)


def save_images(links, referer, smallest=0):
    saved = 0
    for n, link in enumerate(links, 1):
        print(f"\r사진 받는 중 {n}/{len(links)}", end="", flush=True)
        try:
            saved += write_image(get(link, referer), n, smallest)
        except requests.RequestException:
            pass
    if links:
        print()
    return saved


def save_from_page(data):
    """사파리 북마크(bookmark.js)가 찾은 주소들을 받는다. 실패한 이유를 돌려준다."""
    referer = find_link(str(data.get("r")))
    error = None
    for url in filter(find_link, data.get("v") or []):
        error = save_video(url, referer=referer) or error
    images = [u for u in data.get("i") or [] if find_link(u)][:MAX_IMAGES]
    if images:
        saved = save_images(images, referer)
        if saved < len(images):
            error = f"사진 {len(images)}장 중 {len(images) - saved}장은 사이트가 막아 받지 못했습니다."
            if saved:
                print(error)
    return error


# ---------- 이미지 합치기 ----------

def natural(path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", path.name)]


def plan(sizes, width):
    """같은 폭으로 맞춰 위에서 아래로 이을 때, 파일별로 들어갈 (번호, 높이) 묶음."""
    limit = min(MAX_HEIGHT, MAX_PIXELS // width)
    groups, used = [[]], 0
    for n, (w, h) in enumerate(sizes):
        height = min(limit, max(1, round(h * width / w)))
        if groups[-1] and used + height > limit:
            groups.append([])
            used = 0
        groups[-1].append((n, height))
        used += height
    return groups


def combine_images():
    """받은 사진을 순서대로 세로로 이어 붙인다. 원본은 old 폴더로 옮긴다."""
    files = sorted((f for f in new_files() if f.suffix.lower().lstrip(".") in IMAGE_EXT), key=natural)
    if len(files) < 2:
        return
    try:
        from PIL import Image
    except ImportError:
        print("이미지를 합치는 도구가 없어 따로 저장합니다.")
        return
    usable, sizes = [], []
    for f in files:
        try:
            with Image.open(f) as im:
                sizes.append(im.size)
            usable.append(f)
        except OSError:
            print("합치지 못한 사진:", f.name)
    if len(usable) < 2:
        return
    print(f"사진 {len(usable)}장을 합치는 중...")
    width = min(1440, sorted(w for w, _ in sizes)[len(sizes) // 2])
    groups = plan(sizes, width)
    if len(groups) > 1 and width > 800:
        width = 800
        groups = plan(sizes, width)
    stamp, made = time.strftime("%m%d_%H%M%S"), []
    try:
        for part, group in enumerate(groups, 1):
            sheet = Image.new("RGB", (width, sum(h for _, h in group)), "white")
            y = 0
            for n, height in group:
                with Image.open(usable[n]) as im:
                    im = im.convert("RGBA").resize((width, height), Image.LANCZOS)
                    sheet.paste(im, (0, y), im)
                y += height
            out = NEW / f"merged_{stamp}_{part}.jpg"
            made.append(out)
            sheet.save(out, quality=88)
    except (OSError, MemoryError) as e:
        for out in made:
            out.unlink(missing_ok=True)
        print("합치지 못해 따로 저장합니다:", clean(e))
        return
    for f in usable:
        f.replace(OLD / f.name)


# ---------- 실행 ----------

def explain(error):
    e = (error or "").lower()
    if "not a bot" in e:
        return "유튜브가 잠시 막았습니다. 와이파이와 데이터를 바꿔 보거나 나중에 다시 해 주세요."
    if any(w in e for w in ("login", "log in", "sign in", "private", "cookies")):
        return "로그인해야 볼 수 있는 게시물입니다. 사파리에서 로그인한 뒤 '저장' 북마크를 써 보세요."
    if "drm" in e:
        return "DRM으로 보호된 영상이라 받을 수 없습니다."
    if error and "unsupported url" not in e:
        return f"받지 못했습니다: {error}\n계속 안 되면 웹페이지의 '업데이트' 버튼을 눌러 보세요."
    return "이 링크에서 동영상이나 사진을 찾지 못했습니다. 사파리에서 재생한 뒤 '저장' 북마크를 써 보세요."


def hand_over(files):
    """아이폰 공유 창을 띄운다. 거기서 '비디오 저장'이나 '이미지 저장'을 고르면 사진 앱에 들어간다."""
    if not IS_IOS:
        return
    if len(files) > 3:
        print("\n파일 앱이 열리면: 선택 > 모두 선택 > 공유 버튼 > 이미지 저장")
        print("열리지 않으면 파일 앱에서 위 위치를 직접 여세요.")
        os.system(f'open "shareddocuments://{NEW}"')
        return
    print("\n공유 창에서 '비디오 저장' 또는 '이미지 저장'을 누르세요. (소리는 '파일에 저장')")
    for n, f in enumerate(files, 1):
        if n > 1:
            try:
                if input(f"\n저장했으면 엔터를 누르세요. 다음 {n}/{len(files)} (그만하려면 q): ").strip().lower() == "q":
                    return
            except EOFError:
                return
        os.system(f'open "{f}"')


def simple_names():
    """셸에서 문제가 되는 문자를 파일 이름에서 뺀다."""
    for f in new_files():
        name = re.sub(r"[^\w.-]+", "_", f.name).lstrip(".-")
        if name != f.name:
            f.replace(NEW / name)


def decode(text):
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except binascii.Error:
        return b""


def decode_page(text):
    raw = decode(text)
    try:
        raw = zlib.decompress(raw, -15)
    except zlib.error:
        pass  # 압축하지 않은 데이터
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        sys.exit("페이지 정보를 읽지 못했습니다. 북마크를 다시 눌러 주세요.")
    return data


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("link", nargs="*")
    ap.add_argument("--b64", default="")
    ap.add_argument("--page", default="")
    ap.add_argument("-a", "--audio", action="store_true")
    ap.add_argument("-p", "--photos", action="store_true")
    ap.add_argument("-u", "--update", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a = ap.parse_args()
    if a.help:
        return print(__doc__)
    if a.update:
        install()
        return print("업데이트를 마쳤습니다.")
    load_engines()
    page = decode_page(a.page) if a.page else None
    url = find_link(str(page.get("r"))) if page else find_link(decode(a.b64).decode(errors="replace") or " ".join(a.link) or clipboard())
    if not url:
        sys.exit("링크를 찾지 못했습니다. https:// 로 시작하는 링크를 복사한 뒤 다시 실행해 주세요.")

    print("링크:", url)
    print("끝날 때까지 이 화면을 켜 두세요.\n")
    kind = post_kind(url) if not page else None
    if kind:
        try:
            post = resolve_post(url, kind)
            url = post.url
        except requests.RequestException as exc:
            sys.exit("본문을 확인할 수 없습니다. " + clean(exc))
    prepare_folders()
    error = None
    if page:
        error = save_from_page(page)
        for f in new_files():
            if f.suffix.lower().lstrip(".") not in IMAGE_EXT:
                make_iphone_ready(f)
    elif not a.photos and (kind != "comic" or a.audio):
        source = PlayerSource(post).source if kind == "video" else None
        if source:
            print("본문 플레이어에서 영상 주소를 찾았습니다.")
            error = save_video(source, a.audio, referer=url)
        else:
            error = save_video(url, a.audio)
        if not a.audio:
            for f in new_files():
                make_iphone_ready(f)
    # 유튜브가 아니면 게시물 사진도, 아무것도 없으면 페이지 속 사진을 받는다.
    if kind == "video" and not a.photos and not new_files():
        print("본문 영상을 받지 못했습니다. 사파리에서 영상을 재생한 뒤 ‘저장’ 즐겨찾기를 누르세요.")
    if not page and not a.audio and (kind != "video" or a.photos) and not re.search(r"(^|\.)(youtube\.com|youtu\.be)$", urlparse(url).hostname or ""):
        if not save_gallery(url) and not new_files():
            save_page_images(url)

    combine_images()
    simple_names()
    files = sorted(new_files())
    if not files:
        sys.exit("\n" + explain(error))
    print(f"\n{len(files)}개를 받았습니다.")
    for f in files:
        print(f"  {f.name} ({f.stat().st_size / 1e6:.1f}MB)")
    print("파일 앱 위치: 나의 iPhone > a-Shell > LinkSave > new")
    hand_over(files)


if __name__ == "__main__":
    main()
