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

# How to match the titles on a disc to episodes:
#   auto = sort them out by length and file number; only ask you if that doesn't work
#   ask  = always show the list and let you confirm or change each one
export TNG_PICK="auto"

# Extra "bdrip rip" options for every disc, for example:
#   TNG_EXTRA=(--dry-run)          show the plan, rip nothing
#   TNG_EXTRA=(--sub-langs eng)    keep only English subtitles
#   TNG_EXTRA=(--overwrite)        redo a disc that was partly ripped
TNG_EXTRA=()

############ SECTION 2: HELPER (paste as is) ############

# rip_disc S<season> D<disc> E<first>[-E<last>] "Title of first episode" "Title of next" ...
# Discs also hold extended cuts, documentaries and "play all" titles that join several
# episodes. This scans the disc, drops those, and matches what's left to the episodes in
# file number order. If the count is wrong it lists the titles and asks you which is
# which. Files are ripped into a hidden folder and moved into the library under their
# final names.
rip_disc() {
    local bdrip="$BDRIP_REPO/scripts/docker-bdrip.sh" usage='usage: rip_disc S01 D2 E04-E05 "Title" "Title"'
    if [[ ! "$1 $2 $3" =~ ^S([0-9]+)\ D([0-9]+)\ E([0-9]+)(-E([0-9]+))?$ ]]; then
        echo "$usage" >&2; return 2
    fi
    local season=$((10#${BASH_REMATCH[1]})) disc=$((10#${BASH_REMATCH[2]}))
    local first=$((10#${BASH_REMATCH[3]})) last=$((10#${BASH_REMATCH[5]:-${BASH_REMATCH[3]}}))
    local count=$((last - first + 1))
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

    # Work out the final file names.
    local options=" ${TNG_EXTRA[*]} " folder tag title ep=$first dests=() labels=()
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
        labels+=("$tag $title")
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
key, mode, names = sys.argv[1], sys.argv[2], sys.argv[3:]
count, doubles = len(names), int(key in ("1-1", "7-6"))
# Published lengths in seconds (TheDiscDb, Memory Alpha), to double-check the order on these discs.
known = {"1-1": [5481, 2734, 2730], "2-2": [2729, 2714, 2728, 2734], "7-6": [5530]}.get(key)
text = sys.stdin.read()
disc = json.loads(text[("\n" + text).index("\n{"):])   # skip any start-up messages
dupes = {int(n): o for n, o in disc["duplicates"].items()}
titles = disc["titles"]
say = lambda *a: print(*a, file=sys.stderr, flush=True)
# Published episode lengths are 45:10 to 45:39. One bonus feature is about 47 minutes.
SHORTEST, LONGEST = 44 * 60 + 45, 46 * 60 + 15
def is_episode(t): return SHORTEST <= t["duration"] <= LONGEST
def is_double(t): return 88 * 60 <= t["duration"] <= 96 * 60
def hms(s): return "{}:{:02d}:{:02d}".format(int(s) // 3600, int(s) // 60 % 60, int(s) % 60)

# A "play all" title joins other titles: same clips, or a length equal to their sum.
episodes = [t for t in titles if is_episode(t) and t["number"] not in dupes]
sums = {0: {0}}
for t in episodes:
    for n in sorted(sums, reverse=True):
        sums.setdefault(n + 1, set()).update(x + t["duration"] for x in sums[n])
def is_play_all(t):
    parts = [set(e["clips"]) for e in titles if e["clips"] and e["duration"] >= 600 and e["duration"] < t["duration"] and set(e["clips"]) <= set(t["clips"])]
    if len(parts) > 1 and set().union(*parts) == set(t["clips"]): return True
    return any(abs(x - t["duration"]) <= 5 for n in sums if n > 1 for x in sums[n])
play_all = {t["number"] for t in titles if is_play_all(t)}

usable = sorted((t for t in titles if (t["playlist"] or "").endswith(".mpls")
                 and t["number"] not in dupes and t["number"] not in play_all), key=lambda t: t["playlist"])
long = [t for t in usable if is_double(t)] if doubles else []
if known and doubles:   # a documentary can be this long too, so prefer the published length
    long = [t for t in long if abs(t["duration"] - known[0]) <= 3] or long
normal = [t for t in usable if is_episode(t)] if count > doubles else []
guess, problem = long + normal, ""
if len(long) != doubles or len(normal) != count - doubles:
    problem = "expected {} episode(s) but found {}".format(count, len(guess))
elif known and any(abs(t["duration"] - k) > 3 for t, k in zip(guess, known)):
    problem = "the lengths do not match the published ones for this disc"

def result(picks):
    for name, t in zip(names, picks):
        say("  {}  <-  {}".format(name, "skipped" if t is None else
            "#{} {} {}".format(t["number"], t["playlist"], hms(t["duration"]))))
    print(",".join("-" if t is None else t["playlist"] if (t["playlist"] or "").endswith(".mpls")
                   else str(t["number"]) for t in picks))
    sys.exit(0)

if not problem and mode != "ask":
    result(guess)

say("\nDisc label: {}".format(disc["name"] or disc["volume_id"] or "unknown"))
if problem: say("Could not sort this disc automatically: {}. Is it the right disc?".format(problem))
say("\n   #  File        Length   Size     Chapters  Audio/Subs  Clips         Notes")
shown = [t for t in titles if t["duration"] >= 600]
for t in shown:
    kinds = [s["kind"] for s in t["streams"] if not s["derived"]]
    note = ("copy of #{}".format(dupes[t["number"]]) if t["number"] in dupes else
            "several episodes joined together (play all)" if t["number"] in play_all else
            "double-length episode?" if doubles and is_double(t) else
            "episode?" if is_episode(t) else
            "longer than an episode: extended cut or bonus feature?" if LONGEST < t["duration"] < 70 * 60 else
            "too short for an episode: bonus feature?" if t["duration"] < SHORTEST else "")
    clips = ",".join(t["clips"])
    say(" {:>3}  {:<10}  {}  {:>4.1f} GB  {:>8}  {:>5}/{:<4}  {:<12}  {}".format(
        t["number"], t["playlist"] or "-", hms(t["duration"]), (t["size_bytes"] or 0) / 1e9, t["chapters"],
        kinds.count("audio"), kinds.count("subtitle"), clips if len(clips) <= 12 else clips[:9] + "...", note))
say("(titles under 10 minutes are not listed)\n")
say("File numbers usually go up in episode order. A normal episode is about 45:30.")
if known: say("Published lengths: " + ", ".join("{} {}".format(n, hms(k)) for n, k in zip(names, known)))
say("For each episode, type a # from the list. Enter = the suggestion in [ ], s = skip it, q = quit.\n")

try: tty = open("/dev/tty")
except OSError: say("No terminal to ask on. Nothing was ripped."); sys.exit(1)
by_number, picks = {t["number"]: t for t in titles}, []
fits = len(long) == doubles
for i, name in enumerate(names):
    pool = long if i < doubles else normal if fits or not doubles else []
    j = i if i < doubles else i - doubles
    default = pool[j] if j < len(pool) and pool[j] not in picks else None
    while True:
        print("{} [{}]: ".format(name, default["number"] if default else "s"), end="", file=sys.stderr, flush=True)
        line = tty.readline()
        answer = line.strip().lower().lstrip("#")
        if not line or answer == "q": say("Nothing was ripped."); sys.exit(1)
        if answer == "s" or (not answer and not default): picks.append(None); break
        t = default if not answer else by_number.get(int(answer)) if answer.isdigit() else None
        if t is None: say("  Please type a # from the list, s or q."); continue
        if t in picks: say("  #{} is already used for another episode.".format(t["number"])); continue
        picks.append(t); break
if not any(picks): say("Nothing was picked, so nothing was ripped."); sys.exit(1)
say("")
result(picks)
' "$season-$disc" "$TNG_PICK" "${labels[@]}")" || return 1

    # Leave out any episodes that were skipped in the picker.
    local picks keep=() i
    IFS=, read -ra picks <<< "$titles"
    titles=""
    for i in "${!dests[@]}"; do
        if [[ "${picks[i]}" != "-" ]]; then
            titles+="${titles:+,}${picks[i]}"
            keep+=("${dests[i]}")
        fi
    done
    dests=("${keep[@]}")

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
