# dicom_export

Export original pixel data from DICOM files to lossless viewable images, with a
full header dump alongside each one.

**Version:** 2026.08.14.1

## Install

```bash
pip install pydicom numpy pillow
pip install pylibjpeg pylibjpeg-libjpeg pylibjpeg-openjpeg   # decoder for compressed files
```

The decoder packages are required for JPEG-Lossless / JPEG-2000 transfer
syntaxes, which most modern CR/DX systems use. `python-gdcm` works as an
alternative. Without one, the script reports the problem and tells you what to
install rather than failing with a stack trace.

## Usage

```bash
python3 dicom_export.py *.dcm -o out/
python3 dicom_export.py *.dcm -o out/ --voi
```

| Option | Effect |
| --- | --- |
| `-o`, `--outdir` | Output directory (default: current) |
| `--voi` | Apply the DICOM window/VOI LUT instead of a full-range stretch |

By default the script stretches the full pixel range, which preserves everything
in the data. `--voi` reproduces what the acquisition console displayed — better
for clinical comparison, but it clips.

## Output

Per input file, named `<original>_<SeriesDescription>_<suffix>`:

| Suffix | Contents |
| --- | --- |
| `_16bit.png`, `_16bit.tif` | Grayscale, native resolution, 16-bit, lossless |
| `_rgb.png`, `_rgb.tif` | Color images (secondary captures, report pages) |
| `_8bit.png` | 8-bit fallback for tools that can't read 16-bit |
| `_meta.txt` | Full DICOM header dump |

Multi-frame objects get one image set per frame, suffixed `_f000`, `_f001`, ...

## What it handles

- Uncompressed and compressed (JPEG-Lossless, JPEG-2000) transfer syntaxes
- MONOCHROME1 inversion, so bone renders bright and air dark
- Grayscale at 8/12/16-bit and RGB or YBR color secondary captures
- Non-image objects — Structured Reports, radiation dose reports — which have no
  pixel data and produce a `_meta.txt` only
- Multi-frame images
- Rescale slope/intercept, and pixel spacing from either `ImagerPixelSpacing` or
  `PixelSpacing`

Each file is processed independently; one bad file doesn't stop the batch. The
exit code is non-zero if any file errored.

## Example

```
$ python3 dicom_export.py *.dcm -o out/
1.2.250...151.dcm: 1500x1974 px, 8-bit RGB, ? mm/px (?)  view='POSITIVE'
1.3.12...0321.dcm: 1366x1380 px, 16-bit, 0.148 mm/px (202x204 mm)  view='X070L Hand d.v./v.d.'
1.3.12...4106.dcm: no pixel data (Modality=SR, X-Ray Radiation Dose SR Storage) -> metadata only

8 image file(s) exported, 1 metadata-only, 0 error(s)
```

## Notes

Header dumps contain patient identifiers. Strip or restrict `_meta.txt` files
before sharing exports.
