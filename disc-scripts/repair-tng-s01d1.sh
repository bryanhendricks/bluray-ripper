#!/usr/bin/env bash
# Repair Star Trek: TNG season 1 disc 1 rips that failed with "Output verification
# failed" because an audio track runs on for minutes after the video ends.
#
# For each of the 3 episodes this:
#   1. finds the file, in the library or left over in the hidden .tng-ripping folder
#   2. if a track overruns, copies it without the non-English audio and subtitles
#   3. compresses it to x265 if that hasn't been done yet (slow)
#   4. puts it in the library under its proper name
#
# Run it in the terminal where you pasted the settings from
# star-trek-tng-complete-series.sh. The disc isn't needed.
#   bash disc-scripts/repair-tng-s01d1.sh --check    only report, change nothing
#   bash disc-scripts/repair-tng-s01d1.sh            repair
set -uo pipefail

out="${BDRIP_OUTPUT:-$HOME/Videos/TV}"
name="${TNG_NAME:-Star Trek - The Next Generation}"
show="${TNG_FOLDER:-$name (1987) [tmdbid-655]}"
image="${BDRIP_IMAGE:-bdrip}"
season="$show/Season 01"
staged=".tng-ripping/disc/Season 01"
work=".tng-ripping/repair"

titles=("Encounter at Farpoint" "The Naked Now" "Code of Honor")
lengths=(5481 2734 2730)   # published lengths in seconds
tags=(S01E01 S01E02 S01E03)
if [[ "${TNG_NUMBERING:-tmdb}" == tvdb ]]; then tags=(S01E01-E02 S01E03 S01E04); fi

check_only=no
case "${1:-}" in
    --check) check_only=yes ;;
    "") ;;
    *) echo "usage: bash $0 [--check]" >&2; exit 2 ;;
esac
command -v docker >/dev/null || { echo "docker is not installed" >&2; exit 1; }
[[ -d "$out" ]] || { echo "No such folder: $out (paste the script settings first)" >&2; exit 1; }

# Paths given to these are relative to the output folder.
in_docker() {   # in_docker <program> <arguments>
    local program="$1" tty=(); shift
    if [[ -t 1 && -t 2 ]]; then tty=(-t); fi
    docker run --rm --init "${tty[@]}" --user "$(id -u):$(id -g)" -e MAKEMKV_KEY=NONE \
        -v "$out:/output" --entrypoint "$program" "$image" "$@"
}
probe() { in_docker ffprobe -v error "$@" 2>/dev/null | tr -d '\r'; }
clock() { printf '%d:%02d:%02d' $(($1 / 3600)) $(($1 / 60 % 60)) $(($1 % 60)); }

# Sets: codec, video_end (seconds), late (stream numbers that overrun), english (streams to keep)
inspect() {     # inspect <file> <published length>
    local file="/output/$1" expected="$2" streams ends
    codec="" video_end=0 late="" english=""
    streams="$(probe -show_entries stream=index,codec_type,codec_name:stream_tags=language -of compact=p=0 "$file")"
    codec="$(awk -F'|' '/codec_type=video/ {for (i=1;i<=NF;i++) if ($i ~ /^codec_name=/) {print substr($i,12); exit}}' <<< "$streams")"
    # Tracks with no language are kept, as bdrip does.
    english="$(awk -F'|' '{n=k=l=""; for (i=1;i<=NF;i++) {split($i,a,"="); if (a[1]=="index") n=a[2];
        if (a[1]=="codec_type") k=a[2]; if (a[1]=="tag:language") l=a[2]}
        if ((k=="audio"||k=="subtitle") && (l==""||l=="und"||l=="eng")) print k":"n}' <<< "$streams")"
    ends="$(probe -read_intervals "$((expected - 60))" -show_entries packet=codec_type,stream_index,pts_time \
        -of csv=p=0 "$file" | awk -F, '$3+0>m[$1","$2] {m[$1","$2]=$3+0} END {for (k in m) printf "%s,%d\n",k,m[k]}')"
    video_end="$(awk -F, '$1=="video" && $3>v {v=$3} END {print v+0}' <<< "$ends")"
    late="$(awk -F, -v v="$video_end" '$1!="video" && $3>v+30 {print $2}' <<< "$ends" | sort -n | xargs)"
}
length_ok() { (( video_end >= $1 - 30 && video_end <= $1 + 30 )); }

