#!/usr/bin/env bash
# Rip "Star Trek: The Next Generation - The Complete Series" (Blu-ray, 41 discs,
# 176 episodes) with bdrip's Docker image. Build the image first (see README.md).
#
# Don't run this file as a program. Copy and paste from it into a bash terminal:
#   1. Paste SECTION 1 and SECTION 2, once per terminal window.
#   2. For each disc: insert it, wait for the drive to settle, paste its line.
#
# Allow about 1.4 TB for the whole series (roughly 8 GB per episode).

############ SECTION 1: SETTINGS (edit, then paste) ############

export BDRIP_OUTPUT="$HOME/Videos/TV"         # where the show's folder goes
export BDRIP_DEVICE="/dev/sr0"                # the Blu-ray drive
export MAKEMKV_KEY="BETA"                     # BETA = fetch the free beta key, or your own key
export BDRIP_REPO="$HOME/bluray-ripper"       # where you cloned this repository
export TNG_NAME="Star Trek - The Next Generation"   # show name used for folders and files

# How the pilot is numbered. Match the metadata source your media server uses:
#   tmdb = "Encounter at Farpoint" is E01 and "The Naked Now" is E02
#   tvdb = the pilot is E01+E02, so the rest of season 1 is one number higher
export TNG_NUMBERING="tmdb"

# Extra "bdrip rip" options for every disc, for example:
#   TNG_EXTRA=(--dry-run)          show the plan, rip nothing
#   TNG_EXTRA=(--sub-langs eng)    keep only English subtitles
#   TNG_EXTRA=(--compress)         also make a smaller x265 copy (slow)
#   TNG_EXTRA=(--overwrite)        redo a disc that was partly ripped
TNG_EXTRA=()

############ SECTION 2: HELPER (paste as is) ############

