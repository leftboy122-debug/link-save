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
import os
import re
import shutil
import site
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

ROOT = Path(__file__).resolve().parent / "LinkSave"
NEW = ROOT / "new"      # 이번에 받은 파일
OLD = ROOT / "old"      # 지난번에 받은 파일. 7일 뒤 지운다.
IMAGE_EXT = {"jpg", "jpeg", "png", "gif", "webp", "avif", "heic"}
VIDEO_EXT = {"mp4", "mov", "m4v"}
MAX_IMAGES = 60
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


def save_video(url, audio_only):
    """실패하면 이유를, 성공하면 None을 돌려준다."""
    options = {
        "outtmpl": str(NEW / "%(title).60B_%(id).20B.%(ext)s"),
        "noplaylist": True, "playlist_items": "1-10", "quiet": True, "no_warnings": True,
        "progress": True, "noprogress": False, "match_filter": is_picture,
        "merge_output_format": "mp4", "concurrent_fragment_downloads": 4,
        "http_chunk_size": 10 << 20, "retries": 10, "fragment_retries": 10,
        "color": {"stdout": "no_color", "stderr": "no_color"},
        # 아이폰 사진 앱이 읽는 형식을 먼저 고른다.
        "format": (f"bv*{H264}+ba[ext=m4a]/b{H264}/b[ext=mp4]/bv*+ba/b/bv*"),
        "format_sort": ["res:1080", "vcodec:h264", "acodec:aac"],
    }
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
    r = requests.get(url, headers={"User-Agent": UA, "Referer": referer or url}, timeout=30)
    r.raise_for_status()
    return r


def write_image(response, number, smallest):
    kind = response.headers.get("Content-Type", "").split(";")[0].lower()
    ext = {"jpeg": "jpg"}.get(kind[6:], kind[6:])
    if not kind.startswith("image/") or ext not in IMAGE_EXT or len(response.content) < smallest:
        return False
    (NEW / f"photo_{time.strftime('%m%d_%H%M%S')}_{number:02}.{ext}").write_bytes(response.content)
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
    saved = 0
    for n, link in enumerate(links, 1):
        print(f"\r사진 확인 중 {n}/{len(links)}", end="", flush=True)
        try:
            saved += write_image(get(link, page.url), n, MIN_IMAGE_BYTES)
        except requests.RequestException:
            pass
    if links:
        print()
    return saved


# ---------- 실행 ----------

def explain(error):
    e = (error or "").lower()
    if "not a bot" in e:
        return "유튜브가 잠시 막았습니다. 와이파이와 데이터를 바꿔 보거나 나중에 다시 해 주세요."
    if any(w in e for w in ("login", "log in", "sign in", "private", "cookies")):
        return "로그인해야 볼 수 있는 게시물이라 받을 수 없습니다."
    if "drm" in e:
        return "DRM으로 보호된 영상이라 받을 수 없습니다."
    if error and "unsupported url" not in e:
        return f"받지 못했습니다: {error}\n계속 안 되면 웹페이지의 '업데이트' 버튼을 눌러 보세요."
    return "이 링크에서 동영상이나 사진을 찾지 못했습니다."


def hand_over(files):
    """아이폰 공유 창을 띄운다. 거기서 '비디오 저장'이나 '이미지 저장'을 고르면 사진 앱에 들어간다."""
    if not IS_IOS:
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


def decode_link(text):
    """웹페이지가 넘긴 base64url 링크."""
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError):
        return ""


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("link", nargs="*")
    ap.add_argument("--b64", default="")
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
    url = find_link(decode_link(a.b64) or " ".join(a.link) or clipboard())
    if not url:
        sys.exit("링크를 찾지 못했습니다. https:// 로 시작하는 링크를 복사한 뒤 다시 실행해 주세요.")

    print("링크:", url)
    print("끝날 때까지 이 화면을 켜 두세요.\n")
    prepare_folders()
    error = None
    if not a.photos:
        error = save_video(url, a.audio)
        if not a.audio:
            for f in new_files():
                make_iphone_ready(f)
    # 유튜브가 아니면 게시물 사진도, 아무것도 없으면 페이지 속 사진을 받는다.
    if not a.audio and not re.search(r"(^|\.)(youtube\.com|youtu\.be)$", urlparse(url).hostname or ""):
        if not save_gallery(url) and not new_files():
            save_page_images(url)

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
