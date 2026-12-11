"""Stage exactly indexed RGB inputs and verify every decoded frame and timestamp."""
import hashlib
import json
import os
import re
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import END, FPS, H, ORIGINAL, PRIOR, ROOT, W, WINDOWS, frame_dir, frame_file, report, sha

cv2.setNumThreads(2)


def rgb(path):
    with Image.open(path) as im:
        im.load()
        assert im.size == (W,H) and im.mode in {"RGB", "RGBA"}, path
        return np.asarray(im.convert("RGB"))


def track_boxes(path):
    """Read independent timing/sample metadata from the small MP4 container."""
    data = path.read_bytes()

    def children(lo, hi):
        while lo < hi:
            size = int.from_bytes(data[lo:lo+4], "big")
            kind = data[lo+4:lo+8]
            header = 8
            if size == 1:
                size = int.from_bytes(data[lo+8:lo+16], "big")
                header = 16
            if size == 0:
                size = hi - lo
            assert header <= size <= hi-lo, (kind, size)
            yield kind, lo+header, lo+size
            lo += size

    def child(parent, kind):
        box, = [(a,b) for tag,a,b in children(*parent) if tag == kind]
        return box

    def uint(start, length=4):
        return int.from_bytes(data[start:start+length], "big")

    assert data[4:8] == b"ftyp"
    moov = child((0,len(data)), b"moov")
    track = child(moov,b"trak")
    media = child(track,b"mdia")
    mdhd, _ = child(media,b"mdhd")
    hd, _ = child(media,b"hdlr")
    assert data[hd+8:hd+12] == b"vide"
    version = data[mdhd]
    assert version in (0,1)
    offset = mdhd + (12 if version == 0 else 20)
    scale, duration = uint(offset), uint(offset+4, 4 if version == 0 else 8)
    table = child(child(media,b"minf"),b"stbl")
    sts, _ = child(table,b"stts")
    count = uint(sts+4)
    timings = [(uint(sts+8+i*8), uint(sts+12+i*8)) for i in range(count)]
    ds, _ = child(table,b"stsd")
    assert uint(ds+4) == 1 and data[ds+12:ds+16] == b"avc1"
    entry = ds + 8
    assert uint(entry+32, 2) in (640, W)
    color = {}
    avc = None
    for kind, lo, hi in children(entry+86, entry+uint(entry)):
        if kind == b"avcC":
            assert data[lo] == 1 and hi-lo >= 7
            avc = "avc1." + data[lo+1:lo+4].hex()
        if kind == b"colr":
            color["type"] = data[lo:lo+4].decode()
            if color["type"] in {"nclx", "nclc"}:
                color.update(primaries=uint(lo+4,2), transfer=uint(lo+6,2), matrix=uint(lo+8,2),
                             full_range=bool(data[lo+10] & 128) if hi-lo >= 11 else None)
    assert avc is not None
    x264 = re.search(rb"x264 - core (\d+) [^\x00]+?options: ([ -~]+)", data)
    assert x264
    options = dict(token.split("=",1) for token in x264[2].decode("ascii").split() if "=" in token)
    settings = {key: options[key] for key in ("threads","lookahead_threads","keyint","bframes","rc","crf")}
    return dict(color_box=color, avc_codec=avc, x264_core=int(x264[1]), x264=settings, media_timescale=scale, duration_ticks=duration, timing_runs=timings)


