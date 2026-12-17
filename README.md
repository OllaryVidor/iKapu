# iKapu

**Copy photos and videos from your iPhone to your Windows PC, over a USB cable.**

iKapu saves your photos and videos in formats Windows can open, and checks every file after copying it.

[![Download for Windows](https://img.shields.io/badge/Download_for_Windows-007AFF?style=for-the-badge)](https://github.com/OllaryVidor/iKapu/releases/latest)

**Completely free, with every feature included:**

- no subscription and nothing to buy
- no limit on the number or size of files
- no trial period, no locked features, no ads
- no account needed

<img src="docs/screenshot.png" alt="iKapu main window" width="480">

## Why not just use File Explorer?

Copying from an iPhone in File Explorer can stop halfway or leave you with damaged files, and Windows may ask you to buy an extension to open the result. iKapu avoids this:

| Problem | What iKapu does |
|---|---|
| The iPhone converts files while they are being copied | Reads the original files directly |
| A file arrives incomplete or damaged | Checks the size and checksum of every file, and tries up to 3 times |
| HEIC photos and HEVC videos don't open on Windows | Can convert them to JPG and MP4 |
| You copy the same files again and again | Remembers what was already transferred |

Many iPhone transfer programs are paid, or stop after a certain number of files until you upgrade. iKapu has no paid version, so there is nothing to upgrade to.

## Getting started

You need:

- Windows 10 or 11 (64-bit)
- a USB cable
- Apple's free **Apple Devices** app (or iTunes), which lets Windows talk to the iPhone. If it is missing, iKapu shows an **Install** button.

Then:

1. [Download](https://github.com/OllaryVidor/iKapu/releases/latest) and extract the ZIP, then start `iKapu.exe`. Don't move it out of its folder.
2. Connect the iPhone, unlock it, and tap **Trust** if it asks.
3. Click **Start Transfer** to copy everything new, or **Choose** to pick photos and videos yourself.

Files are sorted into year and month folders, for example `Pictures\iPhone\2026\12`.

> iKapu is not digitally signed, so Windows may show an "unknown publisher" warning the first time you start it.

## Settings

| Setting | What you get |
|---|---|
| **Windows-friendly format** | HEIC photos become JPG and HEVC videos become MP4. Files that already open on Windows are copied unchanged. |
| **Keep original files** | You also get the untouched iPhone files, in an `Originals` folder inside the chosen folder. |
| **Original format only** | Only the untouched iPhone files, without conversion. |

Converting loses a very small amount of quality. For HDR photos and videos the difference can be visible, so iKapu always keeps their originals too.

## Good to know

### Why do I see fewer photos than on my iPhone?

**iKapu only sees what is physically stored on the iPhone.** With iCloud Photos turned on, many pictures may exist only in iCloud, and the iPhone just shows a small preview of them. Those can't be copied over a cable.

To get them too, download them to the iPhone first: **Settings → your name → iCloud → Photos → Download and Keep Originals**. Wait until the download finishes, then reconnect the cable.

iCloud photos that are already downloaded to the iPhone do appear in iKapu, with their original name and date.

### Why do I see a photo I already deleted?

Deleted photos stay on the iPhone for about 30 days, in the **Recently Deleted** album. Until then they are still on the device, so iKapu shows them. Use **Choose** if you don't want to copy them.

### What does "new" mean?

Anything iKapu has not yet copied from that iPhone. The list is kept on your PC, separately for each iPhone, so changing the destination folder doesn't copy everything again. Files you copied with another program count as new. To copy something again, select it with **Choose**.

### What happens if the transfer is interrupted?

Files that were already copied are kept, and unfinished ones are discarded. Start the transfer again and it continues with the remaining files.

### Are Live Photos supported?

Yes. The photo and its video are saved next to each other with the same name.

### Does it change anything on my iPhone?

No. iKapu only reads from it. It never deletes or modifies your photos.

### Where do my files go?

Only to the folder you choose on your PC. iKapu doesn't upload anything.

## Feedback

Found a problem or have an idea? [Open an issue](https://github.com/OllaryVidor/iKapu/issues). For problems, please include your iKapu version (top right corner of the window), your iPhone model and iOS version, and what happened.

## Running from source

Requires Python 3.12 on Windows.

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python run.py
```

`build.bat` creates the standalone program in `dist\iKapu`.

## Built with

[pymobiledevice3](https://github.com/doronz88/pymobiledevice3) ·
[CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) ·
[Pillow](https://github.com/python-pillow/Pillow) ·
[pillow-heif](https://github.com/bigcat88/pillow_heif) ·
[FFmpeg](https://ffmpeg.org)

iKapu is not affiliated with Apple. iPhone, iCloud and Live Photos are trademarks of Apple Inc.
