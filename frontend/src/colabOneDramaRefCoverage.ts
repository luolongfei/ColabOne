import type {
  ColabOneDramaShot as Shot,
  ColabOneDramaRole as Role,
} from "./colabOneShortDrama";
import {
  colabOneDramaAutoViews,
  colabOneDramaPhotoRisk,
} from "./colabOneDramaViews";

export type ColabOneDramaRefCoverage = {
  refs: { name: string; photo: string }[];
  risks: string[];
  suggestions: string[];
  capacity: number;
  used: number;
  actors: {
    id: string;
    name: string;
    photos: string[];
    manual: boolean;
    recommended: boolean;
    reason: string;
    suggestion: string;
  }[];
};

// Accept only the wardrobe's plain turntable labels. Unknown files, alternate
// costumes and posed publicity stills can be selected explicitly, never inferred
// as matching an actor's neutral head or body set.
function angleOf(role: Role, photo: string) {
  const label = role.photoLabels?.[photo];
  if (!label || colabOneDramaPhotoRisk(label)) return;
  const text = label
    .replace(/\.(png|jpe?g|webp)$/i, "")
    .replace(/(?:^|[/\\])\s*\d+[-_ ]+/g, "")
    .replaceAll(role.name + "-", "")
    .replace(/无道具|无遮挡|[-_ /\\\s]/g, "");
  const match =
    /^(头部|头像|肖像|全身)(?:环绕|转台)?向?(正面|[左右](?:前(?:45)?|侧(?:90)?|后45)|正背|背面|头顶俯视|正前仰视)[度°]?$/.exec(
      text,
    );
  if (!match) return;
  const angle = match[2].replace(/\d+/, "").replace("背面", "正背");
  return { photo, body: match[1] === "全身", angle };
}

type View = NonNullable<ReturnType<typeof angleOf>>;

// Only acknowledge a hand-picked costume portrait if its wardrobe label
// matches the primary one. It never enters the neutral auto-selection pool.
function pinnedAngle(
  role: Role,
  primary: string,
  photo: string,
): View | undefined {
  const name = role.photoLabels?.[primary] || "";
  const other = role.photoLabels?.[photo] || "";
  const prefix = name.match(/^(.+)-近半身肖像-[^/]+$/)?.[1];
  const side = other.match(/^(.+)-向([左右])前45度肖像-[^/]+$/);
  if (!prefix || !side || side[1] !== prefix || colabOneDramaPhotoRisk(other))
    return;
  return { photo, body: false, angle: side[2] + "前" };
}
type Need = { body: boolean; angles: string[]; description: string };

function staged(text: string) {
  return text
    .replace(/“[^”]*”|「[^」]*」|"[^"]*"/g, "")
    .replace(
      /(?:不要|不许|不准|不得|不能|不可|不用|禁止|避免|没有|不再|未|不|无|别)(?:发生|出现|相互|互相|再|要|突然|向[左右])?(?:转(?:过)?身|转(?:过)?头|回(?:过)?头|侧身|遮挡|横移|推拉|环绕|跟拍|逆光|抱起|攥紧|握紧|捏住|摆手)/g,
      "",
    )
    .replace(
      /\b(?:no|without|never|not)\s+(?:any\s+)?(?:turn\w*|occlusion|tracking|orbit\w*|backlight\w*)\b/gi,
      "",
    );
}

