"""Thumbnail extraction and caching helper for images, videos, and RAW files."""

import hashlib
import io
import os
from pathlib import Path
import struct
from typing import List, Optional, Tuple
from PIL import Image, ImageOps

from .perf_tracker import perf_tracker

try:
    import rawpy
    HAS_RAWPY = True
except ImportError:
    HAS_RAWPY = False


RAW_EXTENSIONS = {
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2",
    ".dng", ".rw2", ".raw", ".orf", ".ori", ".raf", ".pef", ".srw",
    ".3fr", ".fff", ".erf", ".kdc", ".dcr", ".mrw", ".iiq", ".x3f"
}

VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".mts", ".m2ts", ".avi", ".mkv"
}


def _extract_via_rawpy(raw_path: Path) -> Optional[Image.Image]:
    """Extracts embedded thumbnail or decodes raw sensor data via rawpy (LibRaw)."""
    if not HAS_RAWPY:
        return None
    for attempt in (1, 2):
        file_obj = None
        try:
            if attempt == 1:
                target = str(raw_path)
            else:
                file_obj = open(raw_path, "rb")
                target = file_obj
            with rawpy.imread(target) as raw:
                # 1. Try embedded camera preview / thumbnail
                try:
                    thumb = raw.extract_thumb()
                    if thumb.format == rawpy.ThumbFormat.JPEG:
                        with Image.open(io.BytesIO(thumb.data)) as img:
                            return ImageOps.exif_transpose(img).copy()
                    elif thumb.format == rawpy.ThumbFormat.BITMAP:
                        img = Image.fromarray(thumb.data)
                        return ImageOps.exif_transpose(img).copy()
                except Exception:
                    pass

                # 2. Fast half-size raw demosaicing fallback
                try:
                    rgb = raw.postprocess(half_size=True, use_camera_wb=True)
                    img = Image.fromarray(rgb)
                    return ImageOps.exif_transpose(img).copy()
                except Exception:
                    pass
            break
        except Exception:
            pass
        finally:
            if file_obj:
                try:
                    file_obj.close()
                except Exception:
                    pass
    return None


def _extract_fuji_raf(raw_path: Path) -> Optional[Image.Image]:
    """Extracts embedded JPEG preview from Fujifilm RAF header."""
    try:
        with open(raw_path, "rb") as f:
            header = f.read(120)
            if header.startswith(b"FUJIFILMCCD-RAW"):
                jpg_offset = struct.unpack(">I", header[84:88])[0]
                jpg_len = struct.unpack(">I", header[88:92])[0]
                if jpg_offset > 0 and jpg_len > 0:
                    f.seek(jpg_offset)
                    jpg_data = f.read(jpg_len)
                    with Image.open(io.BytesIO(jpg_data)) as img:
                        return ImageOps.exif_transpose(img).copy()
    except Exception:
        pass
    return None


def _extract_canon_cr3(raw_path: Path) -> Optional[Image.Image]:
    """Extracts embedded JPEG preview from Canon CR3 (ISOBMFF container)."""
    try:
        file_size = raw_path.stat().st_size
        read_len = min(file_size, 32 * 1024 * 1024)
        with open(raw_path, "rb") as f:
            data = f.read(read_len)

        for marker in (b"PRVW", b"thmb"):
            idx = data.find(marker)
            if idx != -1:
                soi_idx = data.find(b"\xff\xd8\xff", idx, idx + 200)
                if soi_idx != -1:
                    with Image.open(io.BytesIO(data[soi_idx:])) as img:
                        img.load()
                        return ImageOps.exif_transpose(img).copy()
    except Exception:
        pass
    return None


