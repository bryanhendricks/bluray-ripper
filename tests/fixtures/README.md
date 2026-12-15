# Test fixtures

Tool outputs used by the parser tests.

## Real captures

Captured from a real drive with libbluray 1.4.1 on Ubuntu under WSL2. The disc
was *Iron Man* (2008) disc 1, and the machine had no `KEYDB.cfg`.

| File | Command |
|---|---|
| `real_ironman_bd_info.txt` | `bd_info /dev/sr0` (stdout, then stderr) |
| `real_ironman_bd_list_titles_all.txt` | `bd_list_titles -a -l -s 0 /dev/sr0` |
| `real_ironman_bd_list_titles_nolang.txt` | `bd_list_titles /dev/sr0` with libbluray's stderr log removed |
| `real_ironman_makemkv_info.txt` | `makemkvcon -r --minlength=0 info dev:/dev/sr0` (MakeMKV 2.0.0, first run) |
| `real_ironman_makemkv_mkv.txt` | `makemkvcon -r --progress=-same --minlength=0 mkv dev:/dev/sr0 36 <dir>` |

What these captures showed:

- `bd_list_titles` has no verbose mode and prints no clip ids. It does print
  `Main title: N`, and with `-l` it adds `AUD:` / `PG :` language lines.
- `bd_info` gives the AACS failure reason on an indented line under
  `AACS handled : no`. The libaacs error code appears only in libbluray's log on
  stderr (`aacs_open() failed: -2!`).
- With `-a`, the disc lists a 2:16:43 playlist made of 408 short clips (a menu
  loop) that is longer than the film. libbluray's default listing filters it out.
- MakeMKV's first Blu-ray access prints `MSG:5053` (an offer to start the
  30-day evaluation, which robot mode accepts) and `MSG:5050` (days remaining).
  Neither one is an error.
- With `--minlength=0`, MakeMKV lists 103 titles: the playlists plus every
  `.m2ts` clip on its own. It reports which clips make up each playlist (TINFO
  attribute 26), and for every subtitle track it adds a "(forced only)" copy
  (SINFO attribute 22 = 6144). MakeMKV decides while ripping which copies to
  keep: a short extra kept none of 4, and the full film kept 3 of 8.
- While ripping, MakeMKV's progress counter runs twice: once for a re-scan of
  the disc, then for saving the file.

## Synthetic fixtures

Each one follows the real format above.

| File | Scenario |
|---|---|
| `bd_list_titles_movie.txt` | main feature + extras |
| `bd_list_titles_decoys.txt` | 8 same-length playlists |
| `bd_list_titles_tv.txt` | 4 episodes + a "play all" playlist |
| `bd_info_ok.txt` / `bd_info_aacs_fail.txt` / `bd_info_no_libaacs.txt` / `bd_info_udf_fail.txt` | AACS and filesystem status variants |
| `ffmpeg_stderr_*.txt` | ffmpeg failure classification (wording taken from ffmpeg's source, not captured) |
| `makemkv_*.txt` | `makemkvcon -r` output (written before the real capture above; the expiry message codes are guesses) |
| `makemkv_forum_beta_key.html` | MakeMKV forum post with the beta key (the key is fake) |

## Adding captures

```sh
bdrip scan --dump-raw ./capture
```

This writes `bd_info.txt`, `bd_list_titles.txt`, `bd_list_titles_all.txt` and,
if MakeMKV is installed, `makemkv_info.txt`.
