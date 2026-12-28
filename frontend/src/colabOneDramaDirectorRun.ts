import {
  colabOneDramaBeatRange,
  colabOneDramaMotionBeat,
} from "./colabOneDramaMotion";
import { colabOneDramaMusic } from "./colabOneDramaMusic";
import {
  colabOneDramaSnapshot,
  colabOneDramaCast,
  colabOneDramaDirection,
  type ColabOneDramaProject,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaAction,
  colabOneDramaFixOptions,
  colabOneDramaActionFix,
} from "./colabOneDramaAction";
import { colabOneDramaDirectionInput } from "./colabOneDramaDirection";
import {
  colabOneDramaEvidence,
  colabOneDramaHandContact,
} from "./colabOneDramaEvidence";
import { colabOneDramaRetakePlan } from "./colabOneDramaRetakes";
import {
  colabOneDramaDirectorPlan,
  colabOneDramaDirectorInput,
} from "./colabOneDramaDirectorPlan";

export type ColabOneDirectorReport = {
  index: number;
  title: string;
  verdict: "pass" | "uncertain" | "retake";
  seconds: number;
  reason: string;
  issues: string[];
  fix: string;
};
export type ColabOneDirectorSession = {
  messages: { role: "director" | "user"; text: string }[];
  criteria: Record<string, string>;
  task?: string;
  reports: ColabOneDirectorReport[];
};
export type ColabOneDirectorMode = "plan" | "draft" | "review";
export type ColabOneDirectorRun = {
  project: ColabOneDramaProject;
  signal: AbortSignal;
  status: (text: string) => void;
  cast: (plan: ColabOneDramaPlan, wish: string) => Promise<void>;
  commit: (plan: ColabOneDramaPlan) => void;
  rehearse?: () => Promise<{
    generated: number;
    skipped: number;
    pending: number[];
  }>;
  request: (
    mode: "director" | "direction" | "review",
    input: unknown,
    images?: string[],
  ) => Promise<Record<string, unknown>>;
  // Draft only. Film production, storage and cancellation belong to the host.
  render: (replacements?: {
    plan: ColabOneDramaPlan;
    indices: number[];
  }) => Promise<string>;
  existing: () => Promise<{ task: string; remixed?: boolean } | undefined>;
  media: (task: string) => Promise<{ url: string; release: () => void }>;
};

// Compare against the preceding performance, even when an insert briefly
// leaves the scene. A title card or a new scene breaks this dependency.
function previousPerformance(shots: ColabOneDramaShot[], i: number) {
  const current = shots[i];
  if (current.kind === "card" || current.kind === "cutaway") return;
  const scene = current.scene.trim();
  let before = i - 1;
  while (before >= 0 && shots[before].kind === "cutaway") before--;
  if (
    before < 0 ||
    shots[before].kind === "card" ||
    shots[before].scene.trim() !== scene ||
    (!scene && before !== i - 1)
  )
    return;
  return before;
}