def _extract_tiff_raw_preview(raw_path: Path) -> Optional[Image.Image]:
    """Extracts embedded JPEG preview from TIFF-based RAW files (CR2, NEF, ARW, DNG, PEF, ORF, ORI)."""
    candidates: List[Tuple[int, Image.Image]] = []
    header_buf_size = 256 * 1024
    try:
        file_size = raw_path.stat().st_size
        with open(raw_path, "rb") as f:
            # Read TIFF header/IFD region in a single block to minimize SMB roundtrips
            header_buf = f.read(min(file_size, header_buf_size))
            if len(header_buf) < 8:
                return None
            header = header_buf[:8]
            if header.startswith(b"II\x2a\x00") or header.startswith((b"IIRO", b"IIRS")):
                endian = "<"
            elif header.startswith(b"MM\x00\x2a") or header.startswith(b"MMOR"):
                endian = ">"
            else:
                return None

            def _read_at(offset: int, length: int) -> bytes:
                if offset >= 0 and offset + length <= len(header_buf):
                    return header_buf[offset:offset + length]
                f.seek(offset)
                return f.read(length)

            first_ifd_offset = struct.unpack(endian + "I", header[4:8])[0]
            ifd_queue = [first_ifd_offset]
            visited = set()

            while ifd_queue and len(visited) < 15:
                offset = ifd_queue.pop(0)
                if offset in visited or offset <= 0 or offset >= file_size - 18:
                    continue
                visited.add(offset)

                count_bytes = _read_at(offset, 2)
                if len(count_bytes) < 2:
                    break
                entry_count = struct.unpack(endian + "H", count_bytes)[0]
                if entry_count > 500:
                    continue

                strip_offsets: List[int] = []
                strip_counts: List[int] = []
                jpeg_offset = None
                jpeg_length = None

                entries_block = _read_at(offset + 2, entry_count * 12)
                for i in range(entry_count):
                    entry = entries_block[i * 12:(i + 1) * 12]
                    if len(entry) < 12:
                        break
                    tag, tag_type, count, val_or_off = struct.unpack(endian + "HHI I", entry)

                    if tag == 0x0111:  # StripOffsets
                        if count == 1:
                            strip_offsets = [val_or_off]
                        elif count > 1 and 0 < val_or_off < file_size:
                            fmt = (endian + ("I" * count)) if tag_type == 4 else (endian + ("H" * count))
                            size_needed = count * (4 if tag_type == 4 else 2)
                            off_bytes = _read_at(val_or_off, size_needed)
                            if len(off_bytes) == size_needed:
                                strip_offsets = list(struct.unpack(fmt, off_bytes))
                    elif tag == 0x0117:  # StripByteCounts
                        if count == 1:
                            strip_counts = [val_or_off]
                        elif count > 1 and 0 < val_or_off < file_size:
                            fmt = (endian + ("I" * count)) if tag_type == 4 else (endian + ("H" * count))
                            size_needed = count * (4 if tag_type == 4 else 2)
                            cnt_bytes = _read_at(val_or_off, size_needed)
                            if len(cnt_bytes) == size_needed:
                                strip_counts = list(struct.unpack(fmt, cnt_bytes))
                    elif tag == 0x0201:  # JPEGInterchangeFormat (SOI offset)
                        jpeg_offset = val_or_off
                    elif tag == 0x0202:  # JPEGInterchangeFormatLength
                        jpeg_length = val_or_off
                    elif tag in (0x014a, 0x8769, 0x927c):  # SubIFDs, ExifIFD, or Olympus MakerNotes
                        if count == 1 and val_or_off not in visited:
                            ifd_queue.append(val_or_off)
                        elif count > 1 and 0 < val_or_off < file_size:
                            sub_bytes = _read_at(val_or_off, count * 4)
                            if len(sub_bytes) == count * 4:
                                for s_off in struct.unpack(endian + ("I" * count), sub_bytes):
                                    if s_off not in visited:
                                        ifd_queue.append(s_off)

                next_ifd_bytes = _read_at(offset + 2 + entry_count * 12, 4)
                if len(next_ifd_bytes) == 4:
                    next_ifd = struct.unpack(endian + "I", next_ifd_bytes)[0]
                    if next_ifd > 0 and next_ifd not in visited:
                        ifd_queue.append(next_ifd)

                if jpeg_offset and jpeg_offset < file_size:
                    read_len = jpeg_length if (jpeg_length and jpeg_offset + jpeg_length <= file_size) else 16 * 1024 * 1024
                    data = _read_at(jpeg_offset, read_len)
                    if data.startswith(b"\xff\xd8"):
                        try:
                            with Image.open(io.BytesIO(data)) as img:
                                img.load()
                                candidates.append((img.width * img.height, ImageOps.exif_transpose(img).copy()))
                        except Exception:
                            pass

                elif strip_offsets and strip_counts and len(strip_offsets) == 1:
                    off = strip_offsets[0]
                    length = strip_counts[0]
                    if 0 < off < file_size and length > 500:
                        data = _read_at(off, min(length, 16 * 1024 * 1024))
                        if data.startswith(b"\xff\xd8"):
                            try:
                                with Image.open(io.BytesIO(data)) as img:
                                    img.load()
                                    candidates.append((img.width * img.height, ImageOps.exif_transpose(img).copy()))
                            except Exception:
                                pass
    except Exception:
        pass

    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]
    return None