repair() {      # repair <number: 0, 1 or 2>
    local expected="${lengths[$1]}" n=$(($1 + 1))
    local final="$season/$name - ${tags[$1]} - ${titles[$1]}.mkv" file="" candidate
    echo; echo "== ${tags[$1]} ${titles[$1]}"
    for candidate in "$final" "$staged/disc - S01E0$n.mkv" "$staged/disc - S01E0$n.unverified.mkv"; do
        [[ -f "$out/$candidate" ]] || continue
        inspect "$candidate" "$expected"
        if length_ok "$expected"; then file="$candidate"; break; fi
        echo "   Not usable, the video ends at $(clock "$video_end") instead of $(clock "$expected"): $candidate"
    done
    if [[ -z "$file" ]]; then echo "   No complete file found. This one needs ripping again."; return 1; fi

    echo "   File:       $file"
    echo "   Long track: ${late:+yes, stream }${late:-no}"
    if [[ "$codec" == hevc ]]; then echo "   Compressed: yes"; else echo "   Compressed: no ($codec)"; fi
    if [[ -z "$late" && "$codec" == hevc && "$file" == "$final" ]]; then echo "   Nothing to do."; return 0; fi
    if [[ $check_only == yes ]]; then echo "   Would be repaired."; return 0; fi

    local current="$file" was_codec="$codec" track keep=() late_english="" temp="$work/${tags[$1]}.mkv"
    mkdir -p "$out/$work" "$out/$season" || return 1
    if [[ -n "$late" ]]; then
        if [[ "$english" != *audio:* ]]; then echo "   No English audio found, so it was left alone."; return 1; fi
        for track in $english; do
            keep+=(-map "0:${track#*:}")
            if [[ " $late " == *" ${track#*:} "* ]]; then late_english+=" ${track#*:}"; fi
        done
        if [[ -n "$late_english" ]]; then
            echo "   NOTE: an English track overruns too (stream$late_english). It will be cut where the video"
            echo "   ends; check that the sound stays in sync."
            keep+=(-t "$((video_end + 1))")
        fi
        echo "   Copying without the non-English tracks..."
        in_docker ffmpeg -nostdin -v error -stats -y -i "/output/$file" -map 0:v:0 "${keep[@]}" \
            -map_chapters 0 -c copy "/output/$temp" || { echo "   Copying failed."; rm -f "$out/$temp"; return 1; }
        inspect "$temp" "$expected"
        if ! length_ok "$expected" || [[ -n "$late" ]]; then
            echo "   The copy still has the wrong length, so it was discarded."; rm -f "$out/$temp"; return 1
        fi
        current="$temp"
    fi
    if [[ "$was_codec" != hevc ]]; then
        echo "   Compressing (this can take hours)..."
        in_docker /opt/bdrip-docker/entrypoint.sh compress "/output/$current" \
            || { echo "   Compression failed. The uncompressed file is $out/$current"; return 1; }
        local small="${current%.mkv} - x265.mkv"
        inspect "$small" "$expected"
        if ! length_ok "$expected" || [[ "$codec" != hevc ]]; then
            echo "   The compressed file looks wrong. It was kept as $out/$small"; return 1
        fi
        if [[ "$current" == "$temp" ]]; then rm -f "$out/$temp"; fi
        current="$small"
    fi
    if [[ "$current" != "$final" ]]; then mv -f "$out/$current" "$out/$final" || return 1; fi
    echo "   Done: $out/$final"
}

status=0
for i in 0 1 2; do repair "$i" || status=1; done
rmdir "$out/$work" 2>/dev/null

leftovers="$(find "$out/$staged" -name 'disc - S01E0[1-3]*.mkv' 2>/dev/null)"
if [[ $check_only == no && $status -eq 0 && -n "$leftovers" ]]; then
    echo; echo "All 3 episodes are in the library. After checking that they play, you can delete the originals:"
    while read -r f; do echo "  rm \"$f\""; done <<< "$leftovers"
fi
exit "$status"
