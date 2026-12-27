#!/usr/bin/env bash
# Rip "Star Trek: The Next Generation - The Complete Series" (Blu-ray, 41 discs,
# 176 episodes) with bdrip's Docker image, into files named for Jellyfin:
#
#   Star Trek - The Next Generation (1987) [tmdbid-655]/Season 01/
#       Star Trek - The Next Generation - S01E04 - The Last Outpost.mkv
#
# Don't run this file as a program. Copy and paste from it into a bash terminal:
#   1. Paste SECTION 1 and SECTION 2, once per terminal window.
#   2. For each disc: insert it, wait for the drive to settle, paste its line.
#
# Build the Docker image first (see the main README.md). Allow about 1.4 TB for
# the whole series (roughly 8 GB per episode) without compression.

############ SECTION 1: SETTINGS (edit, then paste) ############

export BDRIP_OUTPUT="$HOME/Videos/TV"         # your Jellyfin "Shows" library folder
export BDRIP_DEVICE="/dev/sr0"                # the Blu-ray drive
export MAKEMKV_KEY="BETA"                     # BETA = fetch the free beta key, or your own key
export BDRIP_REPO="$HOME/bluray-ripper"       # where you cloned this repository

# Folder and file names. The [tmdbid-655] tag tells Jellyfin exactly which show it is.
export TNG_NAME="Star Trek - The Next Generation"
export TNG_FOLDER="$TNG_NAME (1987) [tmdbid-655]"

# Which site's episode numbers to use. Match your library's metadata source:
#   tmdb = Jellyfin's built-in source; the pilot is S01E01, the finale S07E25
#   tvdb = the pilot is S01E01-E02 (so season 1 shifts by one), the finale S07E25-E26
export TNG_NUMBERING="tmdb"

# Compress each episode to x265 after ripping?
#   no  = keep the full-quality rip (about 8 GB per episode)
#   yes = keep only a smaller x265 version; much slower, and the full-quality rip is deleted
export TNG_COMPRESS="no"

# Extra "bdrip rip" options for every disc, for example:
#   TNG_EXTRA=(--dry-run)          show the plan, rip nothing
#   TNG_EXTRA=(--sub-langs eng)    keep only English subtitles
#   TNG_EXTRA=(--overwrite)        redo a disc that was partly ripped
TNG_EXTRA=()

############ SECTION 2: HELPER (paste as is) ############

# rip_disc S<season> D<disc> E<first>[-E<last>] "Title of first episode" "Title of next" ...
# Several discs hold extended cuts or documentaries that "bdrip rip --all" would
# number as episodes. This scans the disc, picks titles by episode length in
# playlist order, and rips only if it finds exactly the expected number. Files are
# ripped into a hidden folder and moved into the library under their final names.
rip_disc() {
    local bdrip="$BDRIP_REPO/scripts/docker-bdrip.sh" usage='usage: rip_disc S01 D2 E04-E05 "Title" "Title"'
    if [[ ! "$1 $2 $3" =~ ^S([0-9]+)\ D([0-9]+)\ E([0-9]+)(-E([0-9]+))?$ ]]; then
        echo "$usage" >&2; return 2
    fi
    local season=$((10#${BASH_REMATCH[1]})) disc=$((10#${BASH_REMATCH[2]}))
    local first=$((10#${BASH_REMATCH[3]})) last=$((10#${BASH_REMATCH[5]:-${BASH_REMATCH[3]}}))
    local count=$((last - first + 1)) doubles=0
    shift 3
    if [[ $# -ne $count ]]; then
        echo "Expected $count episode title(s) but got $#. $usage" >&2; return 2
    fi
    local compress
    case "$TNG_COMPRESS" in
        yes) compress=(--compress --delete-source) ;;
        no)  compress=(--no-compress) ;;
        *)   echo "TNG_COMPRESS must be yes or no, not '$TNG_COMPRESS'." >&2; return 2 ;;
    esac
    case "$season-$disc" in 1-1|7-6) doubles=1 ;; esac

    # Work out the final file names.
    local options=" ${TNG_EXTRA[*]} " folder tag title ep=$first dests=()
    printf -v folder '%s/%s/Season %02d' "$BDRIP_OUTPUT" "$TNG_FOLDER" "$season"
    for title in "$@"; do
        printf -v tag 'S%02dE%02d' "$season" "$ep"
        if [[ "$TNG_NUMBERING" == tvdb ]]; then
            case "$tag" in
                S01E01) tag="S01E01-E02" ;;
                S01*)   printf -v tag 'S01E%02d' "$((ep + 1))" ;;
                S07E25) tag="S07E25-E26" ;;
            esac
        fi
        dests+=("$folder/$TNG_NAME - $tag - ${title//\//-}.mkv")
        if [[ -e "${dests[-1]}" && "$options" != *" --overwrite "* ]]; then
            echo "Already there: ${dests[-1]}" >&2
            echo "To rip this disc again, set TNG_EXTRA=(--overwrite)." >&2; return 1
        fi
        ep=$((ep + 1))
    done

    echo "== Season $season, disc $disc: looking for $count episode(s)"
    local json titles
    json="$("$bdrip" scan --json)" || { echo "Scan failed; nothing was ripped." >&2; return 1; }
    titles="$(printf '%s\n' "$json" | python3 -c '
