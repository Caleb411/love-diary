#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从一刻相册分享链接同步照片，压缩后口令加密，供静态页照片墙使用。"""

from __future__ import annotations

import base64
import getpass
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from PIL import Image, ImageOps

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    register_heif_opener = None

ROOT = Path(__file__).resolve().parent
PHOTOS_DIR = ROOT / "photos"
META_PATH = ROOT / "photos.json"
INVITE_CODE = os.environ.get("YIKE_INVITE_CODE", "qXggqdAZmW")
API_BASE = "https://photo.baidu.com/youai"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
KDF_ITERATIONS = 210_000
CHECK_PLAINTEXT = b"love-diary-ok"
THUMB_MAX = 800
FULL_MAX = 1600
JPEG_QUALITY_THUMB = 82
JPEG_QUALITY_FULL = 86
LIVE_VIDEO_CODEC = "avc1-960"
GEO_UA = "love-diary-sync/1.0 (https://github.com/Caleb411/love-diary)"
PLACE_CLUSTER_METERS = 180
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
VIDEO_SUFFIXES = {".mov", ".mp4", ".m4v"}
ROAD_SUFFIXES = ("路", "街", "道", "巷", "弄", "大道", "大街")
SPOT_SHORTEN = (
    ("奥林匹克体育中心体育场", "奥体中心"),
    ("奥林匹克体育中心", "奥体中心"),
    ("体育中心体育场", "体育中心"),
)


def b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def http_get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Referer": "https://photo.baidu.com/",
            "Accept": "*/*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"请求失败 {exc.code}: {url}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"网络错误：{exc.reason}") from exc


def http_json(url: str) -> dict:
    raw = http_get(url)
    try:
        data = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"接口返回不是 JSON：{url}") from exc
    errno = data.get("errno", 0)
    if errno not in (0, None):
        raise RuntimeError(f"一刻相册接口错误 errno={errno}：{url}")
    return data


def resolve_share_id(invite_code: str) -> tuple[str, str]:
    qs = urllib.parse.urlencode({"clienttype": "70", "pcode": invite_code, "web": "1"})
    data = http_json(f"{API_BASE}/album/v1/querypcode?{qs}")
    pdata = data.get("pdata") or {}
    share_id = str(pdata.get("share_id") or "")
    title = ((pdata.get("album_detail") or {}).get("title")) or "恋爱日记"
    if not share_id:
        raise RuntimeError("未能从邀请码解析 share_id，请确认分享仍然有效")
    return share_id, title


def list_share_files(share_id: str) -> list[dict]:
    files: list[dict] = []
    cursor = ""
    while True:
        params = {
            "clienttype": "70",
            "share_id": share_id,
            "limit": "100",
        }
        if cursor:
            params["cursor"] = cursor
        qs = urllib.parse.urlencode(params)
        data = http_json(f"{API_BASE}/share/v2/list?{qs}")
        batch = data.get("list") or []
        files.extend(batch)
        if not data.get("has_more"):
            break
        cursor = data.get("cursor") or ""
        if not cursor:
            break
    files.sort(key=lambda item: (item.get("shoot_time") or 0, item.get("fsid") or 0))
    return files