def decode(path, count, width=W, height=H):
    timing = track_boxes(path)
    assert timing["color_box"] == dict(type="nclx",primaries=1,transfer=1,matrix=1,full_range=False)
    assert timing["avc_codec"] == ("avc1.640020" if width == W else "avc1.64001e")
    assert timing["x264"]["rc"] == "crf"
    assert float(timing["x264"]["crf"]) == (17 if width == W else 20)
    scale = timing["media_timescale"]
    assert timing["duration_ticks"] * FPS == count * scale, timing
    assert sum(n for n, ticks in timing["timing_runs"]) == count
    assert all(ticks*FPS == scale for n,ticks in timing["timing_runs"])
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    assert cap.isOpened() and cap.getBackendName() == "FFMPEG", path
    pixfmt = int(cap.get(cv2.CAP_PROP_CODEC_PIXEL_FORMAT)).to_bytes(4,"little",signed=True)
    codec = int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4,"little")
    assert pixfmt in {b"I420",b"YV12"} and codec == b"h264", (codec,pixfmt)
    assert [cap.get(p) for p in [cv2.CAP_PROP_FPS, cv2.CAP_PROP_FRAME_COUNT,
                                cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT]] == [FPS,count,width,height]
    frames, pts = [], []
    try:
        for i in range(count):
            ok, bgr = cap.read()
            assert ok and bgr.shape == (height,width,3), (path,i)
            frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            pts.append(cap.get(cv2.CAP_PROP_POS_MSEC))
        assert not cap.read()[0], path
    finally:
        cap.release()
    assert np.allclose(pts,np.arange(count)*1000/FPS, rtol=0,atol=.001), pts
    assert len({hashlib.sha256(a).digest() for a in frames}) == count
    return frames, dict(**timing, frames=count, dimensions=[width,height], fps=FPS, pts_ms=pts,
                        duration_seconds=count/FPS, codec="H.264", pixel_format="yuv420p",
                        decoder_fourcc=pixfmt.decode())


def mad(a,b):
    return float(np.mean(cv2.absdiff(a,b)))


def frame_thumbnail(image):
    return cv2.resize(image, (128,96), interpolation=cv2.INTER_AREA).astype(np.float32)


def compare(frames, sources, indices, candidates=None):
    if candidates is None:
        candidates = {n: frame_thumbnail(a) for n,a in zip(indices,sources,strict=True)}
    candidate_indices = list(candidates)
    thumbnails = np.stack(list(candidates.values()))
    rows = []
    for i, (a,b) in enumerate(zip(frames,sources,strict=True)):
        thumb = frame_thumbnail(a)
        l1 = np.abs(thumbnails - thumb).mean(axis=(1,2,3))
        ranked = np.argsort(l1)
        psnr = cv2.PSNR(a,b)
        match = candidate_indices[ranked[0]]
        assert match == indices[i] and psnr >= 34 and float(a.std()) > 10, (indices[i], match, psnr)
        rows.append(dict(frame=indices[i], psnr_db=psnr, nearest_margin=float(l1[ranked[1]]-l1[ranked[0]]),
                         source_mad=mad(a,b), rgb_sha256=hashlib.sha256(a).hexdigest(), decoded_luma_std=float(cv2.cvtColor(a,cv2.COLOR_RGB2GRAY).std()),
                         previous_mad=mad(a,frames[i-1]) if i else None))
    return rows



def display_sharpness(image):
    luma = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype(np.float32)
    dx = cv2.Sobel(luma,cv2.CV_32F,1,0)
    dy = cv2.Sobel(luma,cv2.CV_32F,0,1)
    high = luma-cv2.GaussianBlur(luma,(7,7),1.1)
    return [float(np.hypot(dx,dy).mean()), float(np.abs(high).mean())]


def sample_comparison(frames, baseline):
    sheet = Image.new("RGB", (1280, 12*258), "#201e1b")
    draw = ImageDraw.Draw(sheet)
    comparisons = []
    for i,(n,hd) in enumerate(frames.items()):
        old = baseline[n-1]
        geometry = cv2.PSNR(cv2.resize(hd,(640,480),interpolation=cv2.INTER_AREA),old)
        assert geometry >= 30, (n,geometry)
        a = display_sharpness(cv2.resize(old,(768,576),interpolation=cv2.INTER_CUBIC))
        b = display_sharpness(cv2.resize(hd,(768,576),interpolation=cv2.INTER_AREA))
        comparisons.append(dict(frame=n,geometry_color_psnr_db=geometry,original=a,hd=b,
                                gain_percent=[100*(y/x-1) for x,y in zip(a,b)]))
        # Centre crop at the same display scale, plus full composition thumbnails.
        for col, frame in enumerate((old,hd)):
            label = "Original" if col == 0 else "HD"
            full = Image.fromarray(frame)
            display = full.resize((768,576),Image.Resampling.BICUBIC)
            x,y = col*640,i*258
            sheet.paste(full.resize((320,240),Image.Resampling.LANCZOS),(x,y+18))
            sheet.paste(display.crop((224,178,544,418)),(x+320,y+18))
            draw.text((x+6,y+1), f"{n:02} {label} | entire view and equal-size center crop", fill="white")
    sheet.save(ROOT/"sample-comparison.png")
    median = np.median([row["gain_percent"] for row in comparisons],axis=0).tolist()
    assert all(value > 0 for value in median), median
    return dict(display_size=[768,576], metrics=["mean Sobel magnitude", "mean absolute high-pass luma"],
                median_gain_percent=median, comparisons=comparisons)


