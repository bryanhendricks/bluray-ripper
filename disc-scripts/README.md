# Disc scripts

## TL;DR

Ripping *Star Trek: The Next Generation*, from the `bluray-ripper` folder:

1. **Once:** build the Docker image: `docker build -f docker/Dockerfile -t bdrip .`
2. **Rip:** open [`star-trek-tng-complete-series.sh`](star-trek-tng-complete-series.sh).
   Edit section 1, then paste sections 1 and 2 into a terminal. For each disc, insert
   it and paste its line, for example:

   ```sh
   rip_disc S01 D2 E04-E08 "The Last Outpost" "Where No One Has Gone Before" "Lonely Among Us" "Justice" "The Battle"
   ```

3. **Compress:** in a second terminal, paste section 1 again, then run:

   ```sh
   bash disc-scripts/compress-tng.sh
   ```

   Keep ripping while it works. Run it again whenever there are new episodes, even if
   it's still going. Add `--status` to see the progress.
4. **Watch:** point a Jellyfin "Shows" library at your output folder (`~/Videos/TV`
   unless you changed it).

## What this folder is for

Ready-made rip commands for specific films, shows and box sets. bdrip can't know
which episode a disc title is, so each script here records that for one release:
which disc holds what, what each file should be called, and which titles on the
disc are really bonus material.

| Script | Release | Tested on real discs? |
|---|---|---|
| [`star-trek-tng-complete-series.sh`](star-trek-tng-complete-series.sh) | *Star Trek: The Next Generation – The Complete Series*, Blu-ray, 41 discs, 176 episodes | Not yet |

## Using a script

