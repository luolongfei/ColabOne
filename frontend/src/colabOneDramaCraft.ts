import type { ColabOneDramaShot } from "./colabOneShortDrama";
import {
  colabOneDramaCast,
  colabOneDramaVoiceOnly,
  colabOneDramaIsDialogue,
} from "./colabOneDramaSpeech";
import {
  colabOneDramaCameraFor,
  colabOneDramaCameras,
} from "./colabOneDramaCameras";
import { colabOneDramaBeatFor } from "./colabOneDramaBeats";

// Use the camera library's canonical English names, including when a saved
// move contains the extra first/last frame instructions.
const moves: Record<string, string> = {
  "Locked Off": "Lock position, optical axis and focal length throughout",
  "Dolly In":
    "Move forward along the optical axis at fixed focal length, settling closer with natural parallax",
  "Dolly Out":
    "Move back along the optical axis at fixed focal length, settling on a broader view with parallax",
  "Pan Left":
    "Pivot left on a fixed vertical axis, easing to a steady frame without lateral travel",
  "Pan Right":
    "Pivot right on a fixed vertical axis, easing to a steady frame without lateral travel",
  "Tilt Up":
    "Pivot the lens upward from a fixed position and settle with the horizon level",
  "Tilt Down":
    "Pivot the lens downward from a fixed position and settle with the horizon level",
  "Whip Pan":
    "Snap horizontally on a fixed pivot, with blur only in transit and a sharp second composition",
  "Truck Left":
    "Slide left with a parallel optical axis, letting parallax resolve into a steady frame",
  "Truck Right":
    "Slide right with a parallel optical axis, letting parallax resolve into a steady frame",
  "Leading Shot":
    "Track backward ahead of the subject at matching speed and hold distance through the stop",
  "Following Shot":
    "Track forward behind the subject, matching pace and holding distance to the end",
  "Arc Shot":
    "Travel a short arc at constant radius, steering the optical axis to stay on the subject",
  "Pedestal Up":
    "Raise the camera vertically without tilting and hold at the higher position",
  "Pedestal Down":
    "Lower the camera vertically without tilting and hold at the lower position",
  "Crane Up":
    "Rise on a jib arc, tilting down to retain the subject and reveal the surroundings",
  "Crane Down":
    "Descend on a jib arc toward the subject, settling at subject height",
  "Zoom In":
    "From a fixed viewpoint, increase focal length optically and hold tighter with unchanged perspective",
  "Zoom Out":
    "From a fixed viewpoint, decrease focal length optically and hold wider with unchanged perspective",
  "POV Shot":
    "See along the established sightline at eye height, keeping the observer out of frame",
  "Dutch Angle":
    "Roll slightly about the optical axis and hold that canted horizon",
  "Object POV":
    "Hold at the established object's edge looking outward, retaining a sliver of its outline",
  "Reveal Shot":
    "Slide sideways clear of existing foreground cover and stop when parallax reveals the subject",
  "Rack Focus":
    "Keep framing fixed, pull focus once from foreground to background and hold",
  "Frame Within a Frame":
    "Hold behind an existing foreground boundary and keep action inside its opening",
  "Low Angle": "Look up from low down, tilting only enough to retain the eyes",
  "Slow Dolly In":
    "Advance slowly on axis at fixed focal length, settling on the subject with natural parallax",
  "Reaction Shot":
    "Lock the listener's eyes on the upper third and hold through the reaction",
  "Over the Shoulder":
    "Hold a soft near shoulder at the edge and keep the opposite face clear",
  "Lateral Dolly":
    "Slide sideways at eye level along the gaze, ending with look room",
  "Dolly Zoom":
    "Dolly backward while increasing focal length so subject size stays constant as the background compresses",
  "Negative Space":
    "Hold a distant composition with the subject at the edge and ample open space",
  "Deep Focus":
    "Hold foreground detail and distant action sharp together in one stable frame",
  "High Angle":
    "Look down from above and hold the ground plane steady to show relative positions",
  "Slow Dolly Out":
    "Retreat slowly on axis at fixed focal length and stop once the surroundings are clear",
  "Shoulder Tracking":
    "Follow from the rear quarter with restrained shoulder motion and settle with the subject",
  "Object Mounted Shot":
    "Lock to the moving object so its edge stays fixed as the surroundings flow past",
  "Parallel Tracking":
    "Travel alongside at matching speed, keeping subject size stable through the stop",
  "Time Lapse":
    "Fix the horizon and viewpoint as light and shadows advance in compressed time",
  "Static Frame Entry":
    "Lock the frame with lead room and let the subject enter from the edge without reframing",
};

const sizes: Record<string, string> = {
  大远景: "extreme long shot",
  远景: "long shot",
  全景: "wide shot",
  中远景: "medium long shot",
  中景: "medium shot",
  中近景: "medium close-up",
  近景: "tight medium shot",
  特写: "close-up",
  大特写: "extreme close-up",
};
const angles: Record<string, string> = {
  平视: "eye level",
  高机位俯拍: "high angle looking down",
  低机位仰拍: "low angle looking up",
  垂直俯拍: "directly overhead",
  贴地机位: "ground level",
  齐肩机位: "shoulder height",
  腰平机位: "waist height",
};
const layouts: Record<string, string> = {
  三分法构图: "rule of thirds",
  中心构图: "centered framing",
  对称构图: "symmetrical framing",
  过肩镜头: "over a soft foreground shoulder",
  双人镜头: "two-shot",
  多人群像: "group composition",
  框式构图: "frame within a frame",
  纵深构图: "layered depth",
  负空间构图: "negative space",
  倾斜构图: "canted horizon",
};
const light: Record<string, string> = {
  自然光: "natural light",
  高调照明: "high-key lighting",
  低调照明: "low-key lighting",
  侧光: "side light",
  逆光: "backlight",
  侧逆光: "rear three-quarter light",
  顶光: "overhead light",
  柔光: "soft light",
  硬光: "hard light",
  实景光源: "practical light",
};
function known(dict: Record<string, string>, value = "") {
  const key = value.trim();
  return Object.hasOwn(dict, key) ? dict[key] : "";
}