def _extract_binary_scan_jpeg(raw_path: Path, max_scan_bytes: int = 48 * 1024 * 1024) -> Optional[Image.Image]:
    """Scans raw file bytes for embedded JPEG images and returns the highest resolution."""
    candidates: List[Tuple[int, Image.Image]] = []
    try:
        file_size = raw_path.stat().st_size
        read_len = min(file_size, max_scan_bytes)
        with open(raw_path, "rb") as f:
            data = f.read(read_len)

        pos = 0
        while pos < len(data) - 4:
            start = data.find(b"\xff\xd8\xff", pos)
            if start == -1:
                break
            try:
                with Image.open(io.BytesIO(data[start:])) as img:
                    img.load()
                    candidates.append((img.width * img.height, ImageOps.exif_transpose(img).copy()))
                    pos = start + max(img.width * img.height // 8, 4096)
            except Exception:
                pos = start + 4
    except Exception:
        pass

    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]
    return None


def extract_raw_embedded_jpeg(raw_path: Path) -> Optional[Image.Image]:
    """Extracts the highest-resolution embedded JPEG preview from camera RAW files safely."""
    # 0. Check companion JPEG file if present
    for comp_ext in [".jpg", ".jpeg", ".JPG", ".JPEG"]:
        comp = raw_path.with_suffix(comp_ext)
        if comp.exists() and comp != raw_path:
            try:
                with Image.open(comp) as img:
                    return ImageOps.exif_transpose(img).copy()
            except Exception:
                pass

    # 1. Format-specific direct container extractors (fastest)
    ext = raw_path.suffix.lower()
    if ext == ".raf":
        img = _extract_fuji_raf(raw_path)
        if img:
            return img

    if ext == ".cr3":
        img = _extract_canon_cr3(raw_path)
        if img:
            return img

    if ext in {".cr2", ".nef", ".arw", ".dng", ".orf", ".ori", ".pef", ".rw2", ".srw"}:
        img = _extract_tiff_raw_preview(raw_path)
        if img and img.width * img.height >= 480 * 320:
            return img

    # 2. Multi-page / SubIFD check via PIL
    try:
        with Image.open(raw_path) as img:
            frame_count = getattr(img, "n_frames", 1)
            candidates = []
            for f_idx in range(min(frame_count, 5)):
                try:
                    img.seek(f_idx)
                    img.load()
                    candidates.append((img.width * img.height, ImageOps.exif_transpose(img).copy()))
                except Exception:
                    pass
            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                return candidates[0][1]
    except Exception:
        pass

    # 3. rawpy (LibRaw) extraction
    if HAS_RAWPY:
        img = _extract_via_rawpy(raw_path)
        if img:
            return img

    # 4. Fallback: Pure-Python binary JPEG scan
    img = _extract_binary_scan_jpeg(raw_path)
    if img:
        return img

    return None


def get_thumbnail_cache_dir() -> Path:
    """Returns the local SSD directory used for persistent thumbnail caching."""
    base = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "Vitrina" / "thumb_cache"
    return Path.home() / ".cache" / "vitrina" / "thumb_cache"


