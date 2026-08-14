#!/usr/bin/env python3
"""
dicom_export.py - export original pixel data from DICOM files to lossless
viewable images.

Version 2026.08.14.1

Handles:
  * uncompressed and JPEG-Lossless / JPEG-2000 compressed transfer syntaxes
  * MONOCHROME1 inversion (bone bright, air black)
  * grayscale (8/12/16-bit) and RGB secondary-capture images
  * non-image objects (Structured Reports, dose reports) -> metadata only
  * multi-frame objects -> one image per frame

Outputs, per input:
  <name>_16bit.png / .tif   native resolution, 16-bit depth, lossless (grayscale)
  <name>_rgb.png            lossless RGB (color secondary captures)
  <name>_8bit.png           lossless 8-bit, for anything that can't read 16-bit
  <name>_meta.txt           full DICOM header dump

Usage: python3 dicom_export.py *.dcm [-o OUTDIR] [--voi]

Requires: pydicom, numpy, pillow, and for compressed files a decoder:
    pip install pylibjpeg pylibjpeg-libjpeg pylibjpeg-openjpeg
  (or: pip install python-gdcm)
"""

import argparse
import os
import sys
import warnings

import numpy as np
import pydicom
from PIL import Image

warnings.filterwarnings("ignore")

UNCOMPRESSED = {
    "1.2.840.10008.1.2",      # Implicit VR LE
    "1.2.840.10008.1.2.1",    # Explicit VR LE
    "1.2.840.10008.1.2.1.99",  # Deflated
    "1.2.840.10008.1.2.2",    # Explicit VR BE
}

DECODER_HINT = (
    "This file uses a compressed transfer syntax and no decoder is installed.\n"
    "  Fix with:  pip install pylibjpeg pylibjpeg-libjpeg pylibjpeg-openjpeg\n"
    "         or:  pip install python-gdcm"
)


def get_frames(ds):
    """Return a list of frame arrays, raising a clear error if undecodable."""
    try:
        arr = ds.pixel_array
    except Exception as e:
        ts = getattr(ds.file_meta, "TransferSyntaxUID", None)
        if ts is not None and str(ts) not in UNCOMPRESSED:
            raise RuntimeError(f"{DECODER_HINT}\n  (transfer syntax: {ts.name})") from e
        raise
    nframes = int(getattr(ds, "NumberOfFrames", 1) or 1)
    if nframes > 1:
        return [arr[i] for i in range(nframes)]
    return [arr]


def is_color(ds):
    return int(getattr(ds, "SamplesPerPixel", 1)) > 1


def render_gray(ds, arr, use_voi=False):
    """Grayscale pixel data -> display-oriented 16-bit array."""
    a = arr.astype(np.float32)

    if use_voi and ("WindowCenter" in ds or "VOILUTSequence" in ds):
        from pydicom.pixels import apply_voi_lut
        a = apply_voi_lut(arr, ds).astype(np.float32)
    else:
        a = a * float(getattr(ds, "RescaleSlope", 1) or 1) \
            + float(getattr(ds, "RescaleIntercept", 0) or 0)

    if getattr(ds, "PhotometricInterpretation", "") == "MONOCHROME1":
        a = a.max() - a

    a -= a.min()
    if a.max() > 0:
        a *= 65535.0 / a.max()
    return a.astype(np.uint16)


def render_color(ds, arr):
    """Color pixel data -> 8-bit RGB array (YBR converted if needed)."""
    pi = str(getattr(ds, "PhotometricInterpretation", "RGB"))
    if pi.startswith("YBR"):
        from pydicom.pixels import convert_color_space
        arr = convert_color_space(arr, pi, "RGB")
    if arr.dtype != np.uint8:
        a = arr.astype(np.float32)
        a -= a.min()
        if a.max() > 0:
            a *= 255.0 / a.max()
        arr = a.astype(np.uint8)
    return arr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("-o", "--outdir", default=".")
    ap.add_argument("--voi", action="store_true",
                    help="apply the DICOM window/VOI LUT instead of a full-range stretch")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)

    n_ok = n_meta = n_err = 0

    for f in a.files:
        base = os.path.basename(f)
        try:
            ds = pydicom.dcmread(f, force=True)
        except Exception as e:
            print(f"{base}: ERROR reading file - {e}", file=sys.stderr)
            n_err += 1
            continue

        view = str(getattr(ds, "SeriesDescription", "")).strip()
        view = "".join(c if c.isalnum() or c in "-_" else "_" for c in view).strip("_")
        stem = os.path.join(a.outdir, f"{base}_{view}" if view else base)

        # metadata always
        with open(stem + "_meta.txt", "w") as fh:
            fh.write(str(getattr(ds, "file_meta", "")) + "\n" + str(ds))

        # non-image objects (SR, dose report, presentation state, ...)
        if "PixelData" not in ds:
            print(f"{base}: no pixel data "
                  f"(Modality={getattr(ds,'Modality','?')}, "
                  f"{getattr(ds.SOPClassUID,'name','?') if 'SOPClassUID' in ds else '?'}) "
                  f"-> metadata only")
            n_meta += 1
            continue

        try:
            frames = get_frames(ds)
        except Exception as e:
            print(f"{base}: ERROR decoding pixels - {e}", file=sys.stderr)
            n_err += 1
            continue

        for i, fr in enumerate(frames):
            sfx = f"_f{i:03d}" if len(frames) > 1 else ""
            if is_color(ds):
                rgb = render_color(ds, fr)
                Image.fromarray(rgb).save(f"{stem}{sfx}_rgb.png")
                Image.fromarray(rgb).save(f"{stem}{sfx}_rgb.tif")
                gray = np.asarray(Image.fromarray(rgb).convert("L"))
                Image.fromarray(gray).save(f"{stem}{sfx}_8bit.png")
                shape, depth = rgb.shape[:2], "8-bit RGB"
            else:
                img = render_gray(ds, fr, a.voi)
                Image.fromarray(img).save(f"{stem}{sfx}_16bit.png")
                Image.fromarray(img).save(f"{stem}{sfx}_16bit.tif")
                Image.fromarray((img // 257).astype(np.uint8)).save(f"{stem}{sfx}_8bit.png")
                shape, depth = img.shape[:2], "16-bit"

        ps = getattr(ds, "ImagerPixelSpacing", None) or getattr(ds, "PixelSpacing", None)
        if ps:
            mm = f"{shape[1]*float(ps[1]):.0f}x{shape[0]*float(ps[0]):.0f} mm"
            pxs = f"{float(ps[0]):g}"
        else:
            mm, pxs = "?", "?"
        nf = f", {len(frames)} frames" if len(frames) > 1 else ""
        print(f"{base}: {shape[1]}x{shape[0]} px, {depth}{nf}, "
              f"{pxs} mm/px ({mm})  view='{getattr(ds,'SeriesDescription','')}'")
        n_ok += 1

    print(f"\n{n_ok} image file(s) exported, {n_meta} metadata-only, {n_err} error(s)")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