function framing(value: string, empty: boolean) {
  const matches =
    value.match(/大远景|中远景|全景|远景|中近景|中景|近景|大特写|特写/g) || [];
  const size = matches
    .slice(0, /至|转为|到/.test(value) ? 2 : 1)
    .map((k) => sizes[k])
    .join(" to ");
  const side = !empty && /侧面|侧身|侧拍|侧脸/.test(value) ? "profile" : "";
  const full = !empty && /全身/.test(value) ? "full-body" : "";
  const english = Object.values(sizes).find(
    (name) => name === value.trim().toLowerCase(),
  );
  return [full, side, size || english].filter(Boolean).join(" ");
}

function syncSound(sound: string) {
  if (
    !sound ||
    /画外|远处|背景|环境音|环境声|off[- ]?screen|ambien(?:t|ce)/i.test(sound)
  )
    return "";
  if (/脚步|footsteps/i.test(sound))
    return "Sync each footstep to visible footfalls";
  if (/撞击|碰撞|impact/i.test(sound))
    return "Sync the impact sound to visible contact";
  if (/枪响|枪声|gunshot/i.test(sound))
    return "Sync each visible shot with its report";
  return "Sync the specified diegetic sounds to their on-screen sources";
}

// Only emit recognized instructions. Free-form notes, names and dialogue
// stay in the script and never become unverified English production cues.
export function colabOneDramaCraft(s: ColabOneDramaShot, limit = 540): string {
  if (s.kind === "card" || !(limit > 0)) return "";
  const setup = s.setup || {};
  const empty =
    s.kind === "cutaway" || !!s.excludeCast || colabOneDramaVoiceOnly(s);
  const actors = empty ? 0 : colabOneDramaCast(s).length;
  const kick = colabOneDramaBeatFor(s)?.name === "踢击解围";
  const camera =
    colabOneDramaCameraFor(s) ??
    colabOneDramaCameras.find(
      (c) => c.english.toLowerCase() === s.camera.trim().toLowerCase(),
    );
  const invalid =
    (camera?.needs === "face" && !actors) ||
    (camera?.needs === "two" && actors < 2) ||
    (camera?.needs === "empty" && !!actors) ||
    (camera?.needs === "silent" &&
      s.lines.some((l) => colabOneDramaIsDialogue(l) && l.text.trim()));
  const move = invalid ? "" : camera?.english || "";
  const reverse = /后景.*前景/.test(setup.focus || "");
  const silent = /^(?:静音|无声|消音|静默|无音效|silent|mute)[。.]?$/i.test(
    s.sound.trim(),
  );
  let result = "";
  function add(text: string) {
    if (!text) return;
    const next = (result ? result + " " : "") + text + ".";
    if (next.length <= limit) result = next;
  }
  if (kick) {
    add("Hold a full-body side-on wide shot");
    add("Show contact before the recipient recoils along the line of force");
    if (!silent)
      add(
        "Sync the primary impact to contact and the secondary movement sounds to the recoil",
      );
  }
  if (
    move &&
    (!kick ||
      /^(Locked Off|Truck Left|Truck Right|Parallel Tracking)$/.test(move))
  ) {
    const cue =
      move === "Rack Focus" && reverse
        ? "Keep framing fixed, pull focus once from background to foreground and hold"
        : known(moves, move);
    if (cue) add(move + ": " + cue);
  }
  const lens = setup.lens?.match(
    /^(\d{1,3}(?:\.\d+)?)\s*(?:mm|毫米)\s*(微距|macro)?$/i,
  );
  const multi = actors > 1;
  const layout = setup.composition || "";
  const needsTwo = /过肩|双人|多人/.test(layout);
  const framingTerms = [
    !kick && framing(s.frame, empty),
    !kick && camera?.name !== setup.angle && known(angles, setup.angle),
    lens &&
      !(kick && lens[2]) &&
      +lens[1] > 0 &&
      (/Zoom/.test(move) ? "start at " : "") +
        lens[1] +
        " mm" +
        (lens[2] ? " macro" : ""),
    !kick &&
      (!needsTwo || multi) &&
      camera?.name !== layout &&
      known(layouts, layout),
    known(light, setup.lighting),
  ].filter(Boolean);
  if (framingTerms.length) add("Frame: " + framingTerms.join(", "));
  const focus = setup.focus || "";
  if (!kick && move !== "Rack Focus" && move !== "Deep Focus") {
    if (/移焦/.test(focus))
      add(
        reverse
          ? "Rack focus from background to foreground and hold"
          : "Rack focus from foreground to background and hold",
      );
    else
      add(
        known(
          {
            定焦点: "Hold a fixed focus distance",
            跟焦: "Follow focus on the moving subject",
            浅景深: "Use shallow depth of field",
            深焦摄影: "Use deep focus from foreground to background",
          },
          focus,
        ),
      );
  }
  if (multi || kick)
    add(
      "Stay on one side of the 180-degree axis and match eyelines and screen direction",
    );
  if (silent)
    add(
      s.lines.some((l) => l.text.trim()) || s.sound.trim() === "无音效"
        ? "Omit sound effects"
        : "Keep the soundtrack silent",
    );
  else if (!kick) add(syncSound(s.sound.trim()));
  return result;
}