def derive_key(passphrase: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=KDF_ITERATIONS,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def encrypt_bytes(key: bytes, plaintext: bytes) -> tuple[bytes, bytes]:
    iv = os.urandom(12)
    cipher = AESGCM(key).encrypt(iv, plaintext, None)
    return iv, cipher


def decrypt_bytes(key: bytes, iv: bytes, cipher: bytes) -> bytes:
    return AESGCM(key).decrypt(iv, cipher, None)


def _ratio(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float(value.numerator) / float(value.denominator)  # type: ignore[attr-defined]


def _dms_to_deg(dms: object, ref: object) -> float | None:
    try:
        degrees, minutes, seconds = (_ratio(part) for part in dms)  # type: ignore[misc]
    except (TypeError, ValueError):
        return None
    value = degrees + minutes / 60 + seconds / 3600
    if str(ref or "").upper() in {"S", "W"}:
        value = -value
    return value


def extract_gps(img: Image.Image) -> tuple[float, float] | None:
    try:
        exif = img.getexif()
        gps = exif.get_ifd(0x8825) if exif else None
    except Exception:
        return None
    if not gps or 2 not in gps or 4 not in gps:
        return None
    lat = _dms_to_deg(gps.get(2), gps.get(1, "N"))
    lon = _dms_to_deg(gps.get(4), gps.get(3, "E"))
    if lat is None or lon is None:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    if abs(lat) < 0.0001 and abs(lon) < 0.0001:
        return None
    return lat, lon


def haversine_meters(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(h)))


def geo_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": GEO_UA,
            "Accept": "application/json",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def shorten_city(name: str) -> str:
    text = (name or "").strip()
    for suffix in ("市", "地区", "盟"):
        if text.endswith(suffix) and len(text) > len(suffix):
            return text[: -len(suffix)]
    return text


def shorten_spot(name: str, city: str) -> str:
    text = (name or "").strip()
    city_short = shorten_city(city)
    for prefix in (city, city_short):
        if prefix and text.startswith(prefix):
            text = text[len(prefix) :].lstrip(" ·")
    for src, dst in SPOT_SHORTEN:
        text = text.replace(src, dst)
    return text.strip(" ·")


def is_road_name(name: str) -> bool:
    text = (name or "").strip()
    return bool(text) and text.endswith(ROAD_SUFFIXES)


def parse_place(geo: dict) -> tuple[str, int]:
    display = str(geo.get("display_name") or "")
    parts = [part.strip() for part in display.split(",") if part.strip()]
    addr = geo.get("address") or {}
    city = ""
    for part in parts:
        if part.endswith("市"):
            city = part
            break
    if not city:
        city = str(addr.get("city") or addr.get("town") or addr.get("county") or "")
        if city.endswith(("区", "县", "旗")):
            city = ""
    city_short = shorten_city(city)

    spot = ""
    score = 0
    first = parts[0] if parts else ""
    named = str(geo.get("name") or "").strip()
    if named and named not in {city, city_short} and not named.endswith(("省", "市", "区", "县")):
        spot = named
        score = 2 if is_road_name(named) else 3
    elif first and first not in {city, city_short, "中国"} and not first.endswith(("省", "市")):
        spot = first
        if first.endswith(("区", "县", "街道", "镇")):
            score = 1
        elif is_road_name(first):
            score = 2
        else:
            score = 3
    elif addr.get("road"):
        spot = str(addr.get("road"))
        score = 2
    elif addr.get("suburb") or addr.get("city_district"):
        spot = str(addr.get("suburb") or addr.get("city_district"))
        score = 1
    elif city_short:
        spot = ""
        score = 0

    spot_short = shorten_spot(spot, city)
    if city_short and spot_short and spot_short != city_short:
        return f"{city_short} · {spot_short}", score
    if city_short:
        return city_short, max(score, 0)
    if spot_short:
        return spot_short, score
    return "", 0


_PLACE_CACHE: dict[tuple[str, str], tuple[str, int]] = {}
_LAST_GEOCODE_AT = 0.0


def reverse_geocode(lat: float, lon: float) -> tuple[str, int]:
    global _LAST_GEOCODE_AT
    key = (f"{lat:.5f}", f"{lon:.5f}")
    if key in _PLACE_CACHE:
        return _PLACE_CACHE[key]
    wait = 1.1 - (time.monotonic() - _LAST_GEOCODE_AT)
    if wait > 0:
        time.sleep(wait)
    qs = urllib.parse.urlencode(
        {
            "lat": f"{lat:.6f}",
            "lon": f"{lon:.6f}",
            "format": "jsonv2",
            "accept-language": "zh-CN",
            "zoom": "18",
            "addressdetails": "1",
        }
    )
    place = ("", 0)
    try:
        geo = geo_json(f"https://nominatim.openstreetmap.org/reverse?{qs}")
        place = parse_place(geo)
    except Exception as exc:
        print(f"  地点反查失败：{exc}")
    _LAST_GEOCODE_AT = time.monotonic()
    _PLACE_CACHE[key] = place
    return place


def photo_day(taken_at: str) -> str:
    return str(taken_at or "")[:10]


def fill_photo_places(photos: list[dict], gps_by_id: dict[str, tuple[float, float]]) -> None:
    resolved: dict[str, tuple[str, int]] = {}
    for photo in photos:
        photo_id = str(photo.get("id") or "")
        gps = gps_by_id.get(photo_id)
        if gps:
            resolved[photo_id] = reverse_geocode(*gps)
        elif photo.get("place"):
            resolved[photo_id] = (str(photo.get("place") or ""), 3)

    clusters: list[list[dict]] = []
    for photo in photos:
        photo_id = str(photo.get("id") or "")
        gps = gps_by_id.get(photo_id)
        day = photo_day(str(photo.get("takenAt") or ""))
        placed = False
        if gps and day:
            for cluster in clusters:
                for sample in cluster:
                    sample_gps = gps_by_id.get(str(sample.get("id") or ""))
                    if (
                        sample_gps
                        and photo_day(str(sample.get("takenAt") or "")) == day
                        and haversine_meters(gps, sample_gps) <= PLACE_CLUSTER_METERS
                    ):
                        cluster.append(photo)
                        placed = True
                        break
                if placed:
                    break
        if not placed:
            clusters.append([photo])

    for cluster in clusters:
        best_place = ""
        best_score = -1
        for photo in cluster:
            place, score = resolved.get(str(photo.get("id") or ""), ("", 0))
            if place and (score > best_score or (score == best_score and len(place) > len(best_place))):
                best_place, best_score = place, score
        for photo in cluster:
            photo_id = str(photo.get("id") or "")
            if best_place:
                photo["place"] = best_place
            elif photo_id in resolved:
                photo["place"] = resolved[photo_id][0]
            else:
                photo["place"] = str(photo.get("place") or "")


def jpeg_bytes(img: Image.Image, max_side: int, quality: int) -> bytes:
    work = ImageOps.exif_transpose(img)
    if work.mode not in ("RGB", "L"):
        work = work.convert("RGB")
    elif work.mode == "L":
        work = work.convert("RGB")
    work.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    work.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise RuntimeError("需要 ffmpeg 才能把实况转成手机可播放格式，请重新运行 同步一刻相册.bat") from exc
    return imageio_ffmpeg.get_ffmpeg_exe()


def transcode_live_video(video: bytes) -> bytes:
    ffmpeg = find_ffmpeg()
    tmp_dir = PHOTOS_DIR / "_tmp"
    tmp_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp_dir) as folder:
        src = Path(folder) / "in.mp4"
        dst = Path(folder) / "out.mp4"
        src.write_bytes(video)
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(src),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-profile:v",
            "baseline",
            "-level",
            "3.1",
            "-vf",
            "scale='min(960,iw)':-2",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(dst),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not dst.is_file() or dst.stat().st_size < 32:
            detail = (result.stderr or result.stdout or "未知错误").strip().splitlines()
            raise RuntimeError("实况转码失败：" + (detail[-1] if detail else "未知错误"))
        return dst.read_bytes()