import json, sys
count, doubles = int(sys.argv[1]), int(sys.argv[2])
text = sys.stdin.read()
disc = json.loads(text[("\n" + text).index("\n{"):])   # skip any start-up messages
dupes = {int(n) for n in disc["duplicates"]}
found = sorted((t for t in disc["titles"] if t["number"] not in dupes
                and (t["playlist"] or "").endswith(".mpls")), key=lambda t: t["playlist"])
def between(lo, hi):
    return [t for t in found if lo * 60 <= t["duration"] <= hi * 60]
long, normal = between(88, 96) if doubles else [], between(43, 48) if count > doubles else []
if len(long) != doubles or len(normal) != count - doubles:
    print(f"Expected {count} episode(s) but found {len(long) + len(normal)}. "
          "Is this the right disc? Nothing was ripped.\nTitles over 20 minutes:", file=sys.stderr)
    for t in disc["titles"]:
        if t["duration"] >= 1200:
            print("  #{} {} {:.1f} min".format(t["number"], t["playlist"], t["duration"] / 60), file=sys.stderr)
    sys.exit(1)
print(",".join(t["playlist"] for t in long + normal))
' "$count" "$doubles")" || return 1

    local playlists i
    IFS=, read -ra playlists <<< "$titles"
    for i in "${!dests[@]}"; do echo "   ${playlists[i]} -> ${dests[i]##*/}"; done

    # Rip under plain names, then move the finished files into the library.
    local stage="$BDRIP_OUTPUT/.tng-ripping" from kind status=0
    BDRIP_OUTPUT="$stage" "$bdrip" rip --tv --name disc --season "$season" --first-episode "$first" \
        --titles "$titles" --overwrite "${compress[@]}" "${TNG_EXTRA[@]}" || status=$?
    if [[ "$options" == *" --dry-run "* ]]; then return "$status"; fi
    mkdir -p "$folder" || return 1
    for i in "${!dests[@]}"; do
        printf -v from '%s/disc/Season %02d/disc - S%02dE%02d' "$stage" "$season" "$season" "$((first + i))"
        for kind in "" " - x265"; do
            if [[ -e "$from$kind.mkv" ]]; then
                mv -f "$from$kind.mkv" "${dests[i]%.mkv}$kind.mkv" || status=1
            fi
        done
        if [[ -e "${dests[i]}" ]]; then
            echo "In library: ${dests[i]}"
        else
            echo "MISSING:    ${dests[i]}" >&2; status=1
        fi
        if [[ -e "$from.unverified.mkv" ]]; then echo "Failed its check, kept as: $from.unverified.mkv" >&2; fi
    done
    find "$stage" -type d -empty -delete 2>/dev/null
    return "$status"
}

