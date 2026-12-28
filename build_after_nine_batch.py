#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "studio/scripts"))
from after_nine_catalog_a import MOTION_TAIL, STYLE_TAIL, TRACKS_A

TRACKS_B = {
    "07": {
        "slug": "Say_My_Name_Again", "world": "floating_lanterns_lake",
        "start": None, "dur": 26.0, "slow": 1.04, "xfade": 1.00,
        "shots": [
            ("Waterline macro skimming inches above a pitch-black mirror lake reflecting a single warm glowing amber paper lantern hovering low over the water",
             "Silky waterline dolly glide hovering inches above a black mirror lake as a warm glowing amber lantern lifts gently into night air"),
            ("Tight close-up of warm golden flame breathing inside a delicate translucent paper lantern rising past shimmering floating amber embers",
             "Smooth upward tracking tilt following a glowing amber lantern rising gracefully while tiny gold embers drift upward in obsidian air"),
            ("Sweeping low-angle view looking upward through dozens of warm amber lanterns ascending steadily into a velvet midnight sky",
             "Dramatic rising crane shot weaving smoothly upward among dozens of softly glowing golden lanterns drifting skyward"),
            ("Medium 360-degree lakeside view showing glowing golden reflections rippling across dark water beneath a floating constellation of lanterns",
             "Smooth horizontal orbital pan sweeping across a pitch-black lake mirrored by scores of floating warm golden lanterns"),
            ("Poetic wide shot of two distant dark silhouettes standing close together at the end of a dark wooden pier surrounded by rising amber lanterns",
             "Slow respectful dolly pull-back from two silhouetted figures on a dark pier watching glowing lanterns climb into the midnight sky"),
            ("Epic ultra-wide night horizon shot with hundreds of warm gold lanterns shrinking like constellations above mirror-still obsidian water",
             "Slow ascending crane retreat framing an endless river of golden lanterns rising above a tranquil black mirror lake"),
        ],
    },
    "08": {
        "slug": "Leave_Your_Coat_Right_Here", "world": "architectural_hearth",
        "start": None, "dur": 26.0, "slow": 1.06, "xfade": 1.00,
        "shots": [
            ("Intimate medium close-up of a dark tailored wool overcoat draped smoothly across a minimalist black leather chair bathed in warm amber firelight",
             "Slow smooth dolly push-in as warm flickering firelight dances across dark tailored wool fabric and obsidian leather"),
            ("Extreme macro close-up of glowing golden-amber fireplace embers pulsing gently inside a sleek matte-black architectural hearth with drifting sparks",
             "Hypnotic macro lateral glide across glowing molten fireplace embers as a few tiny gold sparks curl peacefully upward"),
            ("Architectural eye-level perspective down a dim minimalist obsidian marble hallway warmed by recessed golden wall sconces and soft shadow lines",
             "Silky forward steadicam glide moving slowly down a dark luxury hallway bathed in warm amber sconce reflections"),
            ("Tight tabletop macro of amber reflections shimmering inside a cut-crystal glass beside a softly flickering tall candle on black slate",
             "Gentle curved tabletop dolly arc capturing liquid amber firelight refracting cleanly through cut crystal"),
            ("Dramatic tall penthouse window shot with slow silver raindrops streaming down dark glass while golden city bokeh glows softly outside",
             "Smooth vertical tilt gliding along tall rain-streaked glass framing warm golden city bokeh and cozy interior reflection"),
            ("Wide luxury nocturnal living-room reveal framing a long linear glowing amber fireplace centered beneath dark floor-to-ceiling night windows",
             "Graceful wide pull-back crane shot settling into warm hearth stillness with rain mist drifting beyond the dark glass"),
        ],
    },
    "09": {
        "slug": "You_Make_It_Easy", "world": "flying_bird_aerial",
        "start": None, "dur": 26.0, "slow": 1.00, "xfade": 0.50,
        "shots": [
            ("Tight midair wingtip macro tracking inches beside a dark falcon's outstretched wing feathers rim-lit in warm twilight gold against deep indigo clouds",
             "Locked aerial chase camera hovering beside dark hawk wing feathers rippling crisply in wind currents with golden twilight rim-light"),
            ("Dynamic FPV over-the-back aerial chase directly behind a soaring dark hawk banking smoothly between illuminated obsidian glass skyscrapers in night mist",
             "Exhilarating FPV forward swoop banking cleanly behind the soaring bird as it weaves between glowing amber-lit towers and drifting mist"),
            ("Dramatic low-angle upward shot looking straight up from night mist as a wide dark bird silhouette glides effortlessly across a huge pale-gold full moon",
             "Sweeping upward camera pan tracking a wide wingspan sailing smoothly across a luminous pale-gold full moon framed by fast clouds"),
            ("Intense front-facing reverse aerial shot ahead of a sleek dark bird surging forward through sunlit golden mist with wings folding into a swift glide",
             "Smooth high-speed reverse tracking shot flying backward ahead of the diving falcon as golden mist parts rapidly around its wings"),
            ("Ultra-low lateral skim inches above mirror-still dark midnight water as the soaring bird glides past, wingtips stirring glowing golden ripples",
             "Fast low-altitude lateral tracking skim inches above black water as the bird sweeps across its own glowing golden reflection"),
            ("Epic wide ascending aerial vista showing the lone dark bird silhouette climbing freely above an endless moonlit sea of clouds and sleeping golden city",
             "Sweeping ascending orbital crane pull-back as the bird rises effortlessly into open golden-lit clouds above the horizon"),
        ],
    },
    "10": {
        "slug": "Meet_Me_After_Nine", "world": "midnight_racing_car",
        "start": 124.8, "dur": 26.0, "slow": 1.00, "xfade": 0.45,
        "shots": [
            ("Extreme low wheel-level close-up three inches above rain-slicked midnight asphalt, gloss-obsidian sports coupe front wheel cutting through rain spray with molten-gold tunnel streaks",
             "High-speed low wheel-level rolling rig tracking inches above wet tarmac as the black coupe tire kicks up gold-lit rain mist with crisp asphalt motion blur"),
            ("Moody interior cockpit over-the-shoulder view of dark-gloved hand on sleek gear shifter beside glowing champagne-gold gauges, golden tunnel lights streaking past wet windshield",
             "Smooth moody cockpit push-in with subtle road vibration as gloved hand shifts gear while blurred golden tunnel lights race rapidly past the windshield"),
            ("90-degree bird's-eye overhead drone view looking straight down onto a sweeping wet midnight viaduct curve as a matte-obsidian sports car carves the apex with crimson taillight trails",
             "Fast overhead bird's-eye drone tracking at exact car speed as the black coupe carves a wet midnight hairpin leaving glowing crimson-gold light trails"),
            ("Dynamic low front-three-quarter hero view of an obsidian luxury coupe charging across an empty rain-slicked steel suspension bridge, LED headlights piercing mist under gold cables",
             "Dynamic low lateral tracking glide sweeping alongside the accelerating black coupe across a mist-shrouded amber-lit suspension bridge"),
            ("Tight low rear-chase shot hovering behind the sculpted carbon diffuser and glowing crimson-amber LED tail-bar of a speeding black coupe throwing fine golden rain spray",
             "Low dynamic rear chase camera drifting slightly behind the speeding black coupe as turbulent gold-lit rain spray curls off the diffuser"),
            ("Epic ultra-wide elevated night vista over a dark coastal viaduct stretching toward a glowing obsidian-and-gold skyline, lone sports car streaking across toward the towers",
             "Slow rising crane pull-back as the sleek black sports car streaks across the dark coastal viaduct leaving shimmering gold and crimson reflections on black water"),
        ],
    },
    "11": {
        "slug": "Nobody_Knows_Me_Like_You", "world": "moonlit_ocean_cliffs",
        "start": None, "dur": 26.0, "slow": 1.02, "xfade": 0.85,
        "shots": [
            ("Low surf-level tracking shot skimming just above dark rolling midnight ocean swells rim-lit in liquid silver-gold moonlight with fine sea spray",
             "Smooth low-altitude tracking glide skimming across dark rolling moonlit ocean waves catching shimmering silver-gold crests"),
            ("Dramatic high-angle crane view peering straight over sheer black coastal basalt cliffs down onto churning luminous foam and dark midnight sea below",
             "Sweeping plunging crane tilt moving forward over rugged black sea cliffs down toward foaming moonlit waves"),
            ("Dynamic midair side-tracking shot of a lone dark seabird slicing smoothly through backlit golden-silver sea mist above dark cliff edges",
             "Fluid aerial side-track following a lone seabird gliding smoothly through swirling moonlit coastal mist above crashing surf"),
            ("Wide dramatic shot of a massive dark ocean wave cresting and breaking in slow motion beneath a glowing pale-gold moonbeam over black water",
             "Steady telephoto slow-motion capture of a towering dark ocean swell folding smoothly with shimmering silver-gold spray"),
            ("Moody atmospheric wide view of a distant cliffside lighthouse sweeping a warm amber gold beam slowly through drifting nocturnal ocean fog",
             "Slow horizontal pan watching a warm golden lighthouse beam cut gracefully across rolling midnight fog over dark cliffs"),
            ("Vast tranquil midnight ocean horizon under low silver-gold moonlit clouds with calm glassy swells stretching endlessly into obsidian night",
             "Slow meditative crane pull-back over a peaceful moonlit ocean horizon melting into vast nocturnal stillness"),
        ],
    },
    "12": {
        "slug": "Stay_Right_Where_You_Are", "world": "ascending_glass_elevator",
        "start": None, "dur": 26.0, "slow": 1.04, "xfade": 1.05,
        "shots": [
            ("Symmetrical architectural shot of sleek dark bronze-and-glass elevator doors closing smoothly inside a warm amber-lit obsidian penthouse lobby",
             "Smooth forward dolly push-in as dark bronze-and-glass elevator doors glide gently shut reflecting warm golden lobby light"),
            ("Dramatic exterior vertical chase looking slightly up as a glowing golden glass capsule elevator climbs rapidly along the dark steel spine of a skyscraper",
             "Fast smooth vertical ascending crane shot chasing a warm amber-lit glass elevator rising up a sleek obsidian tower at night"),
            ("Panoramic interior shot looking out through floor-to-ceiling glass elevator walls as thousands of golden city lights sink smoothly downward below",
             "Silky upward interior glide watching a sprawling midnight metropolis of warm gold bokeh descend gracefully beneath the glass"),
            ("Breathtaking aerial shot as the glowing glass tower crown breaks upward through a drifting silver-amber cloud deck beneath clear midnight stars",
             "Smooth ascending aerial rise piercing gently above a soft amber-lit cloud blanket revealing calm open nocturnal sky"),
            ("Cinematic orbital rooftop reveal of a quiet dark stone penthouse terrace bathed in warm golden edge-lighting overlooking the misty cloud sea",
             "Graceful 30-degree orbital drone sweep circling a serene obsidian rooftop terrace glowing softly above golden-lit night clouds"),
            ("Ultra-wide finale pull-back hovering far above a peaceful sleeping obsidian-and-gold city skyline glowing softly beneath deep starry stillness",
             "Slow majestic crane pull-back gliding away from the glowing skyline crown into vast peaceful midnight stillness"),
        ],
    },
}