// Look only at visible action and the current camera. Dialogue, continuity
// notes and unapproved translations may describe a different instant.
function shotEvidence(s: Shot, roles: Role[]) {
  const rehearsal =
    s.motion?.enabled && s.motion.generated && s.stage?.use
      ? s.stage.notes
      : undefined;
  const clauses = staged(
    [s.desc, s.setup?.blocking, rehearsal?.movement, rehearsal?.beat].join(
      "。",
    ),
  )
    .split(
      /[，,。；;.!?！？]|(?:看向|望向|看着|望着|看见|看了|望了|注视|凝视|盯住|盯着|打量)/,
    )
    .map((text) => ({
      text,
      subjects: roles.filter((r) => r.name && text.includes(r.name)),
    }));
  const shot = staged(
    [
      s.frame,
      s.setup?.angle,
      s.setup?.composition,
      s.camera,
      s.setup?.cameraGuide,
      rehearsal?.camera,
    ].join(" "),
  );
  const light = staged(s.setup?.lighting || "");
  return (r: Role) => {
    const setup = s.setup;
    const participants = [setup?.initiator, setup?.recipient].filter(Boolean);
    const beat =
      !participants.length ||
      participants.includes(r.name) ||
      participants.includes("现场全员")
        ? setup?.blockingBeat
        : "";
    const action = clauses
      .filter((c) => !c.subjects.length || c.subjects.includes(r))
      .map((c) => c.text)
      .join(" ");
    const text = [action, beat, shot].join(" ");
    const turn =
      /转(?:过)?身|转(?:过)?头|转向[左右]|侧过脸|侧头|回(?:过)?头|回眸|扭头|回身|转脸|扭身|\b(?:turns?|turning|pivots?|looks? back)\b/i.test(
        text,
      );
    const profile =
      /侧脸|侧面|侧拍|侧身|侧影|[左右]侧90|[左右]前45|\bprofile\b/i.test(text);
    const rear =
      /背对镜头|背向镜头|背身|从背后|后方跟拍|主体身后|from behind|back to (?:the )?camera/i.test(
        text,
      );
    const backlight = /逆光|轮廓光|剪影|back[- ]?lit|backlight|rim light/i.test(
      text + " " + light,
    );
    const hidden =
      /遮挡|挡住.{0,3}脸|交错|擦肩|过肩|越肩|掩住|occlu|over[- ]the[- ]shoulder/i.test(
        text,
      );
    const contact =
      /抱起|抱住|横抱|公主抱|搀扶|揽住|接人保护|撞击脱身|踢击解围|相拥|扑倒|扑进|bridal carry|scoops? .{1,20} up|lifts? (?:her|him|performer)|embrace/i.test(
        text,
      );
    const handoff =
      /道具交接|递(?:给|过|出)|接(?:过|稳)|hand[- ]?off|hands? (?:her|him|over)/i.test(
        text,
      );
    const hands =
      handoff ||
      /攥(?:紧|住|着|拳)|握紧|捏(?:住|紧|起)|揪(?:紧|住)|抓(?:住|紧)|扣住|掐住|摆手|牵手|握手|握住.{0,6}手|取下.{0,6}簪|手指(?:收紧|蜷缩)|指尖(?:按|抚)|手部(?:特写|近景)|clench|grips? tightly/i.test(
        text,
      );
    const movement =
      /紧急避险|飞扑|奔跑|疾跑|飞奔|奔向|急转|闪身|下车|跳车|蹲下|弯腰|俯身|冲上|跪下|\b(?:runs?|running|kneels?|crouches?)\b/i.test(
        text,
      );
    const dynamic =
      /环绕|弧线|弧形|跟拍|跟移|跟摄|跟进|横移|移摄|平移|横摇|甩镜|推轨|拉轨|推拉|快速推|快速拉|同步后退|等速后退|摄影机垂直|orbit|dolly|tracking|arc shot|truck (?:left|right)/i.test(
        text,
      );
    const elevation = /仰拍|低机位|low angle/i.test(shot)
      ? "正前仰视"
      : /俯拍|高机位|high angle/i.test(shot)
        ? "头顶俯视"
        : "";
    const retake = setup?.retakeIssues?.split("、").includes("人物走样");
    const risks = [
      turn && "转身转头",
      profile && "侧面取景",
      rear && "背向镜头",
      backlight && "逆光",
      hidden && "前后遮挡",
      contact && "双人接触",
      hands && (handoff ? "手部交接" : "手部动作"),
      movement && "大幅动作",
      dynamic && "动态运镜",
      elevation && "俯仰机位",
      retake && "人物走样",
    ].filter((v): v is string => !!v);
    // A person's position in the frame and the side of the key light do not
    // indicate which way their face turns.
    const direction = text.match(
      /(?:向|往|朝|转向|面向|偏向)(?:画面)?([左右])|([左右])(?:前45|侧(?:脸|面|90)|转(?:头|身))|(?:turn\w*|fac\w*) (?:to (?:the )?)?(left|right)/i,
    );
    const side =
      direction?.[1] ||
      direction?.[2] ||
      (direction?.[3]?.toLowerCase() === "left"
        ? "左"
        : direction?.[3]
          ? "右"
          : "");
    const sides = side ? [side] : ["左", "右"];
    const threeQuarter = /[左右]前(?:方)?45|三分之四|three[- ]quarter/i.test(
      text,
    );
    const sideViews = (profileFirst: boolean) =>
      (profileFirst ? ["侧", "前"] : ["前", "侧"]).flatMap((a) =>
        sides.map((d) => d + a),
      );
    const profileFirst = !threeQuarter && (turn || profile);
    const angles = sideViews(profileFirst);
    const wide = /全景|全身|远景|wide shot|full body/i.test(s.frame);
    const body = contact || movement || hands || (wide && (dynamic || rear));
    const face =
      turn ||
      profile ||
      backlight ||
      hidden ||
      (dynamic && !wide) ||
      elevation ||
      retake;
    const needs: Need[] = [];
    if (body || rear)
      needs.push({
        body: true,
        // Leave the exact viewing angle for the face when both are needed.
        angles: rear
          ? ["正背", ...sides.map((d) => d + "后")]
          : face
            ? sideViews(!profileFirst)
            : angles,
        description: rear ? "背面全身照" : side + "侧面全身照",
      });
    if (face)
      needs.push({
        body: false,
        angles: elevation && !turn ? [elevation, ...angles] : angles,
        description:
          elevation && !turn
            ? elevation === "正前仰视"
              ? "仰视肖像"
              : "俯视肖像"
            : threeQuarter
              ? side + "前45度肖像"
              : side + "侧脸照",
      });
    return {
      risks,
      needs,
      priority: contact || turn || rear ? 2 : hands || movement ? 1 : 0,
    };
  };
}

