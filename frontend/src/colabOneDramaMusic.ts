import type {
  ColabOneDramaPlan,
  ColabOneDramaShot,
} from "./colabOneShortDrama";

export const colabOneDramaMusicLabels = {
  tender: "温情",
  suspense: "悬念",
  action: "动作",
  relief: "释然",
  playful: "轻喜",
  somber: "沉郁",
  wonder: "惊叹",
  neutral: "铺陈",
  silence: "留白",
} as const;

export type ColabOneDramaMusicMood = keyof typeof colabOneDramaMusicLabels;
export type ColabOneDramaMusic = {
  mood: ColabOneDramaMusicMood;
  intensity: number;
  brief?: string;
};
export type ColabOneDramaMusicCue = ColabOneDramaMusic & { start: number };
export type ColabOneDramaMusicPlan = {
  mode: "auto";
  cues: ColabOneDramaMusicCue[];
};

// The same validation applies to provider responses and portable project data.
// A bad optional brief must not spoil a usable cut or leak into a model prompt.
export function colabOneDramaMusic(
  value: unknown,
): ColabOneDramaMusic | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return;
  const { mood, intensity, brief } = value as Record<string, unknown>;
  if (
    typeof mood !== "string" ||
    !Object.hasOwn(colabOneDramaMusicLabels, mood) ||
    typeof intensity !== "number" ||
    !Number.isInteger(intensity) ||
    intensity < 1 ||
    intensity > 5
  )
    return;

  const result: ColabOneDramaMusic = {
    mood: mood as ColabOneDramaMusicMood,
    intensity,
  };
  if (
    mood !== "silence" &&
    typeof brief === "string" &&
    brief.length <= 200 &&
    /^[a-z0-9 ,.'()&+/-]+$/i.test(brief) &&
    /[a-z]/i.test(brief) &&
    !/\/\/|\b(?:sk-|Bearer )/i.test(brief)
  )
    result.brief = brief.trim();
  return result;
}

// Offline fallback for earlier cuts and manually written scenes. A rest is
// a deliberate scoring choice. A quiet set or an absent line is not a rest.
function infer(text: string): ColabOneDramaMusic | undefined {
  if (
    /笑场|捧腹|扑哧|噗嗤|忍俊不禁|打趣|调侃|搞笑|冷笑话|诙谐|滑稽|逗笑|喜剧|喜感|包袱|俏皮|comic|punchline|playful|giggle/i.test(
      text,
    )
  )
    return { mood: "playful", intensity: 2 };
  if (
    /松了?一口气|如释重负|终于安全|脱险|平复|释然|劫后余生|重获自由|转危为安|缓过神|喘息平|(?:歹徒|劫匪|敌人|对手).{0,7}(?:倒地|落网|被制服|被抓)|relie[fv]|out of danger/i.test(
      text,
    )
  )
    return { mood: "relief", intensity: 2 };
  if (
    /含泪|哽咽|遗憾|永别|道别|遗物|葬礼|悲伤|哭泣|悲痛|绝望|心碎|离世|孤独|沉重|悲凉|泪水|离别|grief|somber|mourning|heartbreak|sobbing/i.test(
      text,
    )
  )
    return { mood: "somber", intensity: 2 };
  if (
    /挟持|挟住|人质|潜伏|跟踪|屏息|不安|悬疑|悬念|紧张|诡异|恐惧|惊恐|威胁|倒计时|惊悚|暗处|黑影|险境|线索|秘密|hostage|suspense|uneasy|fearful|threat|\btense\b/i.test(
      text,
    )
  )
    return { mood: "suspense", intensity: 3 };
  if (
    /暗恋|告白|表白|我喜欢[你妳.…]|我爱你|(?:鲜花|花束|花|玫瑰|礼物).{0,4}送给?你|心动|拥吻|相拥|重逢|温馨|温柔|浪漫|深情|依偎|牵起.{0,5}手|求婚|爱意|怀抱|tender|romantic|in love|embrace|reunion/i.test(
      text,
    )
  )
    return { mood: "tender", intensity: 2 };
  if (
    /追逐|追击|狂奔|冲进|追赶|逃命|冲锋|交手|枪声|枪响|持枪|交火|连开.{0,2}枪|还击|开枪|爆炸|冲撞|踢中|搏斗|打斗|激战|枪战|追车|gunshot|gunfire|chase|explosion|combat|fight/i.test(
      text,
    )
  )
    return { mood: "action", intensity: 4 };
  if (
    /星河|奇迹|惊叹|震撼|不可思议|震惊|奇观|壮阔|惊奇|惊艳|惊喜|梦幻|wonder|awe\b|astonish|magical/i.test(
      text,
    )
  )
    return { mood: "wonder", intensity: 3 };
  if (/宁静|平静|恬静|日常|悠闲|惬意|peaceful|serene|tranquil/i.test(text))
    return { mood: "neutral", intensity: 1 };
}

function shotMood(shot: ColabOneDramaShot): ColabOneDramaMusic | undefined {
  const beat = shot.setup?.blockingBeat;
  if (beat === "踢击解围" || beat === "撞击脱身")
    return { mood: "action", intensity: 5 };
  if (beat === "紧急避险" || beat === "对切交火" || beat === "接人保护")
    return { mood: "action", intensity: 4 };
  const lines = shot.lines.map((l) => [l.mood, l.text].join(" ")).join(" ");
  return (
    infer([shot.title, shot.desc, lines, shot.setup?.blocking].join(" ")) ??
    infer([shot.sound, shot.scene].join(" "))
  );
}

export function colabOneDramaMusicPlan(
  plan: ColabOneDramaPlan,
): ColabOneDramaMusicPlan {
  const marks = plan.shots.map((s) => colabOneDramaMusic(s.music));
  // Automatic scoring always has a musical passage. A model returning
  // only rests is no more useful than a legacy storyboard without cues.
  if (marks.every((c) => c?.mood === "silence")) marks.fill(undefined);
  const inferred = plan.shots.map(shotMood);
  const hints = inferred.map((c, i) => marks[i] ?? c);
  // A mark added halfway through the cut should never score earlier shots.
  const theme: ColabOneDramaMusic = inferred.find(Boolean) ??
    infer([plan.title, plan.story, plan.style].join(" ")) ?? {
      mood: "neutral",
      intensity: 2,
    };
  const cues: ColabOneDramaMusicCue[] = [];
  let bed = theme;
  for (const [i, shot] of plan.shots.entries()) {
    // A brief reaction or insert between two matching beats doesn't
    // interrupt the theme unless the director specifically requests it.
    const insert =
      !marks[i] &&
      shot.seconds <= 3 &&
      (shot.kind === "reaction" || shot.kind === "cutaway") &&
      hints[i - 1]?.mood === bed.mood &&
      hints[i + 1]?.mood === bed.mood;
    const cue = insert ? bed : (hints[i] ?? bed);
    const last = cues.at(-1);
    // A change to the marked dynamics is meaningful even when the
    // instrument bed is unchanged. Keep inferred fluctuations together.
    if (
      last &&
      last.mood === cue.mood &&
      (!marks[i] ||
        (last.intensity === cue.intensity && last.brief === cue.brief) ||
        cue.mood === "silence")
    ) {
      if (!marks[last.start - 1])
        last.intensity = Math.max(last.intensity, cue.intensity);
    } else {
      cues.push({ ...cue, start: i + 1 });
    }
    // Resume the preceding motif after a rest unless a new one is given.
    if (cue.mood !== "silence") bed = cues[cues.length - 1];
  }
  return { mode: "auto", cues };
}
