# Disc scripts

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
