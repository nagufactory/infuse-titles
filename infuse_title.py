#!/usr/bin/env python3
"""HandBrake の通常の MP4/M4V 用。音声の trak/udta/©nam を別ファイルで追加・更新。
例: python3 infuse_title.py movie1.mp4 "movie 2.mp4"
    python3 infuse_title.py --track 1 --title Stereo movie.mp4
    python3 infuse_title.py --list movie.mp4
自動モード（既定）では各音声の name を同じ音声の ©nam にコピーします。
空の name は無視します。既存の ©nam が異なる場合は出力側で更新します。
必要なものは Python 3.9 以降の標準ライブラリのみ。番号は音声だけを 1 から数える。
"""
import argparse, json, subprocess
import os
import errno
import tempfile
import shutil
import hashlib
from copy import copy
import time
import uuid
import ctypes
import struct
import sys
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from typing import NamedTuple

TITLE = b'\xa9nam'
UINT32 = 2**32 - 1

class Progress:
    """Send only the latest snapshot to this job's local UI."""
    def __init__(self):
        self.folder = None
        self.file = ''
        self.phase = ''
        self.total = self.done = self.last = 0

    def open(self, version):
        import atexit
        helper = Path(__file__).resolve().parents[1] / 'MacOS/InfuseProgress'
        self.folder = Path(tempfile.mkdtemp(prefix='InfuseProgress-'))
        try:
            self.ui = subprocess.Popen([helper, self.folder, version],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
        except OSError:
            shutil.rmtree(self.folder, ignore_errors=True)
            raise
        atexit.register(self.close)

    def close(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        try:
            self.ui.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.ui.terminate()

    def begin(self, phase, total=0):
        self.phase, self.total, self.done = phase, total, 0
        self.started = time.time()
        self.last = 0
        self.advance(0)

    def advance(self, size):
        if self.folder is None:
            return
        self.done += size
        now = time.monotonic()
        if size and now - self.last < 0.25 and self.done < self.total:
            return
        self.last = now
        if (self.folder / 'stop').exists():
            raise SystemExit('処理を停止しました。')
        payload = dict(file=self.file, phase=self.phase, done=self.done,
                       total=self.total, started=self.started, updated=time.time())
        try:
            tmp = self.folder / 'next'
            tmp.write_text(json.dumps(payload), encoding='utf-8')
            tmp.replace(self.folder / 'state')
        except OSError:
            # UI updates must never invalidate an otherwise successful transfer.
            pass

progress = Progress()


class Box(NamedTuple):
    tag: bytes
    start: int
    body: int
    end: int

def check(ok, message='MP4 の構造を確認できません。処理を中止します。'):
    if not ok:
        raise ValueError(message)

def boxes(f, start, end):
    while start < end:
        f.seek(start)
        check(end - start >= 8)
        size, tag = struct.unpack('>I4s', f.read(8))
        if size == 1:
            size, = struct.unpack('>Q', f.read(8))
        elif size == 0:
            size = end - start
        check(f.tell() <= start + size <= end)
        yield Box(tag, start, f.tell(), start + size)
        start += size

def children(data, parent):
    return list(boxes(BytesIO(data), parent.body, parent.end))

def find(items, tag, optional=False):
    found = [item for item in items if item.tag == tag]
    if optional and not found:
        return None
    check(len(found) == 1, f'{tag!r} が一意に決まりません。')
    return found[0]

def pack(tag, data):
    return struct.pack('>I4s', len(data) + 8, tag) + data

def audio_tracks(data, moov):
    for tr in children(data, moov):
        if tr.tag != b'trak':
            continue
        mdia = find(children(data, tr), b'mdia')
        hdlr = find(children(data, mdia), b'hdlr')
        p = hdlr.body
        check(hdlr.end >= p + 24)
        if data[p+8:p+12] == b'soun':
            yield tr, data[p+24:hdlr.end].rstrip(b'\0').decode('utf-8','replace')

def language_offset(data, tr):
    mdia = find(children(data, tr), b'mdia')
    parts = children(data, mdia)
    check(not any(b.tag == b'elng' for b in parts),
          '拡張言語タグ elng のある音声の言語編集には対応していません。')
    mdhd = find(parts, b'mdhd')
    check(mdhd.body < mdhd.end and data[mdhd.body] in (0, 1))
    offset = mdhd.body + (32 if data[mdhd.body] else 20)
    check(offset + 4 <= mdhd.end)
    return offset

def language_code(value):
    value = value.strip().lower()
    if not (len(value) == 3 and value.isascii() and value.isalpha()):
        raise argparse.ArgumentTypeError('言語は jpn、eng、und などの英字3文字で指定してください。')
    return value

def edit_languages(data, tracks, args):
    codes = getattr(args, 'set_language', None)
    if getattr(args, 'language', None):
        check(1 <= args.track <= len(tracks), '指定された音声番号がありません。')
        codes = [''] * len(tracks)
        codes[args.track-1] = args.language
    if not codes:
        return data, set()
    check(len(codes) == len(tracks), '言語の指定数と音声数が異なります。')
    result = bytearray(data)
    changed = set()
    for number, ((track, _), code) in enumerate(zip(tracks, codes), 1):
        if not code:
            continue
        pos = language_offset(data, track)
        value = sum((ord(c)-96) << shift for c, shift in zip(code, (10, 5, 0)))
        if struct.unpack_from('>H', data, pos)[0] != value:
            struct.pack_into('>H', result, pos, value)
            changed.add(track)
            print(f'音声 {number}   language → {code}')
    return bytes(result), changed

def labels(data, tr):
    udta = find(children(data, tr), b'udta', True)
    out = {}
    if udta:
        for item in children(data, udta):
            if item.tag in (TITLE, b'name', b'titl'):
                raw = data[item.body:item.end]
                if item.tag == TITLE:
                    raw = raw[4:4+int.from_bytes(raw[:2], 'big')]
                elif item.tag == b'titl':
                    raw = raw[6:]
                out[item.tag] = raw.rstrip(b'\0').decode('utf-8','replace')
    return out

def titled_track(data, target, title, sync_names):
    raw = title.encode('utf-8')
    check(0 < len(raw) <= 65535 and title.strip() and b'\0' not in raw,
          'タイトルの長さまたは文字が不正です。')
    tag = pack(TITLE, struct.pack('>HH', len(raw), 0x55c4) + raw)
    items = children(data, target)
    udta = find(items, b'udta', True)
    mdia = find(items, b'mdia')
    # QuickTime reads the 3GPP title (version/flags, language und, UTF-8, NUL).
    qt_title = pack(b'titl', struct.pack('>IH', 0, 0x55c4) + raw + b'\0')
    replace = (TITLE, b'name', b'titl') if sync_names else (TITLE,)
    kept = b''.join(data[b.start:b.end] for b in children(data, udta)
                    if b.tag not in replace) if udta else b''
    new_udta = pack(b'udta', kept + (pack(b'name', raw) + qt_title if sync_names else b'') + tag)
    parts = []
    for item in items:
        if item == udta:
            parts.append(new_udta)
        elif item == mdia and sync_names:
            # Keep the handler type, flags and reserved fields intact.
            h = find(children(data, mdia), b'hdlr')
            check(h.body + 24 <= h.end and data[h.body+8:h.body+12] == b'soun')
            handler = pack(b'hdlr', data[h.body:h.body+24] + raw + b'\0')
            parts.append(pack(b'mdia', data[mdia.body:h.start] + handler
                              + data[h.end:mdia.end]))
        else:
            parts.append(data[item.start:item.end])
    if udta is None:
        parts.append(new_udta)
    return pack(b'trak', b''.join(parts))

def apply_titles(data, moov, changes):
    # 元の moov の位置を基準に全トラックをまとめて組み直す。
    parts = []
    cursor = moov.body
    for track, title, sync_names in changes:
        check(cursor <= track.start)
        parts.append(data[cursor:track.start])
        parts.append(titled_track(data, track, title, sync_names))
        cursor = track.end
    parts.append(data[cursor:moov.end])
    return pack(b'moov', b''.join(parts))

def audio_info(path):
    streams = []
    try:
        streams = json.loads(subprocess.check_output([
            'ffprobe','-v','error','-select_streams','a','-show_entries',
            'stream=codec_name,channels:stream_tags=language','-of','json',str(path)
        ],timeout=15))['streams']
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        pass
    return streams

def audio_signature(path):
    return [(a.get('codec_name'), a.get('channels'), a.get('tags', {}).get('language', 'und'))
            for a in audio_info(path)]

def batch_warning(files, expected_count=None):
    issues = []
    for index, path in enumerate(files):
        signature = audio_signature(path)
        if not signature or any(not codec or not channels for codec, channels, _ in signature):
            issues.append(f'{path.name}　音声構成を確認できません。')
            if not index:
                break
            continue
        if not index:
            reference = signature
            if expected_count is not None and len(reference) != expected_count:
                issues.append(f'{path.name}　編集中に音声数が変わりました。')
                break
            continue
        if len(signature) != len(reference):
            issues.append(f'{path.name}　音声{len(signature)}本（基準は{len(reference)}本）')
            continue
        for n, (base, actual) in enumerate(zip(reference, signature), 1):
            if base != actual:
                diff = [f'{key} {a}（基準 {b}）' for key, a, b in
                        zip(('コーデック','チャンネル数','言語'), actual, base) if a != b]
                issues.append(f'{path.name}　音声{n}：' + '、'.join(diff))
                break
    if not issues:
        return ''
    lines = ['音声構成が異なるか、確認できない動画があります。全件の保存を中止しました。',
             f'基準：{files[0].name}', *issues[:8]]
    if len(issues) > 8:
        lines.append(f'ほか {len(issues)-8} 件')
    lines.append('同じ構成の動画を選び直すか、「1本ずつ編集」を選択してください。')
    return '\n'.join(lines)


def show_fields(path, data, tracks, names_only=False):
    streams = audio_info(path)
    print(path.name.replace('\n',' ').replace('\r',' '))
    for i,(tr,handler) in enumerate(tracks):
        tags = labels(data,tr)
        name = tags.get(b'name','')
        current = tags.get(TITLE,'')
        desc = ''
        if len(streams)==len(tracks):
            a=streams[i]
            lang=a.get('tags',{}).get('language','und')
            desc = f"　{a.get('codec_name','').upper()}　{a.get('channels','?')}ch"
            desc += '　'+lang
        if names_only:
            clean = ' '.join(name.splitlines()).replace('\0', '').strip()
            print(f"音声 {i+1}　{clean or '（未設定）'}{desc}")
            continue
        line = f"音声 {i+1} / {len(tracks)}{desc}　元の名前　{name or 'なし'}"
        for val in (line, '='+current):
            print(val.replace('\n',' ').replace('\r',' ').replace('\0',''))

def plan_titles(data, tracks, args):
    changes = []
    if args.set_title:
        check(len(args.set_title)==len(tracks),'音声トラック数が一致しません。')
    if args.title is not None:
        check(1 <= args.track <= len(tracks), '指定された音声番号がありません。')
    for number, (tr, handler) in enumerate(tracks, 1):
        items = labels(data, tr)
        name = items.get(b'name', '')
        current = items.get(TITLE, '')
        if args.list:
            print(f"音声 {number}   name={name!r}   handler_name={handler!r}   ©nam={current!r}   titl={items.get(b'titl', '')!r}")
            continue
        sync_names = args.title is not None or bool(args.set_title)
        if args.set_title:
            title = args.set_title[number-1]
        elif args.title is not None:
            if number != args.track:
                continue
            title = args.title
        else:
            title = ''
        if sync_names and title.strip():
            if args.set_title and title == current == name == handler == items.get(b'titl'):
                continue
        else:
            # Blank edits fill only missing titles, using this file's own name.
            if sync_names and current.strip():
                continue
            sync_names = False
            if not name.strip():
                print(f'音声 {number}   name が空のため変更なし（©nam={current!r}）')
                continue
            if name == current:
                print(f'音声 {number}   ©nam={current!r} は設定済み')
                continue
            check('\ufffd' not in name and '\0' not in name,
                  f'音声 {number} の name を正しく読み取れません。')
            title = name
        print(f'音声 {number}   ©nam  {current!r} → {title!r}')
        changes.append((tr, title, sync_names))
    return changes

def update_offsets(data, old, media):
    # Web 最適化ファイルでは moov が mdat の前にある。全トラックの参照位置を補正。
    delta = len(data) - (old.end - old.start)
    result = bytearray(data)
    def visit(parent):
        for item in children(data, parent):
            tag, start, p, end = item
            check(tag not in (b'mvex', b'cmov', b'saio', b'senc', b'iloc'),
                  'フラグメント化・圧縮・暗号化などの特殊なファイルには対応していません。')
            if tag in (b'trak', b'mdia', b'minf', b'stbl'):
                visit(item)
            if tag not in (b'stco', b'co64'):
                continue
            fmt = struct.Struct('>I' if tag == b'stco' else '>Q')
            count, = struct.unpack_from('>I', data, p + 4)
            check(p + 8 + count * fmt.size == end)
            for i in range(p + 8, end, fmt.size):
                pos, = fmt.unpack_from(data, i)
                check(any(m.body <= pos < m.end for m in media),
                      'ファイル外のデータを参照するトラックには対応していません。')
                if pos >= old.end and delta:
                    check(fmt.size == 8 or pos + delta <= UINT32,
                          '32ビットのチャンク位置の上限を超えるため中止しました。')
                    fmt.pack_into(result, i, pos + delta)
    visit(find(boxes(BytesIO(data), 0, len(data)), b'moov'))
    return result

def copy_bytes(src, dst, count):
    while count:
        buf = src.read(min(count, 8 * 1024 * 1024))
        check(buf, '入力ファイルが途中で終了しました。')
        dst.write(buf)
        progress.advance(len(buf))
        count -= len(buf)

def publish(temp, dest):
    # Never replace an output created by another process during the copy.
    if sys.platform == 'darwin':
        rename = ctypes.CDLL(None, use_errno=True).renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        if rename(os.fsencode(temp), os.fsencode(dest), 4):  # RENAME_EXCL
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(dest))
    else:
        os.link(temp, dest)
        temp.unlink()

TRANSIENT = {errno.EBADF, errno.EIO, errno.ETIMEDOUT, errno.ENOTCONN,
             errno.ECONNRESET, errno.EPIPE, errno.ENETDOWN, errno.EHOSTUNREACH,
             getattr(errno, 'ESTALE', -1), getattr(errno, 'ENODATA', -1)}

def identity(info):
    return (info.st_ino, info.st_size, info.st_mtime_ns)

def file_identity(path):
    # SMB directory entries may still report an old size or timestamp.
    with path.open('rb') as f:
        return identity(os.fstat(f.fileno()))

def network_mount(path):
    if sys.platform != 'darwin':
        return None
    real = path.resolve()
    mounts = subprocess.check_output(['/sbin/mount'], text=True)
    found = []
    for line in mounts.splitlines():
        source, sep, rest = line.partition(' on ')
        root, _, options = rest.rpartition(' (')
        if sep and root and Path(root) in real.parents:
            found.append((len(root), root, source, options.split(',')[0]))
    if found:
        _, root, source, kind = max(found)
        if kind in ('smbfs', 'afpfs', 'nfs', 'webdav'):
            return root, source
    return None

def retry_transfer(operation):
    for delay in (0, 3, 8):
        if delay:
            progress.begin(f'転送を再試行します（{delay}秒後）')
            time.sleep(delay)
        try:
            return operation()
        except OSError as exc:
            if delay == 8 or exc.errno not in TRANSIENT | {errno.ENOENT}:
                raise
            print(f'転送を再試行します（{exc.errno}）。', flush=True)

def transfer(source, target):
    h = hashlib.sha256()
    with source.open('rb') as src, target.open('xb') as dst:
        while True:
            block = src.read(1024 * 1024)
            if not block:
                break
            dst.write(block)
            h.update(block)
            progress.advance(len(block))
        progress.begin('Macへの書き込みを確定中')
        dst.flush()
        os.fsync(dst.fileno())
        check(os.fstat(dst.fileno()).st_size == os.fstat(src.fileno()).st_size,
              '転送サイズが一致しません。')
    return h.digest()

def checksum(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
            progress.advance(len(block))
    return h.digest()

def output_path(path, numbered):
    dest = path.with_name(path.stem + '.infuse' + path.suffix)
    index = 1
    while numbered and os.path.lexists(dest):
        index += 1
        dest = path.with_name(f'{path.stem}.infuse-{index}{path.suffix}')
    return dest

def stage_network(path, args, mount):
    # Skip unchanged inputs without downloading the entire movie.
    probe = copy(args)
    probe.preview = True
    status = process_direct(path, probe)
    args.reference = getattr(probe, "reference", None)
    if status != '保存予定':
        return status
    dest = output_path(path, args.set_title)
    if os.path.lexists(dest):
        return '出力済み'
    original = retry_transfer(lambda: file_identity(path))
    base = Path('/private/tmp') if sys.platform == 'darwin' else Path(tempfile.gettempdir())
    needed = original[1] * 2 + 512 * 1024**2
    check(shutil.disk_usage(base).free >= needed,
          f'Macの作業領域に約 {needed / 1024**3:.1f} GiB の空きが必要です。')
    work = Path(tempfile.mkdtemp(prefix='InfuseTitles-', dir=base))
    local = work / path.name
    finished = output_path(local, False)
    keep = False

    def verify_original():
        check(network_mount(path) == mount, '元のNAS共有が接続されていません。')
        check(file_identity(path) == original, 'NAS上の元動画が変わりました。')

    def download():
        progress.begin("NASからMacにコピー中", original[1])
        verify_original()
        local.unlink(missing_ok=True)
        transfer(path, local)
        verify_original()
        check(local.stat().st_size == original[1], 'ダウンロードが不完全です。')

    def upload():
        output_size = finished.stat().st_size
        progress.begin("NASへ転送中", output_size)
        verify_original()
        # SMB need not support RENAME_EXCL. Create only a new output.
        owned = None
        try:
            with finished.open('rb') as src, dest.open('xb') as dst:
                owned = os.fstat(dst.fileno()).st_ino
                expected = hashlib.sha256()
                for block in iter(lambda: src.read(1024 * 1024), b''):
                    expected.update(block)
                    dst.write(block)
                    progress.advance(len(block))
                progress.begin('NASへの書き込みを確定中')
                dst.flush()
                os.fsync(dst.fileno())
            progress.begin('NASの保存内容を照合中', output_size)
            if checksum(dest) != expected.digest():
                raise OSError(errno.EIO, 'NASへの転送内容が一致しません。')
            verify_original()
        except BaseException:
            if owned:
                try:
                    if network_mount(path) == mount and dest.lstat().st_ino == owned:
                        dest.unlink()
                except OSError:
                    pass
            raise

    try:
        print('NASからMacにコピーしています。', flush=True)
        retry_transfer(download)
        progress.begin('タイトルと言語を編集中')
        status = process_direct(local, args)
        if status != '保存':
            return status
        keep = True
        try:
            local.unlink()
            print('NASに転送して照合しています。', flush=True)
            retry_transfer(upload)
        except SystemExit as exc:
            raise SystemExit(f'{exc}\nMacの一時保存先\n{finished}') from exc
        except (OSError, ValueError) as exc:
            raise ValueError(f'NASへの保存を確認できません。{exc}\nMacの一時保存先（早めに移動してください）\n{finished}') from exc
        keep = False
        print(f'NASに保存しました。\n{dest}')
        return '保存'
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)

def process_file(path, args):
    progress.begin('動画を確認中')
    if not (args.fields or args.list or args.preview):
        mount = network_mount(path)
        if mount:
            return stage_network(path, args, mount)
    progress.begin('タイトルと言語を編集中')
    return process_direct(path, args)

def process_direct(path, args):
    original = None
    for delay in (0, 3, 8):
        if delay:
            time.sleep(delay)
        try:
            if original is None:
                original = file_identity(path)
            return process_once(path, args, original)
        except OSError as exc:
            if exc.errno not in TRANSIENT and not (delay and exc.errno == errno.ENOENT):
                raise
            if delay == 8:
                raise OSError(exc.errno, f'{path.name} を2回再試行しました。接続を確認し、Macにコピーして処理してください。') from exc
            print(f'ファイル操作が中断されました（{exc.errno}）。再試行します。', flush=True)

def process_once(path, args, original):
    with path.open('rb') as src:
        info = os.fstat(src.fileno())
        check(identity(info) == original, "元ファイルが変わったため処理を中止しました。")
        total = info.st_size
        top = list(boxes(src, 0, total))
        check(all(b.tag in (b'ftyp', b'free', b'skip', b'wide', b'moov', b'mdat') for b in top),
              '通常の HandBrake MP4 以外の構造です。処理を中止しました。')
        media = [b for b in top if b.tag == b'mdat']
        check(media, '映像・音声データがありません。')
        old = find(top, b'moov')
        length = old.end - old.start
        check(length <= 512 * 1024**2, 'メタデータが大きすぎます。')
        src.seek(old.start)
        data = src.read(length)
        moov = find(boxes(BytesIO(data), 0, len(data)), b'moov')
        tracks = list(audio_tracks(data, moov))
        check(tracks, '音声トラックが見つかりません。')
        if args.fields:
            show_fields(path, data, tracks, getattr(args, "names", False))
            return '確認済み'
        if args.set_title and args.summary:
            if len(args.set_title)!=len(tracks):
                return '音声数が異なるため除外'
            signature = audio_signature(path)
            if args.reference is None:
                check(len(signature)==len(tracks),'先頭ファイルの音声構成を確認できません。')
                args.reference=signature
            elif signature!=args.reference:
                return '音声構成が異なるため除外'
        data, language_changes = edit_languages(data, tracks, args)
        changes = [] if getattr(args, 'language', None) and args.title is None else plan_titles(data, tracks, args)
        if args.list:
            return '確認済み'
        if not changes and not language_changes:
            print('変更対象がないため、ファイルは作成しませんでした。')
            return '変更なし'
        if args.preview:
            return '保存予定'
        dest = output_path(path, args.set_title)
        if os.path.lexists(dest):
            return '出力済み'
        updated = apply_titles(data, moov, changes) if changes else data
        result = update_offsets(updated, old, media)
        print(f'音声 {len(language_changes.union(t for t, _, _ in changes))} 件を更新し、別ファイルにコピーします。', flush=True)
        temp = dest.with_name(f'.infuse-{uuid.uuid4().hex}.part')
        created = False
        try:
            progress.begin('タイトルと言語を編集中・Macに保存中', total - length + len(result))
            with temp.open('xb') as dst:
                created = True
                src.seek(0)
                copy_bytes(src, dst, old.start)
                dst.write(result)
                progress.advance(len(result))
                src.seek(old.end)
                copy_bytes(src, dst, total-old.end)
                progress.begin('保存内容を確認中')
                dst.flush()
                os.fsync(dst.fileno())
                check(os.fstat(dst.fileno()).st_size == total - length + len(result),
                      '保存サイズが一致しません。')
                check(identity(os.fstat(src.fileno())) == original,
                      'コピー中に元ファイルが変更されました。')
            src.close()
            try:
                publish(temp, dest)
            except FileExistsError:
                return '出力済み'
            created = False
        finally:
            if created:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    print(f'一時ファイルを削除できませんでした。{temp}', file=sys.stderr)
        print(f'保存しました。\n{dest}')
        return '保存'

def run(args):
    total = len(args.files)
    results = []
    seen = set()
    for index, path in enumerate(args.files, 1):
        progress.file = f'{index} / {total}　{path.name}'
        if not args.summary:
            print(f'\n[{index}/{total}] {path}', flush=True)
        try:
            path = path.expanduser()
            key = os.path.abspath(path)
            if key in seen:
                status = '重複'
            else:
                seen.add(key)
                if args.summary:
                    with redirect_stdout(StringIO()):
                        status = process_file(path, args)
                else:
                    status = process_file(path, args)
            detail = {'出力済み': '同名の出力があるため上書きしません。',
                      '重複': '同じファイルが複数回指定されました。'}.get(status, '')
        except (OSError, ValueError, struct.error, RuntimeError, OverflowError) as exc:
            status, detail = 'エラー', str(exc)
        if index==1 and args.set_title and args.reference is None:
            print('先頭ファイルの確認に失敗したため中止しました。'+detail)
            return 1
        results.append((path, status, detail))
        if detail and not args.summary:
            print(f'{status}　{detail}', flush=True)

    errors = sum(status == 'エラー' for _, status, _ in results)
    action = '確認済み' if args.list else '保存'
    if args.preview:
        action='保存予定'
    done = sum(status == action for _, status, _ in results)
    skipped = total - done - errors
    if total > 1 or args.summary:
        print(f'合計 {total} 件　{action} {done} 件　スキップ {skipped} 件　エラー {errors} 件')
        if args.summary:
            if done and not args.preview:
                print('元のファイルと同じフォルダに .infuse 付きで保存しました。')
            issues = sorted((r for r in results if r[1] != action), key=lambda r: r[1] != 'エラー')
            for path, status, detail in issues[:8]:
                print(f'{path.name}　{status}　{detail}')
            if len(issues) > 8:
                print(f'ほか {len(issues) - 8} 件')
        else:
            for path, status, detail in results:
                print(f'[{status}] {path}')
    # 単一ファイル指定時の既存の終了コードを維持する。
    if args.preview: return 0
    return int(bool(errors) or (total == 1 and results[0][1] == '出力済み' and not args.summary))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('files', nargs='+', type=Path, metavar='MP4', help='元の MP4 ファイル（複数指定可）')
    parser.add_argument('--summary', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--track', type=int, help='--title で指定する音声番号（既定は 1）')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check-batch', action='store_true', help=argparse.SUPPRESS)
    mode.add_argument('--auto', action='store_true', help='全音声の name から ©nam を自動設定（既定）')
    mode.add_argument('--title', help='新しい音声タイトル')
    mode.add_argument('--list', action='store_true', help='音声の名前を確認するだけで終了')
    mode.add_argument('--names', action='store_true', help='音声の name だけをタイトルと区別して表示')
    mode.add_argument('--fields',action='store_true',help=argparse.SUPPRESS)
    mode.add_argument('--set-title',action='append',help=argparse.SUPPRESS)
    parser.add_argument('--preview',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--language', type=language_code, help='音声の言語（例 jpn、eng、und）')
    parser.add_argument('--set-language', action='append', type=lambda v: language_code(v) if v else '', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.language and (args.list or args.auto or args.names or args.fields or args.set_title):
        parser.error('--language は単独または --title と使用してください。')
    if args.set_language and not args.set_title:
        parser.error('--set-language requires --set-title')
    if args.check_batch or (args.set_title and args.summary):
        warning = batch_warning(args.files, len(args.set_title) if args.set_title else None)
        if args.check_batch:
            if warning:
                print(warning)
            sys.exit(0)
        if warning:
            sys.exit(warning)
    args.reference=None
    if os.environ.get('INFUSE_PROGRESS_VERSION') and not (args.preview or args.fields or args.list or args.names):
        progress.file = args.files[0].name
        progress.open(os.environ['INFUSE_PROGRESS_VERSION'])
    if args.names:
        args.fields = True
    if args.fields or (args.set_title and not args.summary):
        if len(args.files)!=1:
            parser.error('編集するファイルを1件指定してください。')
        try:
            status=process_file(args.files[0],args)
            if status=='出力済み': sys.exit('出力先がすでに存在します。')
        except (OSError, ValueError, struct.error) as exc:
            sys.exit(str(exc))
        sys.exit(0)
    if args.track is not None and args.title is None and not args.language:
        parser.error('--track には --title または --language を指定してください。全音声の自動処理には --track は不要です。')
    if args.track is None:
        args.track = 1
    try:
        sys.exit(run(args))
    except KeyboardInterrupt:
        sys.exit('中断しました。')
