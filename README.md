# Photo Dupe Finder

Finds duplicate photos and lets you pick which copies to send to the Recycle Bin.

Reads: JPEG, PNG, GIF, BMP, TIFF, WEBP, AVIF, HEIC/HEIF, and camera RAW (CR2, CR3, NEF, ARW, DNG, ORF, RW2, RAF, PEF, SRW).

A writeup can be found on my website [RussTeicheira.Net | Photo Dupe Finder](https://russteicheira.net/photo-dupe-finder/).

[![CodeQL](https://github.com/rteicheira/photodupefinder/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/rteicheira/photodupefinder/actions/workflows/github-code-scanning/codeql)

## Download (easiest)

1. From the [Releases page](https://github.com/rteicheira/photodupefinder/releases), download `PhotoDupeFinder-v<version>-windows-x64.zip` (Windows 10/11, 64-bit). Python is not needed.
2. Unzip it anywhere, for example into `Documents`. Keep the files together: the app needs its `_internal` folder.
3. Double-click `PhotoDupeFinder.exe`. Right-click it and choose *Pin to Start* or *Send to > Desktop (create shortcut)* if you like.

> **"Windows protected your PC":** the app isn't signed with a paid code-signing certificate, so Windows SmartScreen warns the first time you run it. Click **More info**, then **Run anyway**. You only need to do this once.

## Run from source instead

1. Double-click `Setup.bat`. If Python isn't installed it offers to install it (then run `Setup.bat` a second time). It puts everything in a `.venv` folder here.
2. Double-click `Photo Dupe Finder.bat` to start the app.

> **Python version:** Python 3.12 is recommended. Setup accepts any Python from 3.10 up, but the HEIC and RAW image libraries can take a while to support a brand-new Python release. If setup fails at "Installing libraries", install Python 3.12 from [python.org](https://www.python.org/downloads/), delete the `.venv` folder, and run `Setup.bat` again.

## Using it

- Add one or more folders and click Find duplicates.
- Each group shows every copy side by side with size, resolution, format, date and folder.
- The best copy (most pixels, then biggest file) is marked KEEP; the rest DELETE.
  *Exception: when a group has both a GIF and a WEBP, the WEBP is kept, whatever its size or dimensions. Click a picture or its Keep/Delete button to change that. Double-click to open it.*
- "Move marked to Recycle Bin" sends files to the Recycle Bin, so they can be restored. It refuses if every copy in a group is marked.
- **Removable media and network drives have no Recycle Bin.** Files deleted from a USB stick, SD card or network drive are deleted permanently. The app warns you before doing this, and you can say No. (Some NAS boxes have their own recycle bin for network shares if it's turned on in the NAS settings.)

## Before you scan

- **Don't add the same folder twice by different paths**, such as a mapped drive (`Q:\Photos`) and its network path (`\\NAS\Photos`), or a folder and a shortcut or link to it. Each photo would then look like a byte-identical duplicate of itself, and deleting the "extra copy" deletes the only one.
- **OneDrive (and similar sync folders):** if files are kept "online-only", scanning reads every photo, which makes OneDrive download the whole folder. That can take a long time and use a lot of disk space. Scan a folder whose files are already on this PC, or set it to "Always keep on this device" first.

## Match settings

- Auto-mark duplicates at least N% alike (default 94): pictures this alike are treated as the same picture; the best copy is kept and the rest marked. 94% catches resized, re-saved and converted copies. Byte-identical files are always duplicates. Lower numbers also catch edits, but may group different shots from the same burst.
- Flag pictures at least N% alike for review (default 80): see below. Only pictures between the two numbers end up in review.

## Review groups (yellow in the list)

Pictures that are at least as alike as the review percentage (80% by default, you can set 1 to 100), but not close enough to be sure duplicates, are grouped for review. Each different picture (A, B, ...) is kept by default; only extra copies of the same picture are marked. Untick "Flag pictures at least... % alike for review" to turn this off.

Fingerprints are cached in `%LOCALAPPDATA%\PhotoDupeFinder`, so re-scanning the same folders is fast. Delete that folder to clear the cache.

![Photo Dupe Finder](assets/photoDupeFinder.png)