function supplements(
  role: Role,
  primary: string,
  needs: Need[],
  reserved: Set<string>,
) {
  const first = angleOf(role, primary);
  if (!first || !needs.length) return [];
  const available = role.photos
    .filter((key) => !reserved.has(key))
    .map((key) => angleOf(role, key))
    .filter((v): v is View => !!v);
  const chosen = [first];
  const usedAngles = new Set(
    role.photos
      .filter((k) => reserved.has(k))
      .map((k) => angleOf(role, k)?.angle),
  );
  if (first.body && first.angle === "正面" && !needs.some((n) => !n.body)) {
    needs = [
      {
        body: false,
        angles: ["左前", "右前", "左侧", "右侧"],
        description: "侧脸照",
      },
    ];
  } else if (first.angle !== "正面") {
    needs = [
      { body: false, angles: ["正面"], description: "正面肖像" },
      ...needs,
    ];
  }
  for (const need of needs) {
    if (
      chosen.some((v) => v.body === need.body && need.angles.includes(v.angle))
    )
      continue;
    for (const angle of need.angles) {
      if (usedAngles.has(angle)) continue;
      const match = available.find(
        (v) => v.body === need.body && v.angle === angle,
      );
      if (match) {
        chosen.push(match);
        usedAngles.add(angle);
        break;
      }
    }
    if (chosen.length === 3) break;
  }
  return chosen.slice(1).map((v) => v.photo);
}