# If this file is sourced or run, stop here so the 41 rips don't start in a row.
if [[ -n "${BASH_SOURCE[0]}" ]]; then
    echo "Settings and helper only. Paste one disc line at a time from ${BASH_SOURCE[0]}"
    return 0 2>/dev/null || exit 0
fi

############ SECTION 3: DISCS (one line per disc) ############
# Titles become part of the file names, so edit them here if you like. Episode
# numbers are the "tmdb" ones; "tvdb" is adjusted automatically.

##### SEASON 1 #####

# Season 1, Disc 1 (first title is double length)
rip_disc S01 D1 E01-E03 "Encounter at Farpoint" "The Naked Now" "Code of Honor"

# Season 1, Disc 2
rip_disc S01 D2 E04-E08 "The Last Outpost" "Where No One Has Gone Before" "Lonely Among Us" "Justice" "The Battle"

# Season 1, Disc 3
rip_disc S01 D3 E09-E13 "Hide and Q" "Haven" "The Big Goodbye" "Datalore" "Angel One"

# Season 1, Disc 4
rip_disc S01 D4 E14-E18 "11001001" "Too Short a Season" "When the Bough Breaks" "Home Soil" "Coming of Age"

# Season 1, Disc 5
rip_disc S01 D5 E19-E23 "Heart of Glory" "The Arsenal of Freedom" "Symbiosis" "Skin of Evil" "We'll Always Have Paris"

# Season 1, Disc 6
rip_disc S01 D6 E24-E25 "Conspiracy" "The Neutral Zone"

##### SEASON 2 #####

# Season 2, Disc 1
rip_disc S02 D1 E01-E05 "The Child" "Where Silence Has Lease" "Elementary, Dear Data" "The Outrageous Okona" "Loud as a Whisper"

# Season 2, Disc 2
rip_disc S02 D2 E06-E09 "The Schizoid Man" "Unnatural Selection" "A Matter of Honor" "The Measure of a Man"

# Season 2, Disc 3
rip_disc S02 D3 E10-E14 "The Dauphin" "Contagion" "The Royale" "Time Squared" "The Icarus Factor"

# Season 2, Disc 4
rip_disc S02 D4 E15-E19 "Pen Pals" "Q Who" "Samaritan Snare" "Up the Long Ladder" "Manhunt"

# Season 2, Disc 5
rip_disc S02 D5 E20-E22 "The Emissary" "Peak Performance" "Shades of Gray"

##### SEASON 3 #####

# Season 3, Disc 1
rip_disc S03 D1 E01-E05 "Evolution" "The Ensigns of Command" "The Survivors" "Who Watches the Watchers" "The Bonding"

# Season 3, Disc 2
rip_disc S03 D2 E06-E10 "Booby Trap" "The Enemy" "The Price" "The Vengeance Factor" "The Defector"

# Season 3, Disc 3
rip_disc S03 D3 E11-E15 "The Hunted" "The High Ground" "Deja Q" "A Matter of Perspective" "Yesterday's Enterprise"

# Season 3, Disc 4
rip_disc S03 D4 E16-E19 "The Offspring" "Sins of the Father" "Allegiance" "Captain's Holiday"

# Season 3, Disc 5
rip_disc S03 D5 E20-E24 "Tin Man" "Hollow Pursuits" "The Most Toys" "Sarek" "Menage a Troi"

# Season 3, Disc 6
rip_disc S03 D6 E25-E26 "Transfigurations" "The Best of Both Worlds, Part I"

##### SEASON 4 #####

