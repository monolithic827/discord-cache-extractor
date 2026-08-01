# discord-cache-extractor

Discord (like anything built on Chromium) stores its cache as files with no
extensions - `f_00000d`, `f_0006b7`, and a thousand more - so nothing will open
them. This tool identifies each file by its **content** and writes out a copy
with the right extension, sorted into folders.

```
$ discord-cache-extractor ~/.config/discord/Cache/Cache_Data

extensions
    528  .png
    257  .webm
     92  .webp
     58  .js.br
     46  .jpg
     ...

folders
    689  images/
    269  video/
     90  code/
     23  fonts/
     20  audio/
     18  other/

skipped
      5  cache metadata

1109 files -> /home/you/.config/discord/Cache/Cache_Data_extracted
```

The cache itself is left untouched: results go to a new directory next to it.

## Usage

```
discord-cache-extractor CACHE_DIR [-o PATH] [--in-place] [-n] [--flat] [--decompress]
```

| Option | Effect |
| --- | --- |
| `-o`, `--output PATH` | Write somewhere other than `CACHE_DIR_extracted`. |
| `--in-place` | Rename inside the cache directory instead of copying. **This makes the cache unusable** - the browser will rebuild it on next launch. |
| `-n`, `--dry-run` | Print the statistics without writing anything. |
| `--flat` | One directory, no `images/`, `video/`, ... subfolders. |
| `--decompress` | Expand gzip and brotli bodies, so a file detected as `js.br` is written as plain `.js`. |

Run it with [uv](https://docs.astral.sh/uv/), no install step needed:

```sh
uv run discord-cache-extractor CACHE_DIR
```

Where the cache lives:

- Windows - `%AppData%\discord\Cache\Cache_Data`
- macOS - `~/Library/Application Support/discord/Cache/Cache_Data`
- Linux - `~/.config/discord/Cache/Cache_Data`

## Notes

- **Types come from magic bytes, never from names.** A file is a PNG because it
  starts with `\x89PNG`, not because of anything Discord recorded.
- **Compressed responses are named after what is inside them.** Cached HTTP
  bodies are often gzip- or brotli-encoded, so a JavaScript bundle is reported as
  `js.br`. Pass `--decompress` to get a plain `.js` you can actually read.
  Brotli has no magic number, so it is only believed when the decompressed
  payload is itself recognisable - high-entropy junk stays unidentified.
- **`index` and `data_0`-`data_3` are skipped.** They are Chromium's block-file
  database rather than cached responses, and renaming them corrupts the cache.
- **Some files cannot be identified.** Encrypted and partial range-request chunks
  have no recoverable format. These keep their original name under `other/`:
  an invented suffix would claim more than the tool actually knows.

## Development

```sh
uv run pytest
```