def _thumbnail_cache_path(path: Path, max_size: Tuple[int, int]) -> Optional[Path]:
    try:
        st = path.stat()
        key_raw = f"{path}|{st.st_size}|{st.st_mtime_ns}|{max_size[0]}x{max_size[1]}"
        digest = hashlib.sha256(key_raw.encode("utf-8", errors="ignore")).hexdigest()
        return get_thumbnail_cache_dir() / f"{digest}.jpg"
    except OSError:
        return None


def _save_thumbnail_to_cache(cache_path: Path, pil_img: Image.Image) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        to_save = pil_img.convert("RGB") if pil_img.mode not in ("RGB", "L") else pil_img
        tmp_path = cache_path.with_suffix(".jpg.tmp")
        to_save.save(tmp_path, format="JPEG", quality=88)
        os.replace(tmp_path, cache_path)
    except Exception:
        pass


def generate_thumbnail(
    path: Path,
    max_size: Tuple[int, int] = (320, 320),
    use_disk_cache: bool = True,
) -> Optional[Image.Image]:
    """Generates a high-quality resized thumbnail for an image or RAW file (with local SSD cache)."""
    ext = path.suffix.lower()

    if ext in VIDEO_EXTENSIONS:
        return None

    cache_path = _thumbnail_cache_path(path, max_size) if use_disk_cache else None
    if cache_path is not None and cache_path.is_file():
        try:
            with Image.open(cache_path) as cached_img:
                return cached_img.copy()
        except Exception:
            pass

    pil_img: Optional[Image.Image] = None

    if ext in RAW_EXTENSIONS:
        pil_img = extract_raw_embedded_jpeg(path)

    if pil_img is None:
        try:
            with Image.open(path) as img:
                if ext in {".jpg", ".jpeg"}:
                    try:
                        img.draft("RGB", max_size)
                    except Exception:
                        pass
                pil_img = ImageOps.exif_transpose(img)
                pil_img.thumbnail(max_size, Image.Resampling.BICUBIC)
                result = pil_img.copy()
                if cache_path is not None:
                    _save_thumbnail_to_cache(cache_path, result)
                return result
        except Exception:
            return None

    try:
        pil_img = ImageOps.exif_transpose(pil_img)
        pil_img.thumbnail(max_size, Image.Resampling.BICUBIC)
        if cache_path is not None:
            _save_thumbnail_to_cache(cache_path, pil_img)
        return pil_img
    except Exception:
        return None


def load_preview_image(path: Path, max_dim: int = 3840) -> Optional[Image.Image]:
    """Loads a high-resolution preview image for single-view or quick-look.
    
    If max_dim <= 0, returns full native resolution without downsampling.
    Default max_dim is 3840 (4K UHD) for crisp detail on high-DPI displays.
    """
    ext = path.suffix.lower()
    if ext in VIDEO_EXTENSIONS:
        return None

    with perf_tracker.track("thumbnail.load_preview", ext=ext):
        pil_img: Optional[Image.Image] = None
        if ext in RAW_EXTENSIONS:
            pil_img = extract_raw_embedded_jpeg(path)

        if pil_img is None:
            try:
                with Image.open(path) as img:
                    if ext in {".jpg", ".jpeg"} and max_dim > 0:
                        try:
                            img.draft("RGB", (max_dim, max_dim))
                        except Exception:
                            pass
                    pil_img = ImageOps.exif_transpose(img)
                    if max_dim > 0 and max(pil_img.width, pil_img.height) > max_dim:
                        pil_img.thumbnail((max_dim, max_dim), Image.Resampling.BICUBIC)
                    return pil_img.copy()
            except Exception:
                return None

        try:
            if max_dim > 0 and max(pil_img.width, pil_img.height) > max_dim:
                pil_img.thumbnail((max_dim, max_dim), Image.Resampling.BICUBIC)
            return pil_img
        except Exception:
            return None