export function colabOneDirectorObservation(
  plan: ColabOneDramaPlan,
  i: number,
  criteria: string,
  wish: string,
  times: number[],
  comparison?: { index: number; side: "left" | "top" },
) {
  const shot = plan.shots[i];
  const cast = colabOneDramaCast(shot);
  const range = colabOneDramaBeatRange(shot);
  const prior = comparison && plan.shots[comparison.index];
  return {
    wish,
    times,
    criteria,
    ...(comparison &&
      prior && {
        previousShot: {
          number: comparison.index + 1,
          side: comparison.side,
          scene: prior.scene,
          description: prior.desc,
          continuity: prior.continuity,
          props: prior.setup?.propContinuity || prior.setup?.props,
        },
      }),
    shot: {
      number: i + 1,
      title: shot.title,
      seconds: shot.seconds,
      scene: shot.scene,
      description: shot.desc,
      framing: shot.frame,
      camera: shot.camera,
      continuity: shot.continuity,
      blocking: shot.setup?.blocking,
      beat: colabOneDramaMotionBeat(shot)?.name,
      ...(colabOneDramaHandContact(shot, criteria) && { handContact: true }),
      ...(range && {
        plannedActionSeconds: range.map((t) =>
          Number(((shot.seconds * t) / 100).toFixed(2)),
        ),
        phases: colabOneDramaMotionBeat(shot)?.parts,
      }),
      props: shot.setup?.propContinuity || shot.setup?.props,
      pace: colabOneDramaAction(shot).pace,
      offscreen: !!shot.excludeCast,
      cast: shot.excludeCast
        ? []
        : plan.roles
            .filter((r) => cast.includes(r.id))
            .map((r) => ({ name: r.name, appearance: r.intro.slice(0, 350) })),
      lines: shot.lines.map((l) => ({
        ...(l.delivery && l.delivery !== "dialogue" && { delivery: l.delivery }),
        speaker: l.delivery === "narration"
          ? "Narrator"
          : plan.roles.find((r) => r.id === l.who)?.name,
        text: l.text,
      })),
    },
  };
}
function evidenceReport(
  index: number,
  shot: ColabOneDramaShot,
  times: number[],
  result: Record<string, unknown>,
): ColabOneDirectorReport {
  const { verdict, frame, reason, fix } = result;
  const issues = colabOneDramaFixOptions.filter(
    (v) => Array.isArray(result.issues) && result.issues.includes(v),
  );
  if (
    (verdict !== "pass" && verdict !== "retake" && verdict !== "uncertain") ||
    typeof reason !== "string" ||
    !reason.trim() ||
    typeof frame !== "number" ||
    !Number.isInteger(frame) ||
    frame < 1 ||
    frame > times.length ||
    (verdict === "retake" &&
      (!issues.length || typeof fix !== "string" || !fix.trim()))
  ) {
    throw new Error("缺少有效的画面判断或抽帧时间，本镜尚未通过审片。");
  }
  return {
    index,
    title: shot.title || "镜头 " + (index + 1),
    seconds: times[frame - 1],
    reason: reason.slice(0, 240),
    verdict,
    issues: verdict === "retake" ? issues : [],
    fix: verdict === "retake" ? String(fix).slice(0, 180) : "",
  };
}
export function colabOneDirectorMessage(
  session: ColabOneDirectorSession,
  text: string,
  role: "user" | "director" = "director",
) {
  session.messages.push({ role, text: text.slice(0, 1500) });
  if (session.messages.length > 40)
    session.messages.splice(0, session.messages.length - 40);
}
export async function colabOneRunDramaDirector(
  host: ColabOneDirectorRun,
  wish: string,
  mode: ColabOneDirectorMode,
  autoRetake = false,
) {
  const { signal, project, status } = host;
  const check = () => signal.throwIfAborted();
  check();
  project.director ??= { messages: [], criteria: {}, reports: [] };
  const session = project.director;
  const say = (s: string) => colabOneDirectorMessage(session, s);
  const request = async (
    ...args: Parameters<ColabOneDirectorRun["request"]>
  ) => {
    check();
    const response = await host.request(...args);
    check();
    return response;
  };
  const target =
    wish.trim() || (!project.shots.length ? project.story.trim() : "");
  if (target) colabOneDirectorMessage(session, target, "user");
  if (mode !== "review" && target) {
    status("正在核对选角和分镜");
    const plan = colabOneDramaSnapshot(project);
    await host.cast(plan, target);
    check();
    if (!plan.story.trim()) plan.story = target;
    const input = colabOneDramaDirectorInput(plan, target, session.messages);
    const result = await request("director", input);
    const arranged = colabOneDramaDirectorPlan(plan, result);
    const previous = new Map(plan.shots.map((s) => [s.id, s]));
    for (const sh of arranged.plan.shots)
      if (
        !arranged.criteria[sh.id] &&
        session.criteria[sh.id] &&
        JSON.stringify({ ...previous.get(sh.id), music: undefined }) ===
          JSON.stringify({ ...sh, music: undefined })
      )
        arranged.criteria[sh.id] = session.criteria[sh.id];
    host.commit(arranged.plan);
    session.criteria = arranged.criteria;
    say(arranged.reply);
  }
  if (!project.shots.length) throw new Error("写几句拍摄要求，或先粘贴剧本。");
  const prepare = async (
    plan: ColabOneDramaPlan,
    indices: number[],
    repairs: ColabOneDirectorReport[] = [],
  ) => {
    for (const i of indices) {
      const shot = plan.shots[i],
        report = repairs.find((r) => r.index === i);
      if (
        shot.locked ||
        shot.kind === "card" ||
        (!report && colabOneDramaDirection(shot, plan))
      )
        continue;
      status("正在细化第 " + (i + 1) + " 镜的摄影和表演");
      const result = await request("direction", {
        ...colabOneDramaDirectionInput(plan, shot),
        ...(report
          ? { review_fix: report.fix, review_time: report.seconds }
          : {}),
      });
      const notes = colabOneDramaDirection(shot, plan, result.direction);
      if (!notes)
        throw new Error(
          "第 " + (i + 1) + " 镜的英文指令不完整。已保留当前工程。",
        );
      (shot.setup ??= {}).pace ||= "自动";
      shot.direction = notes;
      shot.music ??= colabOneDramaMusic(result.music);
    }
  };
  const rehearse = async () => {
    if (!host.rehearse) return false;
    const { generated, skipped, pending } = await host.rehearse();
    check();
    if (generated || pending.length || skipped)
      say(
        "白模预演 · 本次生成 " +
          generated +
          " 镜，跳过 " +
          skipped +
          " 镜。" +
          (pending.length
            ? "第 " +
              pending.map((i) => i + 1).join("、") +
              " 镜待确认。请预览后确认使用或跳过，再拍初剪。"
            : ""),
      );
    return !!pending.length;
  };
  if (mode === "plan") {
    if (!target) {
      const plan = colabOneDramaSnapshot(project);
      await prepare(
        plan,
        plan.shots.map((_, i) => i),
      );
      check();
      host.commit(plan);
      say("已检查现有分镜，补全未锁定镜头的摄影指令，保留原台词和选角。");
    }
    await rehearse();
    return;
  }
  const existing = await host.existing();
  let task = existing?.task;
  check();
  if (!task) {
    if (mode === "review") throw new Error("请先拍摄当前分镜的初剪。");
    const plan = colabOneDramaSnapshot(project);
    await prepare(
      plan,
      plan.shots.map((_, i) => i),
    );
    check();
    if (JSON.stringify(plan) !== JSON.stringify(colabOneDramaSnapshot(project)))
      host.commit(plan);
    if (await rehearse()) return;
    task = await host.render();
    check();
  }
  const review = async (id: string, changed?: number[]) => {
    const plan = colabOneDramaSnapshot(project);
    const previous = plan.shots.map((_, i) =>
      previousPerformance(plan.shots, i),
    );
    const ends: number[] = [];
    const indices: number[] = [];
    for (const [i, shot] of plan.shots.entries()) {
      ends.push((ends[i - 1] ?? 0) + shot.seconds);
      const before = previous[i];
      // A new take invalidates its own report and only the comparisons
      // that used its closing frame. Never add these neighbours to render().
      if (
        shot.kind !== "card" &&
        (!changed ||
          changed.includes(i) ||
          (before !== undefined && changed.includes(before)))
      )
        indices.push(i);
    }
    status("正在读取初剪画面");
    const media = await host.media(id);
    try {
      check();
      if (!changed) session.reports = [];
      else
        session.reports = session.reports.filter(
          (r) => !indices.includes(r.index),
        );
      session.task = id;
      for (const [n, index] of indices.entries()) {
        check();
        const shot = plan.shots[index];
        const start = ends[index - 1] ?? 0;
        const before = previous[index];
        status(
          (changed ? "复审" : "审片") +
            " · 第 " +
            (index + 1) +
            " 镜 · " +
            (n + 1) +
            "/" +
            indices.length,
        );
        const action = colabOneDramaAction(shot);
        const criteria = session.criteria[shot.id] || "";
        const { images, times, previousSide } = await colabOneDramaEvidence(
          media.url,
          start,
          shot.seconds,
          action.pace === "迅速" || !!colabOneDramaMotionBeat(shot),
          signal,
          colabOneDramaBeatRange(shot),
          before === undefined ? undefined : ends[before],
          colabOneDramaHandContact(shot, criteria),
        );
        const result = await request(
          "review",
          colabOneDirectorObservation(
            plan,
            index,
            criteria,
            target,
            times,
            before !== undefined && previousSide
              ? { index: before, side: previousSide }
              : undefined,
          ),
          images,
        );
        const report = evidenceReport(index, shot, times, result);
        session.reports.push(report);
      }
      session.reports.sort((a, b) => a.index - b.index);
    } finally {
      media.release();
    }
  };
  await review(task);
  check();
  if (autoRetake && mode === "draft" && !existing?.remixed) {
    const repairs = session.reports.filter((r) => {
      const sh = project.shots[r.index];
      return (
        r.verdict === "retake" &&
        sh &&
        !sh.locked &&
        !sh.review &&
        sh.kind !== "card" &&
        sh.take < 999
      );
    });
    if (repairs.length) {
      const next = colabOneDramaSnapshot(project);
      const indices = repairs.map((r) => r.index);
      for (const r of repairs) {
        colabOneDramaRetakePlan(next, r.index);
        colabOneDramaActionFix(next.shots[r.index], r.issues);
      }
      await prepare(next, indices, repairs);
      check();
      say(
        "发现 " +
          indices.length +
          " 个可确认的问题镜头，正在按画面证据补拍一轮。",
      );
      const updated = await host.render({ plan: next, indices });
      check();
      await review(updated, indices);
      check();
    }
  }
  const count = (value: string) =>
    session.reports.filter((r) => r.verdict === value).length;
  say(
    session.reports.length
      ? "已看过 " +
          session.reports.length +
          " 镜的抽帧，" +
          count("pass") +
          " 镜通过，" +
          count("retake") +
          " 镜建议重拍，" +
          count("uncertain") +
          " 镜待确认。可点意见回看原片，台词和声音请以回放为准。"
      : "当前初剪只有字幕卡，没有需要审看的画面。",
  );
}
