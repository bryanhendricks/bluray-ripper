# Test fixtures

These files are captured tool outputs used by the parser tests.

The initial set was written from the documented output formats of
`bd_info`, `bd_list_titles -a -v` (libbluray), ffmpeg's `bluray:` protocol
errors and `makemkvcon -r`. It was **not** captured from a real drive. Replace
or supplement them with real captures as discs are tested:

```sh
bdrip scan --dump-raw ./capture
```

That command writes `bd_info.txt`, `bd_list_titles.txt` and `makemkv_info.txt`.
Volume names are fine to keep. Remove anything you consider private before
committing.

| File | Scenario |
|---|---|
| `bd_list_titles_movie.txt` | main feature + duplicate playlist + extras |
| `bd_list_titles_decoys.txt` | 8 same-length playlists from the same clips in different orders |
| `bd_list_titles_tv.txt` | 4 episodes + "play all" playlist |
| `bd_info_ok.txt` / `bd_info_aacs_fail.txt` / `bd_info_no_libaacs.txt` | AACS status variants |
| `ffmpeg_stderr_*.txt` | ffmpeg failure classification |
| `makemkv_info_movie.txt` / `makemkv_info_expired.txt` / `makemkv_probe_ok.txt` | `makemkvcon -r info` |
| `makemkv_rip_ok.txt` / `makemkv_rip_readerror.txt` | `makemkvcon -r --progress=-same mkv` |