def source_path(item: dict | None) -> str:
    return str((item or {}).get("path") or "")


def is_livp_source(raw: bytes, item: dict | None = None) -> bool:
    if source_path(item).lower().endswith(".livp"):
        return True
    return raw[:2] == b"PK" and zipfile.is_zipfile(io.BytesIO(raw))


def unpack_source(raw: bytes, item: dict | None = None) -> tuple[bytes, bytes | None]:
    if not is_livp_source(raw, item):
        return raw, None
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise RuntimeError("实况包无法打开") from exc
    still = None
    video = None
    with archive:
        for name in archive.namelist():
            if name.endswith("/"):
                continue
            suffix = Path(name).suffix.lower()
            data = archive.read(name)
            if still is None and (suffix in IMAGE_SUFFIXES or name.lower().endswith(".heic")):
                still = data
            elif video is None and suffix in VIDEO_SUFFIXES:
                video = data
    if not still:
        raise RuntimeError("实况包里没有照片")
    return still, video


def open_still_image(raw: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
        return img
    except Exception as exc:
        if raw[4:12] in {b"ftypheic", b"ftypheif", b"ftypmif1", b"ftypmsf1"} and register_heif_opener is None:
            raise RuntimeError("需要 pillow-heif 才能读取 HEIC 照片，请重新运行 同步一刻相册.bat") from exc
        raise


def is_live_source(item: dict, extra: dict) -> bool:
    path = source_path(item).lower()
    name = Path(path).name
    return (
        str(extra.get("is_mp") or "") == "1"
        or path.endswith(".livp")
        or name.startswith("mvimg")
    )


def extract_motion_video(raw: bytes, extra: dict) -> bytes | None:
    offset = extra.get("mpv_offset")
    size = extra.get("mpv_size")
    try:
        offset_i = int(offset) if offset not in (None, "") else -1
        size_i = int(size) if size not in (None, "") else -1
    except (TypeError, ValueError):
        offset_i, size_i = -1, -1

    if offset_i >= 0 and size_i > 0 and offset_i + size_i <= len(raw):
        chunk = raw[offset_i : offset_i + size_i]
        if b"ftyp" in chunk[:64]:
            return chunk

    idx = raw.find(b"ftyp")
    if idx >= 4:
        start = idx - 4
        chunk = raw[start:]
        if chunk[4:8] == b"ftyp":
            return chunk
    return None


def ask_passphrase(confirm: bool) -> str:
    env = os.environ.get("PHOTO_PASSPHRASE", "").strip()
    if env:
        return env
    first = getpass.getpass("请输入照片墙口令（不会显示）：").strip()
    if not first:
        raise RuntimeError("口令不能为空")
    if confirm:
        second = getpass.getpass("请再次输入口令确认：").strip()
        if first != second:
            raise RuntimeError("两次口令不一致")
    if len(first) < 6:
        print("提示：口令偏短，建议使用更长的短语。")
    return first


def load_existing_meta() -> dict | None:
    if not META_PATH.is_file():
        return None
    try:
        return json.loads(META_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def unlock_existing(meta: dict, passphrase: str) -> bytes:
    salt = b64d(meta["salt"])
    key = derive_key(passphrase, salt)
    check = meta.get("check") or {}
    try:
        plain = decrypt_bytes(key, b64d(check["iv"]), b64d(check["data"]))
    except Exception as exc:
        raise RuntimeError("口令不正确，无法沿用已有加密照片") from exc
    if plain != CHECK_PLAINTEXT:
        raise RuntimeError("口令校验失败")
    return key


def write_encrypted(path: Path, key: bytes, plaintext: bytes) -> dict:
    iv, cipher = encrypt_bytes(key, plaintext)
    path.write_bytes(cipher)
    return {"file": path.name, "iv": b64e(iv)}


def download_original(item: dict) -> bytes:
    fsid = str(item.get("fsid"))
    dlink = item.get("dlink")
    if not dlink:
        raise RuntimeError(f"照片 {fsid} 缺少下载地址")
    extra = item.get("extra_info") or {}
    print(f"  下载 {extra.get('date_time') or fsid} …")
    raw = http_get(dlink, timeout=120)
    if len(raw) < 32:
        raise RuntimeError(f"照片 {fsid} 下载内容过短")
    return raw


def read_gps_from_bytes(raw: bytes, item: dict | None = None) -> tuple[float, float] | None:
    try:
        still, _video = unpack_source(raw, item)
        with open_still_image(still) as img:
            return extract_gps(img)
    except Exception:
        return None


def process_file(
    item: dict, key: bytes, existing: dict | None
) -> tuple[dict, tuple[float, float] | None]:
    fsid = str(item.get("fsid"))
    extra = item.get("extra_info") or {}
    live = is_live_source(item, extra)
    taken = extra.get("date_time") or ""
    width = int(extra.get("width") or 0)
    height = int(extra.get("height") or 0)
    size = int(item.get("size") or 0)
    mtime = int(item.get("mtime") or 0)

    thumb_name = f"{fsid}.thumb.bin"
    full_name = f"{fsid}.full.bin"
    video_name = f"{fsid}.live.bin"
    thumb_path = PHOTOS_DIR / thumb_name
    full_path = PHOTOS_DIR / full_name
    video_path = PHOTOS_DIR / video_name

    if (
        existing
        and existing.get("id") == fsid
        and existing.get("sourceSize") == size
        and existing.get("sourceMtime") == mtime
        and thumb_path.is_file()
        and full_path.is_file()
        and (
            not live
            or existing.get("live") is False
            or (video_path.is_file() and existing.get("videoCodec") == LIVE_VIDEO_CODEC)
        )
    ):
        print(f"  沿用已加密照片 {fsid}")
        record = dict(existing)
        gps = None
        if not str(record.get("place") or "").strip():
            try:
                gps = read_gps_from_bytes(download_original(item), item)
            except Exception as exc:
                print(f"  读取定位失败 {fsid}：{exc}")
        return record, gps

    raw = download_original(item)
    still, packed_video = unpack_source(raw, item)

    with open_still_image(still) as img:
        gps = extract_gps(img)
        display = ImageOps.exif_transpose(img)
        width, height = display.size
        thumb = jpeg_bytes(img, THUMB_MAX, JPEG_QUALITY_THUMB)
        full = jpeg_bytes(img, FULL_MAX, JPEG_QUALITY_FULL)

    record = {
        "id": fsid,
        "takenAt": taken.replace(":", "-", 2) if taken else "",
        "place": "",
        "width": width,
        "height": height,
        "live": False,
        "sourceSize": size,
        "sourceMtime": mtime,
        "thumb": write_encrypted(thumb_path, key, thumb),
        "full": write_encrypted(full_path, key, full),
    }

    video = packed_video
    if video is None and live:
        video = extract_motion_video(raw, extra)
    if video:
        record["live"] = True
        record["videoCodec"] = LIVE_VIDEO_CODEC
        record["video"] = write_encrypted(video_path, key, transcode_live_video(video))
    elif video_path.exists():
        video_path.unlink()

    return record, gps


def upgrade_existing_live_videos(meta: dict | None, key: bytes) -> None:
    # Existing live.bin files are already compressed derivatives. Re-encoding them
    # cannot restore detail, so codec changes must refresh from the album source.
    return


def cleanup_removed(keep_ids: set[str]) -> None:
    if not PHOTOS_DIR.is_dir():
        return
    for path in PHOTOS_DIR.glob("*.bin"):
        fsid = path.name.split(".", 1)[0]
        if fsid not in keep_ids:
            path.unlink()
            print(f"  已移除旧文件 {path.name}")


def sync() -> int:
    print(f"邀请码：{INVITE_CODE}")
    share_id, title = resolve_share_id(INVITE_CODE)
    print(f"相册：{title}（share_id={share_id}）")
    files = list_share_files(share_id)
    if not files:
        raise RuntimeError("分享相册里没有照片")
    print(f"共 {len(files)} 张")

    PHOTOS_DIR.mkdir(exist_ok=True)
    old_meta = load_existing_meta()
    old_photos = {
        str(p.get("id")): p for p in ((old_meta or {}).get("photos") or []) if p.get("id")
    }

    if old_meta and old_meta.get("salt") and old_meta.get("check"):
        passphrase = ask_passphrase(confirm=False)
        key = unlock_existing(old_meta, passphrase)
        salt = b64d(old_meta["salt"])
        check = old_meta["check"]
        upgrade_existing_live_videos(old_meta, key)
        META_PATH.write_text(
            json.dumps(old_meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        passphrase = ask_passphrase(confirm=True)
        salt = os.urandom(16)
        key = derive_key(passphrase, salt)
        iv, cipher = encrypt_bytes(key, CHECK_PLAINTEXT)
        check = {"iv": b64e(iv), "data": b64e(cipher)}

    photos = []
    gps_by_id: dict[str, tuple[float, float]] = {}
    keep_ids: set[str] = set()
    for item in files:
        fsid = str(item.get("fsid"))
        keep_ids.add(fsid)
        old = old_photos.get(fsid)
        record, gps = process_file(item, key, old)
        if not gps and not str(record.get("place") or "").strip() and old:
            record["place"] = str(old.get("place") or "")
        photos.append(record)
        if gps:
            gps_by_id[fsid] = gps

    print("正在识别拍摄地点…")
    fill_photo_places(photos, gps_by_id)
    place_n = sum(1 for p in photos if p.get("place"))
    print(f"已写入地点 {place_n}/{len(photos)} 张")

    cleanup_removed(keep_ids)

    meta = {
        "album": title,
        "inviteCode": INVITE_CODE,
        "shareId": share_id,
        "kdf": "PBKDF2",
        "hash": "SHA-256",
        "iterations": KDF_ITERATIONS,
        "cipher": "AES-GCM",
        "salt": b64e(salt),
        "check": check,
        "photos": photos,
    }
    META_PATH.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    live_n = sum(1 for p in photos if p.get("live"))
    print(f"已写入 {META_PATH.name} 与 photos/（{len(photos)} 张，其中实况 {live_n} 张）")
    print("口令未写入仓库。请记住口令，打开页面后输入才能查看照片。")
    return 0


def main() -> int:
    try:
        return sync()
    except Exception as exc:
        print(f"同步失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