def commands(mode):
    indices = tuple(range(1, END+1))
    clips = {f"{name}-s04": ns for name,ns in WINDOWS.items()} if mode.endswith("sample") else {"calibrated": indices}
    if mode.startswith("prepare"):
        for name,numbers in clips.items():
            dest = ROOT/"encode-inputs"/name
            dest.mkdir(parents=True,exist_ok=True)
            for i,n in enumerate(numbers,1):
                source = frame_file(4,n)
                row = json.loads((frame_dir(4,n)/"frame.json").read_text(encoding="utf8"))
                assert row["frame"] == n and sha(source) == row["files"]["color.png"]
                target = dest/f"{i:04}.png"
                if target.exists():
                    assert os.path.samefile(source,target) or sha(target) == row["files"]["color.png"]
                else:
                    os.link(source,target)
            assert sorted(p.name for p in dest.iterdir()) == [f"{i:04}.png" for i in range(1,len(numbers)+1)]
        return
    baseline, base_info = decode(ORIGINAL,END,640,480)
    output, samples = {"original": base_info}, {}
    candidates = ({n: frame_thumbnail(rgb(frame_file(4,n)))
                   for numbers in WINDOWS.values() for n in numbers}
                  if mode.endswith("sample") else None)
    for name,numbers in clips.items():
        path = (ROOT/"media" if name == "calibrated" else ROOT)/f"{name}.mp4"
        decoded, meta = decode(path,len(numbers))
        sources = [rgb(frame_file(4,n)) for n in numbers]
        assert len({hashlib.sha256(frame).digest() for frame in sources}) == len(numbers)
        meta["association"] = compare(decoded,sources,numbers,candidates)
        meta.update(bytes=path.stat().st_size, sha256=sha(path),
                    encoder="Blender 5.2.5 FFmpeg, MPEG4 H.264 PERC_LOSSLESS / GOOD, no audio",
                    input="indexed display-referred RGB PNG, Standard/None, 4:3 square pixels")
        if name == "calibrated":
            assert sorted(p.name for p in (ROOT/"render-s04").iterdir() if p.is_dir()) == [f"{i:04}" for i in indices]
            sync = json.loads((ROOT/"render-s04"/"scene-sync.json").read_text(encoding="utf8"))
            jumps = []
            for i in range(END):
                n = i+1
                row = json.loads((frame_dir(4,n)/"frame.json").read_text(encoding="utf8"))
                prior = json.loads((PRIOR/"render-s04"/f"{n:04}"/"frame.json").read_text(encoding="utf8"))
                assert row["frame"] == prior["frame"] == n
                assert row["reveal"] == prior["reveal"] == sync["reveal"][i]
                assert row["layers"] == prior["layers"] and row["pose"] == prior["pose"]
                assert all(row["pose"][k] == v for k,v in sync["camera_frames"][i].items())
                if not i:
                    continue
                before = mad(baseline[i],baseline[i-1])
                after = mad(decoded[i],decoded[i-1])
                assert after <= max(before*1.65,before+3) and after >= min(before*.55,before-.7), (n,before,after)
                jumps.append(dict(frame=n,original_mad=before,hd_mad=after))
            meta["adjacent_mad"] = jumps
        else:
            samples.update(zip(numbers,decoded,strict=True))
        output[name] = meta
    if samples:
        output["display_sharpness"] = sample_comparison(samples,baseline)
    report(f"video-{mode.removeprefix('verify-')}.json",output)
    print("MEDIA_VERIFIED",mode,[len(v["association"]) for v in output.values() if "association" in v])


if __name__=="__main__":
    mode, = sys.argv[1:]
    assert mode in {"prepare-sample","verify-sample","prepare-full","verify-full"}
    commands(mode)
