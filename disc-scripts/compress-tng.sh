#!/usr/bin/env bash
# Compress every Star Trek: TNG episode in the library that isn't x265 yet, several
# at a time. Rip the discs first with star-trek-tng-complete-series.sh.
#
# Run it in a terminal where you pasted the settings from that script:
#   bash disc-scripts/compress-tng.sh              compress everything not done yet
#   bash disc-scripts/compress-tng.sh S01 S02E05   only files with one of these in their name
#   bash disc-scripts/compress-tng.sh --status     show what is done, running and waiting
#
# You can start it again while it is running, for example after ripping more discs.
# Each episode is only ever handled by one copy, and all copies share the TNG_JOBS limit.
# A running copy also looks for new episodes whenever it runs out of work.
# Ctrl+C stops the episodes that this copy started. They start over next time.
#
# Settings (environment variables):
#   TNG_JOBS     how many episodes to compress at once (default: 1 per 16 CPU threads)
#   TNG_PRESET   x265 preset: slow (default), medium or fast. Faster ones are a bit
#                bigger or a bit lower in quality.
#
# Its notes are in the hidden folder .tng-compress in the output folder: one status file
# and one log per episode. Each original is replaced only after its new file was checked.
set -uo pipefail

out="${BDRIP_OUTPUT:-$HOME/Videos/TV}"
name="${TNG_NAME:-Star Trek - The Next Generation}"
show="${TNG_FOLDER:-$name (1987) [tmdbid-655]}"
image="${BDRIP_IMAGE:-bdrip}"
preset="${TNG_PRESET:-slow}"
cpus="$(nproc)"
jobs="${TNG_JOBS:-$((cpus >= 32 ? cpus / 16 : 1))}"

show_status=no filters=()
for arg in "$@"; do
    case "$arg" in
        --status) show_status=yes ;;
        -*) echo "usage: bash $0 [--status] [S01 S02E05 ...]" >&2; exit 2 ;;
        *) filters+=("$arg") ;;
    esac
done
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] || { echo "TNG_JOBS must be a number, not '$jobs'" >&2; exit 2; }
[[ "$preset" =~ ^[a-z]+$ ]] || { echo "TNG_PRESET must be an x265 preset, not '$preset'" >&2; exit 2; }
for tool in docker flock; do
    command -v "$tool" >/dev/null || { echo "$tool is not installed" >&2; exit 1; }
done
[[ -d "$out/$show" ]] || { echo "No such folder: $out/$show (paste the script settings first)" >&2; exit 1; }

notes="$out/.tng-compress"
mkdir -p "$notes"/{status,locks,logs,work} || exit 1
stop="$notes/work/stop.$$"

# --- status files: state, file stamp, time, detail (tab separated) ---
stamp() { stat -c '%s-%Y' "$1" 2>/dev/null; }      # changes if the file is replaced
note() {        # note <episode> <state> <stamp> <detail>
    printf '%s\t%s\t%s\t%s\n' "$2" "$3" "$(date '+%F %H:%M')" "$4" > "$notes/status/$1.tmp.$BASHPID"
    mv -f "$notes/status/$1.tmp.$BASHPID" "$notes/status/$1"
}
recall() {      # sets state, seen_stamp, when and detail for an episode
    state="" seen_stamp="" when="" detail=""
    if [[ -f "$notes/status/$1" ]]; then IFS=$'\t' read -r state seen_stamp when detail < "$notes/status/$1"; fi
}
is_locked() { ! flock -n "$notes/locks/$1" true 2>/dev/null; }

in_docker() {   # in_docker <container name or ""> <program> <arguments>
    local box=(); if [[ -n "$1" ]]; then box=(--name "$1"); fi
    local program="$2"; shift 2
    # Fewer CPU shares, so that a rip running at the same time goes first.
    docker run --rm --init "${box[@]}" --cpu-shares 256 --user "$(id -u):$(id -g)" -e MAKEMKV_KEY=NONE \
        -v "$out:/output" --entrypoint "$program" "$image" "$@" < /dev/null
}