ALL_TRACKS = {**TRACKS_A, **TRACKS_B}
DRIVE_SLUG = "after_nine_album_batch"
DRIVE_ROOT = f"gdrive:Studio/movies/{DRIVE_SLUG}"
TMP = Path.home() / "studio/tmp"
SCRIPTS = Path.home() / "studio/scripts"
TMP.mkdir(parents=True, exist_ok=True)

kf_jobs, movie_shots = [], []
for num in sorted(ALL_TRACKS):
    info = ALL_TRACKS[num]
    for s_idx, (img_p, mot_p) in enumerate(info["shots"], 1):
        sid = f"T{num}_S0{s_idx}"
        kf_jobs.append({"filename": f"{sid}.png", "prompt": f"{img_p}, {STYLE_TAIL}"})
        movie_shots.append({
            "shot_id": sid,
            "render_tier": "wan22_i2v",
            "approved": True,
            "keyframe": f"03_keyframes/{sid}.png",
            "target_frames": 121,
            "steps": 30,
            "guidance_scale": 5.0,
            "seed": 1200 + int(num) * 10 + s_idx,
            "motion_prompt": f"{mot_p}, {MOTION_TAIL}",
            "img_prompt": img_p,
        })

kf_path = TMP / "after_nine_all12_keyframes.json"
mv_path = TMP / "after_nine_all12_movie.json"
kf_path.write_text(json.dumps({
    "slug": f"{DRIVE_SLUG}_keyframes", "model": "Tongyi-MAI/Z-Image-Turbo",
    "aspect": "9:16", "width": 768, "height": 1344, "format": "png",
    "steps": 9, "guidance_scale": 0.0,
    "output_dir": f"movies/{DRIVE_SLUG}/03_keyframes", "jobs": kf_jobs,
}, indent=2) + "\n", encoding="utf-8")

