# aerials-downloader

This little python snippet allows you to download all the new macOS Aerials screensavers and wallpapers, so they are available to shuffle.

You can also select Categories and Subcategories of video to download, and download them in parallel.

### warning, if you download all the video files in 4KSDR240FPS, it will take 65 GB of space.

This project uses [uv](https://docs.astral.sh/uv/) to manage Python and dependencies.

To use:

- Install uv (if you don't have it): `brew install uv` or `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Clone the repository
- Run the script:
  - **Tahoe (macOS 26) or newer:** `uv run app.py` (**no** sudo — uv sets up the environment on first run)
  - **Legacy macOS (Sonoma–Sequoia):** `uv sync` then `sudo .venv/bin/python app.py`

> On legacy macOS the aerials are written under `/Library`, so the script needs `sudo`. Because `sudo` resets your `PATH`, run the venv's Python directly (`sudo .venv/bin/python app.py`) rather than `sudo uv run`. Run `uv sync` once beforehand to create `.venv`.

Optional: to download more than one in parallel set the environment variable DOWNLOAD_THREADS.

For example to set to five:
- Tahoe:  `DOWNLOAD_THREADS=5 uv run app.py`
- Legacy: `sudo DOWNLOAD_THREADS=5 .venv/bin/python app.py`

Note: If you're choosing aerials manually, you can select multiple aerials with tab/shift+tab.

Note (Tahoe 26+): after the download finishes, close and reopen System Settings > Wallpaper (or Screen Saver) for the newly downloaded aerials to appear.

Note: TLS certificates are verified against your operating system's trust store (via [truststore](https://pypi.org/project/truststore/)), so downloads work behind corporate/VPN TLS-inspection proxies whose root CA is in your system keychain.

## Curate your shuffle

Open a local gallery to preview videos and save the IDs you want included:

```sh
uv run app.py --curate
```

The gallery starts with downloadable aerials selected. It shows Apple's preview
image for each aerial automatically and caches images locally after the first
load. Cached preview images are refreshed after seven days. Use search,
category, and selection-status filters to narrow the gallery. Click a preview
image or card details to toggle selection; the centered play button starts the
video. Cards show available categories, subcategories, IDs, and full-video
sizes. Sizes are looked up from Apple for selected aerials and as other cards
come into view; the selected count displays their combined size.
The 720p or 1080p video is used when available; otherwise the 4K video is used.
Video loading starts only after clicking play.
Your selection is saved under
`~/Library/Application Support/aerials-downloader/selection.json`.
After saving, the gallery copies the appropriate `--sync` command to your
clipboard and displays it so you can paste it into Terminal.

Apply or restore that selection whenever macOS changes its aerial files:

- **Tahoe (macOS 26+) or newer:** `uv run app.py --sync`
- **Legacy macOS:** `sudo .venv/bin/python app.py --sync`

Sync downloads selected videos into a private library, then installs APFS
clones in macOS's aerial folder: selected IDs get their own videos, and
unselected 4K IDs get clones of randomly chosen selected videos. This keeps
using the built-in shuffle while preventing unwanted videos from playing.
When the selection changes, sync reshuffles unselected IDs across the current
selection; when it does not, valid existing mappings are kept.
Before confirmation, sync reports the remaining download size (accounting for
complete and partial files already in the library) and shows a combined
progress bar for those downloads with its remaining time rounded to minutes
or hours and minutes.
Press Ctrl+C once to stop downloads; partial files are retained so the next
sync can resume them.
When unselected videos remain in the private library, sync offers to delete
them and reports the disk space that would be freed. Partial downloads for
unselected videos are included. Declining keeps them in the library.
If the downloads and shuffle mappings are already up to date and there are no
unselected library files to clean up, sync exits without asking for
confirmation.
Clones initially share disk blocks; macOS modifications can make them use more
space. macOS may still replace these files, so run sync again to restore the
selection and mappings. Sync asks before applying changes and separately before
deleting unselected library videos. Add `--yes` to `--sync` to skip prompts and
accept the cleanup.

## screenshot
![Alt text](/aerials-downloader.png?raw=true "aerials-downloader")


## contributors
- [shinz4u](https://github.com/shinz4u)
- [shawncl](https://github.com/shawncl)
- [ismael-marcos](https://github.com/ismael-marcos)
- [skywinder](https://github.com/skywinder)
- [CoreJa](https://github.com/CoreJa)
- [NightMAchinery](https://github.com/NightMachinery)
- [foxhatleo](https://github.com/foxhatleo)