# --- finding work ---
# Fills todo with "episode<TAB>file" and total/done_count. Files checked before are
# recognised by their status file, so only new ones are opened.
scan() {
    local file base ep unknown=() codec
    todo=() total=0 done_count=0
    while IFS= read -r -d '' file; do
        base="${file##*/}"
        [[ "$base" =~ S[0-9]+E[0-9]+(-E[0-9]+)? ]] || continue
        ep="${BASH_REMATCH[0]}"
        [[ "$base" != *" - x265.mkv" ]] || continue     # another tool's half-finished work
        if (( ${#filters[@]} )); then
            local want hit=no
            for want in "${filters[@]}"; do if [[ "$base" == *"$want"* ]]; then hit=yes; fi; done
            [[ $hit == yes ]] || continue
        fi
        total=$((total + 1))
        recall "$ep"
        if [[ "$seen_stamp" == "$(stamp "$file")" ]]; then
            if [[ "$state" == done ]]; then done_count=$((done_count + 1)); else todo+=("$ep"$'\t'"$file"); fi
        else
            unknown+=("$file")
        fi
    done < <(find "$out/$show" -name '*.mkv' -type f -print0 | sort -z)
    if (( ${#unknown[@]} == 0 )); then return 0; fi
    while IFS=$'\t' read -r codec file; do
        file="$out/${file#/output/}"
        [[ "${file##*/}" =~ S[0-9]+E[0-9]+(-E[0-9]+)? ]]; ep="${BASH_REMATCH[0]}"
        if [[ "$codec" == hevc ]]; then
            done_count=$((done_count + 1))
            if ! is_locked "$ep"; then note "$ep" "done" "$(stamp "$file")" "was already compressed"; fi
        elif [[ -z "$codec" ]]; then
            echo "Can't read this file, skipping it: $file" >&2
        else
            todo+=("$ep"$'\t'"$file")
        fi
    done < <(in_docker "" bash -c 'for f; do printf "%s\t%s\n" "$(ffprobe -v error -select_streams v:0 \
        -show_entries stream=codec_name -of csv=p=0 "$f" 2>/dev/null | head -1 | tr -d ",\r")" "$f"; done' _ \
        "${unknown[@]/#"$out"//output}")
}

if [[ $show_status == yes ]]; then
    scan
    echo "$done_count of $total episodes compressed, ${#todo[@]} to go"
    for item in "${todo[@]}"; do
        ep="${item%%$'\t'*}"; recall "$ep"
        if is_locked "$ep"; then
            log="$notes/logs/$ep.log"
            progress="$(grep -oE '[0-9]+% ETA [0-9:-]+' "$log" 2>/dev/null | tail -1)"
            echo "  $ep  running since $when${progress:+, $progress (at $(date -r "$log" +%H:%M))}"
        elif [[ "$state" == running ]]; then echo "  $ep  waiting (was interrupted)"
        elif [[ "$state" == failed ]]; then echo "  $ep  FAILED $when: $detail"
        else echo "  $ep  waiting"; fi
    done
    exit 0
fi

# --- compressing one episode ---
length_of() {   # whole seconds, as recorded in the file
    in_docker "$1" ffprobe -v error -show_entries format=duration -of csv=p=0 "$2" | awk '{printf "%d", $1}'
}
track_ends() {  # track_ends <container> <file> <from second>: "kind,index,last second" per track
    in_docker "$1" ffprobe -v error -read_intervals "$3" -show_entries packet=codec_type,stream_index,pts_time \
        -of csv=p=0 "$2" | awk -F, '$3+0>m[$1","$2] {m[$1","$2]=$3+0} END {for (k in m) printf "%s,%d\n",k,m[k]}'
}

# 44:45 to 46:15, or 88 to 96 minutes for the pilot and the finale
episode_length() { (( ($1 >= 2685 && $1 <= 2775) || ($1 >= 5280 && $1 <= 5760) )); }

compress_one() {    # compress_one <episode> <file>; the caller holds the locks
    local ep="$1" file="$2" box="tng-compress-$1" before after length ends video_end late new_length
    local work="$notes/work/$1.mkv" small="$notes/work/$1 - x265.mkv" started=$SECONDS
    local inside="/output/.tng-compress/work/$1.mkv" inside_small="/output/.tng-compress/work/$1 - x265.mkv"
    before="$(stamp "$file")"
    give_up() {
        rm -f "$work" "$work.new" "$small" "$small.partial"
        if [[ -e "$stop" ]]; then note "$ep" stopped "$before" "stopped by you"; echo "$ep stopped" >&3; return 1; fi
        note "$ep" failed "$before" "$1"; echo "$ep FAILED: $1 (log: $notes/logs/$ep.log)" >&3; return 1
    }
    note "$ep" running "$before" ""
    # We hold the lock, so anything left from an earlier run is abandoned.
    docker rm -f "$box" >/dev/null 2>&1
    rm -f "$work" "$work.new" "$small" "$small.partial"
    ln "$file" "$work" 2>/dev/null || cp "$file" "$work" || { give_up "could not prepare the file"; return; }

    # A track that runs on after the video ends makes players show the wrong length.
    length="$(length_of "$box" "$inside")"
    if [[ -z "$length" || "$length" == 0 ]]; then give_up "could not read the file"; return; fi
    ends="$(track_ends "$box" "$inside" "$((length > 60 ? length - 60 : 0))")"
    video_end="$(awk -F, '$1=="video" {print $3}' <<< "$ends")"
    if [[ -z "$video_end" ]] || (( length - video_end > 30 )); then
        if [[ -z "$video_end" ]]; then
            ends="$(track_ends "$box" "$inside" "$((length / 2))")"
            video_end="$(awk -F, '$1=="video" {print $3}' <<< "$ends")"
        fi
        # Only trust this if the video has the length of a real episode. Otherwise the
        # file is damaged, and "repairing" it would replace it with a stump.
        if ! episode_length "${video_end:-0}"; then
            give_up "the file is incomplete: its video ends at ${video_end:-an unknown time} s of $length s"; return
        fi
        late="$(awk -F, -v v="$video_end" '$1!="video" && $3>v+30 {print $2}' <<< "$ends" | xargs)"
        if [[ -z "$late" ]]; then give_up "its length is recorded wrongly"; return; fi
        echo "Tracks that overrun the video: $late. Keeping only English and unlabelled ones."
        local keep=() track english
        english="$(in_docker "$box" ffprobe -v error -show_entries stream=index,codec_type:stream_tags=language \
            -of compact=p=0 "$inside" | tr -d '\r' | awk -F'|' '{n=k=l=""; for (i=1;i<=NF;i++) {split($i,a,"=")
            if (a[1]=="index") n=a[2]; if (a[1]=="codec_type") k=a[2]; if (a[1]=="tag:language") l=a[2]}
            if ((k=="audio"||k=="subtitle") && (l==""||l=="und"||l=="eng")) print k":"n}')"
        if [[ "$english" != *audio:* ]]; then give_up "a track overruns and there is no English audio"; return; fi
        for track in $english; do
            keep+=(-map "0:${track#*:}")
            if [[ " $late " == *" ${track#*:} "* ]]; then
                echo "$ep: an English track overran and was cut; check that the sound stays in sync" >&3
            fi
        done
        in_docker "$box" ffmpeg -nostdin -v error -y -i "$inside" -map 0:v:0 "${keep[@]}" -map_chapters 0 \
            -t "$((video_end + 1))" -c copy -f matroska "$inside.new" || { give_up "could not remove the long track"; return; }
        mv -f "$work.new" "$work"
        length="$(length_of "$box" "$inside")"
    fi

    if [[ -e "$stop" ]]; then give_up ""; return; fi
    in_docker "$box" /opt/bdrip-docker/entrypoint.sh --config "/output/.tng-compress/$preset.toml" \
        compress "$inside" || { give_up "compression failed"; return; }

    new_length="$(length_of "$box" "$inside_small")"
    if [[ "$(in_docker "$box" ffprobe -v error -select_streams v:0 -show_entries stream=codec_name \
            -of csv=p=0 "$inside_small" | tr -d ',\r')" != hevc ]] \
        || (( ${new_length:-0} < length - 5 || ${new_length:-0} > length + 5 )); then
        give_up "the new file didn't pass its check"; return
    fi
    if [[ "$(stamp "$file")" != "$before" ]]; then give_up "the original changed in the meantime"; return; fi
    after="$(stat -c %s "$small")"
    mv -f "$small" "$file" || { give_up "could not replace the original"; return; }
    rm -f "$work"
    note "$ep" "done" "$(stamp "$file")" "$((${before%-*} / 1000000)) MB to $((after / 1000000)) MB"
    printf '%s done in %d:%02d h, %d MB to %d MB\n' "$ep" $(((SECONDS - started) / 3600)) \
        $(((SECONDS - started) / 60 % 60)) $((${before%-*} / 1000000)) $((after / 1000000)) >&3
}

# --- handing out work ---
printf '[compress]\npreset = "%s"\n' "$preset" > "$notes/$preset.toml.$$" && mv -f "$notes/$preset.toml.$$" "$notes/$preset.toml"
exec 3>&1
declare -A mine=()      # episode -> process of the ones this copy started
stop_all() {
    trap '' INT TERM HUP
    echo; echo "Stopping the episodes this copy started..."
    touch "$stop"
    local ep
    for ep in "${!mine[@]}"; do
        if kill -0 "${mine[$ep]}" 2>/dev/null; then docker kill "tng-compress-$ep" >/dev/null 2>&1; fi
    done
    wait
    rm -f "$stop"
    exit 130
}
trap stop_all INT TERM HUP

take_slot() {   # one lock per allowed job, shared by all copies; sets slot_fd
    local n
    for ((n = 1; n <= jobs; n++)); do
        exec {slot_fd}> "$notes/locks/slot-$n"
        if flock -n "$slot_fd"; then return 0; fi
        exec {slot_fd}>&-
    done
    return 1
}

echo "Looking for episodes to compress (up to $jobs at once, preset $preset)..."
declare -A seen=()
failed=0 first=yes
while true; do
    scan
    if [[ $first == yes ]]; then echo "$done_count of $total episodes compressed, ${#todo[@]} to go"; first=no; fi
    new=0
    for item in "${todo[@]}"; do
        ep="${item%%$'\t'*}" file="${item#*$'\t'}"
        key="$file|$(stamp "$file")"
        if [[ -n "${seen[$key]:-}" ]]; then continue; fi
        seen[$key]=1 new=1
        if [[ -n "$(find "${file%.mkv} - x265.mkv.partial" -mmin -10 2>/dev/null)" ]]; then
            echo "$ep is being compressed by another script, skipping it"; continue
        fi
        waited=no
        until take_slot; do
            if [[ $waited == no ]]; then echo "All $jobs jobs are busy, waiting..."; waited=yes; fi
            sleep 5
        done
        exec {file_fd}> "$notes/locks/$ep"
        if ! flock -n "$file_fd"; then
            echo "$ep is being compressed by another copy, skipping it"
        else
            recall "$ep"    # another copy may have finished it since the scan
            if [[ "$(stamp "$file")" != "${key##*|}" || ( "$state" == "done" && "$seen_stamp" == "${key##*|}" ) ]]; then
                :
            else
                echo "$ep started"
                compress_one "$ep" "$file" > "$notes/logs/$ep.log" 2>&1 &
                mine[$ep]=$!
            fi
        fi
        exec {file_fd}>&- {slot_fd}>&-  # the job keeps its own copies until it ends
    done
    if (( new )); then continue; fi
    if [[ -z "$(jobs -rp)" ]]; then break; fi
    wait -n                             # then look again for newly ripped episodes
done
wait
scan
for item in "${todo[@]}"; do recall "${item%%$'\t'*}"; if [[ "$state" == failed ]]; then failed=$((failed + 1)); fi; done
echo "Finished: $done_count of $total episodes compressed, $failed failed."
[[ $failed -eq 0 ]]