The scripts are for copying and pasting from, not for running. You need the
Docker image from the [main README](../README.md#quick-start-docker-on-ubuntu),
and `python3`, on a Linux PC.

1. Open the script, edit the settings in section 1 and paste them into a bash terminal.
2. Paste section 2, the helper. Do both once per terminal window.
3. For each disc, insert it and paste its line from section 3. The disc ejects when it's done.

Try `TNG_EXTRA=(--dry-run)` (or that script's equivalent) on the first disc. It
shows which title becomes which file and rips nothing. After the first real rip,
play a few files to check that the right episode is behind each name.

### Compressing

The TNG script only rips. [`compress-tng.sh`](compress-tng.sh) shrinks the episodes
to x265 afterwards, or in a second terminal while you rip more discs:

```sh
bash disc-scripts/compress-tng.sh             # everything that isn't compressed yet
bash disc-scripts/compress-tng.sh S03         # only season 3
bash disc-scripts/compress-tng.sh --status    # what's done, running and waiting
```

It handles several episodes at once, because one x265 encode can't use all the cores
of a big machine. `TNG_JOBS` sets how many, and `TNG_PRESET` the x265 preset.
You can start it more than once: the copies share that limit and never take the same
episode. Status files and logs are in the hidden `.tng-compress` folder in the
output folder. An original is replaced only after the new file has been checked.

### When a disc can't be sorted automatically

The helper drops bonus features, extended cuts and "play all" titles, then
matches the rest to the episodes in file number order. If it doesn't find the
expected number, it lists the disc's titles with their length, size, chapters,
tracks and clips, and asks which is which. Press Enter to take its suggestion,
type another number, `s` to skip an episode or `q` to stop. Set `TNG_PICK="ask"`
to get that list every time.

## File names

Names follow what [Jellyfin](https://jellyfin.org/docs/general/server/media/shows)
expects, so files can go straight into a library:

```
Shows:   Show Name (Year) [tmdbid-NNN]/Season 01/Show Name - S01E04 - Episode Title.mkv
         Show Name (Year) [tmdbid-NNN]/Season 01/Show Name - S01E01-E02 - Double Episode.mkv
Movies:  Movie Name (Year)/Movie Name (Year).mkv
```

- **`S01E04`** is what Jellyfin uses to identify an episode, so the number has to
  match its metadata source. The title after it is for people. Jellyfin shows
  the title from its metadata source instead.
- **`[tmdbid-NNN]`** is the number in the show's address on themoviedb.org. It
  stops Jellyfin from picking a similarly named show.
- **`S01E01-E02`** is for one file that the metadata source counts as two episodes.
- Movies already get this layout from `bdrip rip --name "Movie Name (Year)"`.

## Where the information comes from

| What | Source |
|---|---|
| Episodes on each disc | Listings by release: [Memory Alpha](https://memory-alpha.fandom.com/) for Star Trek, [Blu-ray.com](https://www.blu-ray.com/), reviews, or the box itself |
| Playlist (`.mpls`) numbers, lengths, long extras | [TheDiscDb](https://thediscdb.com/), or `bdrip scan` with the disc in the drive |
| Episode numbers, titles, show ID | [TMDB](https://www.themoviedb.org/), which Jellyfin uses by default, or [TheTVDB](https://thetvdb.com/) |
| Movie title and year | TMDB |

Things to check:

- **Totals.** The episodes per disc should add up to the season and to the box's advertised count.
- **Double-length episodes.** TMDB and TheTVDB often number these differently,
  which shifts every later episode in the season.
- **Long extras.** Extended cuts and documentaries can be as long as an episode,
  and `bdrip rip --all` would number them as episodes.
- **"Play all" titles.** These join several episodes, so their clips or total
  length match those episodes added together. They can look like a double episode.
- **Order.** Titles aren't always listed in episode order. Playlist numbers are a better guide, but not a guarantee.
- **Editions.** Another region or a re-release may have different discs.

### Star Trek: The Next Generation

- The disc contents come from web search excerpts of Memory Alpha, TheDiscDb,
  TrekCore, Home Theater Forum and High Def Digest, not from the discs. They add
  up to 176 episodes on 41 discs.
- The titles on season 6 disc 5 and season 7 discs 4 and 5 were worked out from
  the episode order and the number of episodes per disc. Check them against the box.
- Playlist order was confirmed as episode order on season 1 disc 1 and season 2
  disc 2 only. The script assumes the same for the rest.
- Season 1 disc 1 has two 91-minute titles. "Encounter at Farpoint" is 1:31:21.
  The other, about 1:31:04, is "The Naked Now" (0:45:34) and "Code of Honor"
  (0:45:30) joined together, going by the published lengths. The 23:46 title is
  the "Energized!" featurette.
- On at least one copy of season 1 disc 1, one audio track of "Encounter at
  Farpoint" runs to about 1:37:08, 6 minutes past the video. Older bdrip versions
  reject that file ("Output verification failed").
  [`repair-tng-s01d1.sh`](repair-tng-s01d1.sh) fixes such files without ripping
  again, and compresses any episode from that disc that isn't compressed yet.
- The published episode lengths found so far run from 45:10 to 45:39, so the helper
  only treats 44:45 to 46:15 as an episode. The closest extras are "Making It So"
  (season 2, up to 42:01) and "Lensing Star Trek" (season 7, about 47 minutes).
  "Journey's End" (season 7, about 45 minutes) is on disc 6, where the only
  episode is the 92:10 finale.
- TMDB counts "Encounter at Farpoint" and "All Good Things..." as one episode
  each, and TheTVDB counts each as two. `TNG_NUMBERING` picks between them.
- The file names for both settings were run through Jellyfin's own parser
  (`Jellyfin.Naming` 10.11.11), which read the right season and episode from all 176.

## Adding a script

Copy an existing script, then change the names, the expected episode lengths in
the helper, and the disc lines. Add it to the table above, and note where its
information came from and whether it has been tried on real discs. A film
usually needs only one line:

```sh
# Example Movie: the real film is 00800.mpls, the others are decoys
scripts/docker-bdrip.sh rip --name "Example Movie (2010)" --titles 00800.mpls
```