mv_path.write_text(json.dumps({
    "slug": DRIVE_SLUG, "drive_root": DRIVE_ROOT,
    "fps": 24, "output_fps": 30, "resolution": {"width": 704, "height": 1280},
    "wan22_model_id": "Wan-AI/Wan2.2-TI2V-5B-Diffusers", "shots": movie_shots,
}, indent=2) + "\n", encoding="utf-8")

asm_lines = [
    "#!/usr/bin/env bash",
    "set -euo pipefail",
    f'RAW_DIR="$HOME/studio/tmp/{DRIVE_SLUG}/04_clips_raw"',
    f'BY_TRACK="$HOME/studio/tmp/{DRIVE_SLUG}/by_track"',
    'OUT_DIR="/sdcard/Download/After_Nine_Shorts"',
    'mkdir -p "$RAW_DIR" "$BY_TRACK" "$OUT_DIR"',
    'echo "=== Pulling completed CRF 14 / 30fps clips from Drive ==="',
    f'rclone copy "{DRIVE_ROOT}/04_clips_raw" "$RAW_DIR" --include "*.mp4" -P',
    "",
]
for num in sorted(ALL_TRACKS):
    info = ALL_TRACKS[num]
    start_flag = f"--start {info['start']} " if info["start"] is not None else ""
    out_name = f"{num}_{info['slug']}_{info['world'].upper()}_30fps_9x16.mp4"
    asm_lines += [
        f'TDIR="$BY_TRACK/T{num}"',
        'rm -rf "$TDIR" && mkdir -p "$TDIR"',
        f'for f in "$RAW_DIR"/T{num}_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done',
        f'CNT=$(ls -1 "$TDIR"/T{num}_S0*.mp4 2>/dev/null | wc -l | tr -d " ")',
        'if [ "$CNT" -ge 6 ]; then',
        f'  echo "=== [TRACK {num}] Assembling {out_name} ($CNT/6 clips) ==="',
        f'  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" {num} --clips "$TDIR" {start_flag}--dur {info["dur"]} --fps 30 --slow {info["slow"]} --xfade {info["xfade"]} --font-size 64 --out "$OUT_DIR/{out_name}"',
        'else',
        f'  echo "[SKIP TRACK {num}] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."',
        'fi',
        "",
    ]

asm_path = SCRIPTS / "assemble_all12_shorts.sh"
asm_path.write_text("\n".join(asm_lines), encoding="utf-8")
os.chmod(asm_path, 0o755)
print(f"[STEP 3 OK] Keyframes={len(kf_jobs)} | Shots={len(movie_shots)} | Assembler={asm_path.name}")
