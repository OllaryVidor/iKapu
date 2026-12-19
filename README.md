# iKapu

**Copy photos and videos from your iPhone to your Windows PC, over a USB cable.**

iKapu saves your photos and videos in formats Windows can open, and checks every file after copying it.

<a href="https://github.com/OllaryVidor/iKapu/releases/latest"><img src="docs/download.svg" alt="Download for Windows" width="260" height="48"></a>&nbsp;&nbsp;<a href="https://revolut.me/vidor_o?note=iKapu"><img src="docs/support.svg" alt="Support iKapu" width="180" height="48"></a>

**Completely free, with every feature included:**

- no subscription and nothing to buy
- no limit on the number or size of files
- no trial period, no locked features, no ads
- no account needed

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img src="docs/screenshot.png" alt="iKapu main window" width="480">
</picture>

## Why not just use File Explorer?

Copying from an iPhone in File Explorer can stop halfway or leave you with damaged files. iKapu avoids this:

| Problem | What iKapu does |
|---|---|
| A file arrives incomplete or damaged | Checks every file after copying, and tries again if something is wrong |
| Photos (HEIC) or videos (HEVC) don't open on Windows | Converts them to JPG and MP4 |
| You copy the same files again and again | Remembers what was already transferred |

## Getting started

You need:

- Windows 10 or 11 (64-bit)
- a USB cable
- Apple's free **Apple Devices** app (or iTunes), which lets Windows talk to the iPhone. If it is missing or not running, iKapu shows an **Install** or **Open** button.

Then:

1. [Download](https://github.com/OllaryVidor/iKapu/releases/latest) the file ending in `-setup.exe`, open it, and click **Install**.
2. Connect the iPhone, unlock it, and tap **Trust** if it asks.
3. Click **Start Transfer** to copy everything new, or **Choose** to pick photos and videos yourself.

> **Windows shows a blue warning?** That is because iKapu is not digitally signed yet. Click **More info**, then **Run anyway**.

**Prefer not to install?** Download the ZIP instead, extract all of it, and start `iKapu.exe` from the extracted folder. Keep it in that folder, because it doesn't work without the files next to it.

## Choosing photos and videos

Click **Choose** to see what is on the iPhone. Click or drag to select, and use the icon in the corner of a picture to open it in full size. There you can play videos and Live Photos, and click **ⓘ** to see the date, camera, resolution and size.

## Settings

| Setting | What you get |
|---|---|
| **Windows-friendly format** | Photos as JPG and videos as MP4, so they open on any PC. |
| **Keep original files** | Also the untouched iPhone files, in a folder called `Originals`. |
| **Original format only** | Only the untouched iPhone files, without conversion. |
| **Sort by year and month** | Files go into folders like `2026\12`. Turn it off to save everything into one folder. |

**Not sure? Leave everything as it is.** You get files that open on Windows, and the originals too.

Existing files are never overwritten. If a name is already taken, the new file gets a number.

Click the moon or sun icon in the top right corner to switch between light and dark mode.

## Good to know

### Why doesn't iKapu see my iPhone?

1. Open **Apple Devices** or **iTunes** and leave it open. If it asks you to sign in, you can try closing that window first.
2. Unplug the iPhone, connect it again, unlock it, and tap **Trust** if it asks.

File Explorer may show the iPhone even when Apple's app is not running, but iKapu needs the app.

### Why do I see fewer photos than on my iPhone?

Probably because some of them are only in iCloud. iKapu copies what is **stored on the iPhone itself**.

To copy the rest too, download them to the iPhone first:

1. On the iPhone, open **Settings → your name → iCloud → Photos**.
2. Choose **Download and Keep Originals**.
3. Wait until the download finishes, then connect the cable again.

### Why do I see a photo I already deleted?

Deleted photos stay on the iPhone for about 30 days, in the **Recently Deleted** album. If you don't want to copy them, use **Choose** and leave them out.

### What does "new" mean?

Anything iKapu has not yet copied from that iPhone, even if you change the destination folder. Files you copied with another program count as new.

To copy something again, select it with **Choose**.

### What happens if the transfer is interrupted?

Nothing is lost. If the cable is disconnected, iKapu waits, and continues by itself when you connect the iPhone again.

If you stopped it or closed iKapu, click **Start Transfer** again. It continues with the remaining files.

### Why does a video take so long?

Converting a video takes much longer than copying it, especially 4K HDR at 60 fps: one minute of video can take several minutes. If you are in a hurry, turn on **Original format only**.

### Does converting reduce the quality?

Very slightly, and you normally won't notice it. HDR photos and videos lose some of their extra brightness, so iKapu always keeps their originals too.

### Are Live Photos supported?

Yes. The photo and its video are saved next to each other with the same name.

### Does it change anything on my iPhone?

No. iKapu only reads from it. It never deletes or modifies your photos.

### Where do my files go?

Only to the folder you choose on your PC. iKapu never uploads your files or any personal data. It only goes online to look for a newer version of itself.

### How do I update iKapu?

When a new version is available, iKapu tells you when you start it. Click **Update** and it does the rest, or **Later** to skip it for now.

If that doesn't work, update by hand:

1. Close iKapu.
2. [Download](https://github.com/OllaryVidor/iKapu/releases/latest) the new `-setup.exe` and open it. It replaces the old version.

If you use the ZIP version, extract the new ZIP over the old folder instead, and replace the files when Windows asks.

Your settings and the list of transferred files are kept.

## Feedback

Found a problem or have an idea? Click **Feedback** at the bottom of the iKapu window, or [write here](https://github.com/OllaryVidor/iKapu/issues/new). A free GitHub account is needed.

## Support iKapu

iKapu is free, with every feature included. If it saved you some time, you can [leave a tip through Revolut](https://revolut.me/vidor_o?note=iKapu). It's completely optional.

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

## License

iKapu is free software under the [GNU General Public License v3.0](LICENSE). You may use, share and change it. If you share a changed version, it must be under the same license, with its source code.

The licenses of the components it uses are in `THIRD_PARTY_LICENSES.txt`, next to `iKapu.exe`.

iKapu is not affiliated with Apple. iPhone, iCloud and Live Photos are trademarks of Apple Inc.