export function colabOneDramaRefSelection(
  s: Shot,
  roles: Role[],
  manual: string[][],
  capacity: number,
  composition: boolean,
  image?: string,
) {
  const used = new Set(
    [s.firstFrame, s.lastFrame, s.image, image].filter((k): k is string => !!k),
  );
  const reserved = new Set([...used, ...manual.flat()]);
  const evidence = shotEvidence(s, roles);
  const targets = roles.map(evidence);
  // A shared library image may appear in multiple role lists. Reserve pins
  // first, then let people with fewer options claim a likeness before extras.
  const candidates = roles.map((role, j) =>
    manual[j].length
      ? []
      : colabOneDramaAutoViews(s, role).filter((key) => !reserved.has(key)),
  );
  const primaries = new Map<number, string>();
  for (const j of roles
    .map((_, i) => i)
    .sort((a, b) => candidates[a].length - candidates[b].length)) {
    const key = candidates[j].find((k) => !reserved.has(k));
    if (!key) continue;
    primaries.set(j, key);
    reserved.add(key);
  }
  const guided = roles.map(
    (role, j) =>
      !manual[j].length &&
      !!s.autoPortraits &&
      targets[j].needs.length > 0 &&
      (composition || !!role.photoLabels),
  );
  const groups = roles.map((role, j) => {
    if (manual[j].length) return manual[j];
    const primary = primaries.get(j);
    if (!primary) return [];
    // Keep existing allocations for legacy takes and shots without risks.
    if (guided[j]) {
      return [
        primary,
        ...supplements(role, primary, targets[j].needs, reserved),
      ];
    }
    return composition
      ? [primary]
      : [primary, ...candidates[j].filter((k) => !reserved.has(k))];
  });
  const refs: { name: string; photo: string }[] = [];
  const selected = roles.map((): string[] => []);
  function take(j: number, i: number) {
    const key = groups[j][i];
    if (!key || used.has(key) || refs.length >= capacity) return;
    selected[j].push(key);
    refs.push({ name: roles[j].name, photo: key });
    used.add(key);
  }
  roles.forEach((_, j) => take(j, 0));
  for (const pinned of [true, false]) {
    const indices = groups
      .map((_, j) => j)
      .filter((j) => !!manual[j].length === pinned);
    if (!pinned && s.autoPortraits)
      indices.sort((a, b) => targets[b].priority - targets[a].priority);
    for (
      let i = 1;
      refs.length < capacity && indices.some((j) => groups[j].length > i);
      i++
    )
      for (const j of indices) take(j, i);
  }
  const actors = roles.map(({ id, name }, j) => {
    const photos = selected[j];
    const pinned = !!manual[j].length;
    const views = photos
      .map(
        (key) =>
          angleOf(roles[j], key) ??
          (pinned ? pinnedAngle(roles[j], photos[0], key) : undefined),
      )
      .filter((v): v is View => !!v);
    const missing = targets[j].needs.filter(
      (n) =>
        !views.some((v) => v.body === n.body && n.angles.includes(v.angle)),
    );
    let suggestion = "";
    if (pinned && photos.length < manual[j].length)
      suggestion = "指定图重复或超出名额，请调整选图";
    else if (!photos.length)
      suggestion =
        refs.length >= capacity
          ? "请减少其他指定图或拆镜"
          : "请补一张清晰定妆照";
    else if (missing.length) {
      const cue =
        refs.length >= capacity
          ? "名额已满，建议换入"
          : pinned
            ? "已手动指定，建议核对"
            : "建议补充";
      suggestion =
        cue + "同造型" + missing.map((n) => n.description).join("和");
    }
    const recommended = guided[j] && photos.length > 1;
    const reason = pinned
      ? "手动指定"
      : !photos.length
        ? "缺少定妆照"
        : recommended
          ? targets[j].risks.join("、")
          : "锁定角色身份";
    return {
      id,
      name,
      photos,
      manual: pinned,
      recommended,
      reason,
      suggestion,
    };
  });
  const coverage: ColabOneDramaRefCoverage = {
    refs,
    risks: [...new Set(targets.flatMap((t) => t.risks))],
    suggestions: actors
      .filter((a) => a.suggestion)
      .map((a) => a.name + "，" + a.suggestion),
    capacity,
    used: refs.length,
    actors,
  };
  const conflict = manual.some((keys, j) => selected[j].length < keys.length);
  return { refs, coverage, conflict };
}