# rip_disc S<season> D<disc> E<first>[-E<last>]
# Several discs hold extended cuts or documentaries that "bdrip rip --all" would
# number as episodes. This scans the disc, picks titles by episode length in
# playlist order, and rips only if it finds exactly the expected number.
rip_disc() {
    local bdrip="$BDRIP_REPO/scripts/docker-bdrip.sh"
    if [[ ! "$*" =~ ^S([0-9]+)\ D([0-9]+)\ E([0-9]+)(-E([0-9]+))?$ ]]; then
        echo "usage: rip_disc S01 D2 E04-E08" >&2; return 2
    fi
    local season=$((10#${BASH_REMATCH[1]})) disc=$((10#${BASH_REMATCH[2]}))
    local first=$((10#${BASH_REMATCH[3]})) last=$((10#${BASH_REMATCH[5]:-${BASH_REMATCH[3]}}))
    local count=$((last - first + 1)) doubles=0 json titles
    case "$season-$disc" in 1-1|7-6) doubles=1 ;; esac

    echo "== Season $season, disc $disc: looking for $count episode(s)"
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

    local rip=("$bdrip" rip --tv --name "$TNG_NAME" --season "$season")
    if [[ "$TNG_NUMBERING" == tvdb && "$season" == 1 ]]; then
        if [[ "$disc" == 1 ]]; then   # the pilot is E01, then carry on from E03
            "${rip[@]}" --first-episode 1 --titles "${titles%%,*}" --no-eject "${TNG_EXTRA[@]}" || return 1
            titles="${titles#*,}"
            first=2
        fi
        first=$((first + 1))
    fi
    "${rip[@]}" --first-episode "$first" --titles "$titles" "${TNG_EXTRA[@]}"
}

# If this file is sourced or run, stop here so the 41 rips don't start in a row.
if [[ -n "${BASH_SOURCE[0]}" ]]; then
    echo "Settings and helper only. Paste one disc line at a time from ${BASH_SOURCE[0]}"
    return 0 2>/dev/null || exit 0
fi

############ SECTION 3: DISCS (one line per disc) ############
# Episode numbers below are the "tmdb" ones; "tvdb" is adjusted automatically.

##### SEASON 1 #####

# Season 1, Disc 1: Encounter at Farpoint (double length); The Naked Now; Code of Honor
rip_disc S01 D1 E01-E03

# Season 1, Disc 2: The Last Outpost; Where No One Has Gone Before; Lonely Among Us; Justice; The Battle
rip_disc S01 D2 E04-E08

# Season 1, Disc 3: Hide and Q; Haven; The Big Goodbye; Datalore; Angel One
rip_disc S01 D3 E09-E13

# Season 1, Disc 4: 11001001; Too Short a Season; When the Bough Breaks; Home Soil; Coming of Age
rip_disc S01 D4 E14-E18

# Season 1, Disc 5: Heart of Glory; The Arsenal of Freedom; Symbiosis; Skin of Evil; We'll Always Have Paris
rip_disc S01 D5 E19-E23

# Season 1, Disc 6: Conspiracy; The Neutral Zone
rip_disc S01 D6 E24-E25

##### SEASON 2 #####

# Season 2, Disc 1: The Child; Where Silence Has Lease; Elementary, Dear Data; The Outrageous Okona; Loud as a Whisper
rip_disc S02 D1 E01-E05

# Season 2, Disc 2: The Schizoid Man; Unnatural Selection; A Matter of Honor; The Measure of a Man
rip_disc S02 D2 E06-E09

# Season 2, Disc 3: The Dauphin; Contagion; The Royale; Time Squared; The Icarus Factor
rip_disc S02 D3 E10-E14

# Season 2, Disc 4: Pen Pals; Q Who; Samaritan Snare; Up the Long Ladder; Manhunt
rip_disc S02 D4 E15-E19

# Season 2, Disc 5: The Emissary; Peak Performance; Shades of Gray
rip_disc S02 D5 E20-E22

##### SEASON 3 #####

# Season 3, Disc 1: Evolution; The Ensigns of Command; The Survivors; Who Watches the Watchers; The Bonding
rip_disc S03 D1 E01-E05

# Season 3, Disc 2: Booby Trap; The Enemy; The Price; The Vengeance Factor; The Defector
rip_disc S03 D2 E06-E10

# Season 3, Disc 3: The Hunted; The High Ground; Deja Q; A Matter of Perspective; Yesterday's Enterprise
rip_disc S03 D3 E11-E15

# Season 3, Disc 4: The Offspring; Sins of the Father; Allegiance; Captain's Holiday
rip_disc S03 D4 E16-E19

# Season 3, Disc 5: Tin Man; Hollow Pursuits; The Most Toys; Sarek; Menage a Troi
rip_disc S03 D5 E20-E24

# Season 3, Disc 6: Transfigurations; The Best of Both Worlds, Part I
rip_disc S03 D6 E25-E26

##### SEASON 4 #####

# Season 4, Disc 1: The Best of Both Worlds, Part II; Family; Brothers; Suddenly Human; Remember Me
rip_disc S04 D1 E01-E05

# Season 4, Disc 2: Legacy; Reunion; Future Imperfect; Final Mission; The Loss
rip_disc S04 D2 E06-E10

# Season 4, Disc 3: Data's Day; The Wounded; Devil's Due; Clues; First Contact
rip_disc S04 D3 E11-E15

# Season 4, Disc 4: Galaxy's Child; Night Terrors; Identity Crisis; The Nth Degree; Qpid
rip_disc S04 D4 E16-E20

# Season 4, Disc 5: The Drumhead; Half a Life; The Host; The Mind's Eye
rip_disc S04 D5 E21-E24

# Season 4, Disc 6: In Theory; Redemption, Part I
rip_disc S04 D6 E25-E26

##### SEASON 5 #####

# Season 5, Disc 1: Redemption, Part II; Darmok; Ensign Ro; Silicon Avatar; Disaster
rip_disc S05 D1 E01-E05

# Season 5, Disc 2: The Game; Unification I; Unification II; A Matter of Time; New Ground
rip_disc S05 D2 E06-E10

# Season 5, Disc 3: Hero Worship; Violations; The Masterpiece Society; Conundrum; Power Play
rip_disc S05 D3 E11-E15

# Season 5, Disc 4: Ethics; The Outcast; Cause and Effect; The First Duty; Cost of Living
rip_disc S05 D4 E16-E20

# Season 5, Disc 5: The Perfect Mate; Imaginary Friend; I, Borg; The Next Phase
rip_disc S05 D5 E21-E24

# Season 5, Disc 6: The Inner Light; Time's Arrow, Part I
rip_disc S05 D6 E25-E26

##### SEASON 6 #####

# Season 6, Disc 1: Time's Arrow, Part II; Realm of Fear; Man of the People; Relics; Schisms
rip_disc S06 D1 E01-E05

# Season 6, Disc 2: True Q; Rascals; A Fistful of Datas; The Quality of Life
rip_disc S06 D2 E06-E09

# Season 6, Disc 3: Chain of Command, Part I; Chain of Command, Part II; Ship in a Bottle; Aquiel; Face of the Enemy
rip_disc S06 D3 E10-E14

# Season 6, Disc 4: Tapestry; Birthright, Part I; Birthright, Part II; Starship Mine; Lessons
rip_disc S06 D4 E15-E19

# Season 6, Disc 5: The Chase; Frame of Mind; Suspicions; Rightful Heir; Second Chances
rip_disc S06 D5 E20-E24

# Season 6, Disc 6: Timescape; Descent, Part I
rip_disc S06 D6 E25-E26

##### SEASON 7 #####

# Season 7, Disc 1: Descent, Part II; Liaisons; Interface; Gambit, Part I; Gambit, Part II
rip_disc S07 D1 E01-E05

# Season 7, Disc 2: Phantasms; Dark Page; Attached; Force of Nature
rip_disc S07 D2 E06-E09

# Season 7, Disc 3: Inheritance; Parallels; The Pegasus; Homeward; Sub Rosa
rip_disc S07 D3 E10-E14

# Season 7, Disc 4: Lower Decks; Thine Own Self; Masks; Eye of the Beholder; Genesis
rip_disc S07 D4 E15-E19

# Season 7, Disc 5: Journey's End; Firstborn; Bloodlines; Emergence; Preemptive Strike
rip_disc S07 D5 E20-E24

# Season 7, Disc 6: All Good Things... (double length)
rip_disc S07 D6 E25