# Season 4, Disc 1
rip_disc S04 D1 E01-E05 "The Best of Both Worlds, Part II" "Family" "Brothers" "Suddenly Human" "Remember Me"

# Season 4, Disc 2
rip_disc S04 D2 E06-E10 "Legacy" "Reunion" "Future Imperfect" "Final Mission" "The Loss"

# Season 4, Disc 3
rip_disc S04 D3 E11-E15 "Data's Day" "The Wounded" "Devil's Due" "Clues" "First Contact"

# Season 4, Disc 4
rip_disc S04 D4 E16-E20 "Galaxy's Child" "Night Terrors" "Identity Crisis" "The Nth Degree" "Qpid"

# Season 4, Disc 5
rip_disc S04 D5 E21-E24 "The Drumhead" "Half a Life" "The Host" "The Mind's Eye"

# Season 4, Disc 6
rip_disc S04 D6 E25-E26 "In Theory" "Redemption, Part I"

##### SEASON 5 #####

# Season 5, Disc 1
rip_disc S05 D1 E01-E05 "Redemption, Part II" "Darmok" "Ensign Ro" "Silicon Avatar" "Disaster"

# Season 5, Disc 2
rip_disc S05 D2 E06-E10 "The Game" "Unification I" "Unification II" "A Matter of Time" "New Ground"

# Season 5, Disc 3
rip_disc S05 D3 E11-E15 "Hero Worship" "Violations" "The Masterpiece Society" "Conundrum" "Power Play"

# Season 5, Disc 4
rip_disc S05 D4 E16-E20 "Ethics" "The Outcast" "Cause and Effect" "The First Duty" "Cost of Living"

# Season 5, Disc 5
rip_disc S05 D5 E21-E24 "The Perfect Mate" "Imaginary Friend" "I, Borg" "The Next Phase"

# Season 5, Disc 6
rip_disc S05 D6 E25-E26 "The Inner Light" "Time's Arrow, Part I"

##### SEASON 6 #####

# Season 6, Disc 1
rip_disc S06 D1 E01-E05 "Time's Arrow, Part II" "Realm of Fear" "Man of the People" "Relics" "Schisms"

# Season 6, Disc 2
rip_disc S06 D2 E06-E09 "True Q" "Rascals" "A Fistful of Datas" "The Quality of Life"

# Season 6, Disc 3
rip_disc S06 D3 E10-E14 "Chain of Command, Part I" "Chain of Command, Part II" "Ship in a Bottle" "Aquiel" "Face of the Enemy"

# Season 6, Disc 4
rip_disc S06 D4 E15-E19 "Tapestry" "Birthright, Part I" "Birthright, Part II" "Starship Mine" "Lessons"

# Season 6, Disc 5
rip_disc S06 D5 E20-E24 "The Chase" "Frame of Mind" "Suspicions" "Rightful Heir" "Second Chances"

# Season 6, Disc 6
rip_disc S06 D6 E25-E26 "Timescape" "Descent, Part I"

##### SEASON 7 #####

# Season 7, Disc 1
rip_disc S07 D1 E01-E05 "Descent, Part II" "Liaisons" "Interface" "Gambit, Part I" "Gambit, Part II"

# Season 7, Disc 2
rip_disc S07 D2 E06-E09 "Phantasms" "Dark Page" "Attached" "Force of Nature"

# Season 7, Disc 3
rip_disc S07 D3 E10-E14 "Inheritance" "Parallels" "The Pegasus" "Homeward" "Sub Rosa"

# Season 7, Disc 4
rip_disc S07 D4 E15-E19 "Lower Decks" "Thine Own Self" "Masks" "Eye of the Beholder" "Genesis"

# Season 7, Disc 5
rip_disc S07 D5 E20-E24 "Journey's End" "Firstborn" "Bloodlines" "Emergence" "Preemptive Strike"

# Season 7, Disc 6 (one double-length title)
rip_disc S07 D6 E25 "All Good Things"
