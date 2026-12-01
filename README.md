# Photo Dupe Finder

Finds duplicate and similar images.

Finds duplicate photos and lets you pick which copies to send to the Recycle Bin.

Reads: JPEG, PNG, GIF, BMP, TIFF, WEBP, AVIF, HEIC/HEIF, and camera RAW (CR2, CR3, NEF, ARW, DNG, ORF, RW2, RAF, PEF, SRW).

## First time

1. Double-click `Setup.bat`. If Python isn't installed it offers to install it (then run `Setup.bat` a second time). It puts everything in a `.venv` folder here.
2. Double-click `Photo Dupe Finder.bat` to start the app.

## Using it

- Add one or more folders and click Find duplicates.
- Each group shows every copy side by side with size, resolution, format, date and folder.
- The best copy (most pixels, then biggest file) is marked KEEP; the rest DELETE.
  *Exception: when a group has both a GIF and a WEBP, the WEBP is kept, whatever its size or dimensions. Click a picture or its Keep/Delete button to change that. Double-click to open it.*
- "Move marked to Recycle Bin" deletes nothing permanently. It refuses if every copy in a group is marked.

## Match settings

- Auto-mark duplicates at least N% alike (default 94): pictures this alike are treated as the same picture; the best copy is kept and the rest marked. 94% catches resized, re-saved and converted copies. Byte-identical files are always duplicates. Lower numbers also catch edits, but may group different shots from the same burst.
- Flag pictures at least N% alike for review (default 80): see below. Only pictures between the two numbers end up in review.

## Review groups (yellow in the list)

Pictures that are at least as alike as the review percentage (80% by default, you can set 1 to 100), but not close enough to be sure duplicates, are grouped for review. Each different picture (A, B, ...) is kept by default; only extra copies of the same picture are marked. Untick "Flag pictures at least... % alike for review" to turn this off.

Fingerprints are cached in `%LOCALAPPDATA%\PhotoDupeFinder`, so re-scanning the same folders is fast. Delete that folder to clear the cache.

![Photo Dupe Finder](assets/photoDupeFinder.png)
