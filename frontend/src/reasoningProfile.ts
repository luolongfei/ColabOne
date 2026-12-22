import type {
  ColabOneReasoningLevelDescriptor,
  ColabOneReasoningProfile,
  ColabOneReasoningProfilePreset,
} from "./types";

export interface ColabOneReasoningModelHint {
  id?: string;
  name?: string;
  repo?: string;
  files?: ReadonlyArray<{ path?: string; repo?: string }>;
}

export const COLABONE_REASONING_NUMERIC_MIN = 1;
export const COLABONE_REASONING_NUMERIC_MAX = 100;

const STANDARD_PRESETS = new Set([
  "auto",
  "none",
  "minimal",
  "low",
  "medium",
  "high",
  "xhigh",
  "max",
]);
const OFF_ALIASES = new Set(["none", "off", "disabled", "0"]);
const LEGACY_WIRE_SET = new Set(["auto", "none", "low", "medium", "high"]);
const DIGITS_ONLY_RE = /^[0-9]+$/;
const CUSTOM_EFFORT_RE = /^[a-z][a-z0-9._-]{0,31}$/;

const DEEPSEEK_V41_RE =
  /deepseek[-_.\s/]*v?4(?:[._-]1(?![0-9])|[-_.\s]*flash)|(?:^|[^a-z0-9])v4[._-]1[-_.\s]*flash(?=$|[^a-z0-9])/i;
const DEEPSEEK_V4_RE = /deepseek[-_.\s/]*v?4(?=$|[^a-z0-9])/i;
const DEEPSEEK_V3_THINKING_RE = /deepseek[-_.\s/]*v?3[._-][1-9](?![0-9])/i;
const DEEPSEEK_R1_RE =
  /deepseek[-_.\s/]*r1|(?:^|[^a-z0-9])(?:r1[-_.\s]*distill|qwq)(?=$|[^a-z0-9])/i;
const GPT_OSS_RE = /(?:^|[^a-z0-9])gpt[-_.\s/]*oss(?=$|[^a-z0-9])/i;
const MULTI_TIER_FAMILY_RE =
  /(?:^|[^a-z0-9])(?:qwen[-_.\s]*4|qwen[-_.\s]*3[._-]8|glm[-_.\s]*5|kimi[-_.\s]*k2(?:[._-]5|[-_.\s]*thinking)?|inkling[-_.\s]*2)(?=$|[^a-z0-9])/i;
const BINARY_THINKING_FAMILY_RE =
  /(?:^|[^a-z0-9])(?:qwen[-_.\s]*3(?:[._-][0-79])?|gemma[-_.\s]*4|glm[-_.\s]*4[._-][5-9]|minimax[-_.\s]*m2|nemotron[-_.\s]*3)(?=$|[^a-z0-9])/i;
const NON_THINKING_EXPLICIT_RE =
  /(?:^|[^a-z0-9])(?:llama[-_.\s]*[23](?:[._-]\d)?|mistral[-_.\s]*(?:7b|nemo|small[-_.\s]*24b)|mixtral|qwen[-_.\s]*2(?:[._-]5)?|gemma[-_.\s]*[23]|deepseek[-_.\s]*(?:v2|v3(?![._-][1-9])|coder))(?=$|[^a-z0-9])/i;
const QWEN3_INSTRUCT_ONLY_RE =
  /qwen[-_.\s]*3.*[-_.\s]instruct[-_.\s]*(?:25\d\d|26\d\d)/i;
const QWEN3_THINKING_ONLY_RE =
  /qwen[-_.\s]*3.*[-_.\s]thinking[-_.\s]*(?:25\d\d|26\d\d)/i;

const LEVEL_DESCRIPTIONS: Record<string, string> = {
  none: "No reasoning",
  minimal: "Minimal reasoning",
  low: "Light reasoning",
  medium: "Balanced reasoning",
  high: "Deep reasoning",
  xhigh: "Extra high reasoning",
  max: "Maximum reasoning",
};

export function colabOneReasoningEffortToInt(
  value: string | number | null | undefined,
): number | null {
  if (typeof value === "number") {
    if (
      Number.isInteger(value) &&
      value >= COLABONE_REASONING_NUMERIC_MIN &&
      value <= COLABONE_REASONING_NUMERIC_MAX
    ) {
      return value;
    }
    return null;
  }
  if (typeof value !== "string") return null;
  const cleaned = value.trim();
  if (!DIGITS_ONLY_RE.test(cleaned)) return null;
  const num = Number.parseInt(cleaned, 10);
  if (
    num >= COLABONE_REASONING_NUMERIC_MIN &&
    num <= COLABONE_REASONING_NUMERIC_MAX
  ) {
    return num;
  }
  return null;
}

export function parseColabOneReasoningEffort(
  raw: string | number | null | undefined,
  allowAuto = true,
): string | null {
  if (raw === null || raw === undefined) return null;
  if (typeof raw === "number") {
    if (!Number.isFinite(raw) || !Number.isInteger(raw)) return null;
    if (raw === 0) return "none";
    if (
      raw >= COLABONE_REASONING_NUMERIC_MIN &&
      raw <= COLABONE_REASONING_NUMERIC_MAX
    ) {
      return String(raw);
    }
    return null;
  }
  const cleaned = String(raw).trim().toLowerCase();
  if (!cleaned) return null;
  if (cleaned === "auto") return allowAuto ? "auto" : null;
  if (OFF_ALIASES.has(cleaned)) return "none";
  if (STANDARD_PRESETS.has(cleaned)) return cleaned;
  if (DIGITS_ONLY_RE.test(cleaned)) {
    const num = Number.parseInt(cleaned, 10);
    if (num === 0) return "none";
    if (
      num >= COLABONE_REASONING_NUMERIC_MIN &&
      num <= COLABONE_REASONING_NUMERIC_MAX
    ) {
      return String(num);
    }
    return null;
  }
  if (CUSTOM_EFFORT_RE.test(cleaned)) {
    return cleaned;
  }
  return null;
}

export function isColabOneLegacyWireEffort(value: string): boolean {
  return LEGACY_WIRE_SET.has(value);
}

export function colabOneLegacyWireEffort(value: string): string {
  const parsed = parseColabOneReasoningEffort(value, true);
  if (!parsed) return "high";
  if (LEGACY_WIRE_SET.has(parsed)) return parsed;
  if (parsed === "minimal") return "low";
  if (parsed === "xhigh" || parsed === "max") return "high";
  const num = colabOneReasoningEffortToInt(parsed);
  if (num !== null) {
    if (num <= 35) return "low";
    if (num <= 65) return "medium";
    return "high";
  }
  return "high";
}

export function colabOneEffortToCodexLevel(
  effort: string | null | undefined,
  fallback = "medium",
  profile?: Pick<ColabOneReasoningProfile, "supported_efforts"> | null,
): string {
  const parsed = parseColabOneReasoningEffort(effort, false);
  let candidate = fallback;
  if (parsed) {
    if (
      parsed === "none" ||
      parsed === "minimal" ||
      parsed === "low" ||
      parsed === "medium" ||
      parsed === "high" ||
      parsed === "xhigh"
    ) {
      candidate = parsed;
    } else if (parsed === "max" || parsed === "ultra" || parsed === "persistent") {
      candidate = "xhigh";
    } else {
      const num = colabOneReasoningEffortToInt(parsed);
      if (num !== null) {
        if (num <= 20) candidate = "minimal";
        else if (num <= 45) candidate = "low";
        else if (num <= 68) candidate = "medium";
        else if (num <= 88) candidate = "high";
        else candidate = "xhigh";
      } else {
        candidate = "high";
      }
    }
  }
  if (!profile?.supported_efforts?.length) return candidate;
  const codexAllowed = new Set([
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
  ]);
  const supported = profile.supported_efforts.filter((s) => codexAllowed.has(s));
  if (supported.length === 0 || supported.includes(candidate)) return candidate;
  const pref =
    candidate === "none"
      ? ["minimal", "low", "medium", "high", "xhigh"]
      : candidate === "medium"
        ? ["high", "low", "xhigh", "minimal"]
        : candidate === "minimal" || candidate === "low"
          ? ["low", "minimal", "medium", "high", "xhigh"]
          : ["high", "xhigh", "medium", "low", "minimal"];
  for (const tier of pref) {
    if (supported.includes(tier)) return tier;
  }
  return supported[0];
}

function buildLevels(efforts: string[]): ColabOneReasoningLevelDescriptor[] {
  const seen = new Set<string>();
  const out: ColabOneReasoningLevelDescriptor[] = [];
  for (const eff of efforts) {
    if (seen.has(eff)) continue;
    seen.add(eff);
    out.push({
      effort: eff,
      description: LEVEL_DESCRIPTIONS[eff] || `Reasoning effort: ${eff}`,
    });
  }
  return out;
}

export function resolveColabOneReasoningProfile(
  model?: ColabOneReasoningModelHint | null,
  remoteProfile?: ColabOneReasoningProfile | null,
): ColabOneReasoningProfile {
  const remoteMatchesModel =
    !!model &&
    !!remoteProfile &&
    typeof remoteProfile.mode === "string" &&
    Array.isArray(remoteProfile.presets) &&
    remoteProfile.presets.length > 0 &&
    (!remoteProfile.model_id || !model.id || remoteProfile.model_id === model.id);
  if (remoteMatchesModel && remoteProfile) {
    return remoteProfile;
  }

  const parts = [
    model?.id || "",
    model?.name || "",
    model?.repo || "",
    ...(model?.files || []).slice(0, 4).flatMap((f) => [f.repo || "", f.path || ""]),
  ];
  const haystack = parts.filter(Boolean).join(" ");
  const modelLabel = (model?.name || model?.id || model?.repo || "").trim().slice(0, 80);

  let family = "generic";
  let mode: ColabOneReasoningProfile["mode"] = "generic";
  let supportsDisable = true;
  let supportsNumeric = true;
  let numericDefault = 75;
  let defaultEffort = "medium";
  let rejectsMedium = false;
  let presets: ColabOneReasoningProfilePreset[] = [
    { value: "auto" },
    { value: "none" },
    { value: "low" },
    { value: "medium" },
    { value: "high" },
    { value: "max" },
  ];
  let supportedEfforts = ["none", "low", "medium", "high", "xhigh"];

  if (haystack && DEEPSEEK_V41_RE.test(haystack)) {
    family = "deepseek-v4.1";
    mode = "numeric";
    supportsDisable = true;
    supportsNumeric = true;
    numericDefault = 75;
    defaultEffort = "high";
    rejectsMedium = true;
    presets = [
      { value: "auto" },
      { value: "none" },
      { value: "low", numeric: 50 },
      { value: "high", numeric: 75 },
      { value: "max", numeric: 100 },
    ];
    supportedEfforts = ["none", "low", "high", "xhigh", "max"];
  } else if (haystack && GPT_OSS_RE.test(haystack)) {
    family = "gpt-oss";
    mode = "multi_tier";
    supportsDisable = false;
    supportsNumeric = false;
    defaultEffort = "medium";
    presets = [
      { value: "auto" },
      { value: "low" },
      { value: "medium" },
      { value: "high" },
    ];
    supportedEfforts = ["low", "medium", "high"];
  } else if (
    haystack &&
    (DEEPSEEK_R1_RE.test(haystack) || QWEN3_THINKING_ONLY_RE.test(haystack))
  ) {
    family = /r1/i.test(haystack) ? "deepseek-r1" : "thinking-only";
    mode = "fixed_on";
    supportsDisable = false;
    supportsNumeric = false;
    defaultEffort = "high";
  } else if (haystack && QWEN3_INSTRUCT_ONLY_RE.test(haystack)) {
    family = "qwen3-instruct";
    mode = "none_native";
    supportsDisable = false;
    supportsNumeric = false;
    defaultEffort = "none";
  } else if (
    haystack &&
    (DEEPSEEK_V4_RE.test(haystack) || MULTI_TIER_FAMILY_RE.test(haystack))
  ) {
    const low = haystack.toLowerCase();
    family = low.includes("qwen")
      ? "qwen4"
      : low.includes("glm")
        ? "glm-5"
        : low.includes("kimi")
          ? "kimi-k2"
          : low.includes("inkling")
            ? "inkling-2"
            : "deepseek-v4";
    mode = "multi_tier";
    supportsDisable = true;
    supportsNumeric = false;
    defaultEffort = "high";
    supportedEfforts = ["none", "low", "medium", "high", "xhigh", "max"];
  } else if (
    haystack &&
    (DEEPSEEK_V3_THINKING_RE.test(haystack) || BINARY_THINKING_FAMILY_RE.test(haystack))
  ) {
    const low = haystack.toLowerCase();
    family = low.includes("deepseek")
      ? "deepseek-v3-thinking"
      : low.includes("gemma")
        ? "gemma-4"
        : low.includes("qwen")
          ? "qwen3"
          : "binary-thinking";
    mode = "binary";
    supportsDisable = true;
    supportsNumeric = false;
    defaultEffort = "high";
    presets = [
      { value: "auto" },
      { value: "none" },
      { value: "high", label_kind: "on" },
    ];
    supportedEfforts = ["none", "high"];
  } else if (haystack && NON_THINKING_EXPLICIT_RE.test(haystack)) {
    family = "non-reasoning";
    mode = "none_native";
    supportsDisable = false;
    supportsNumeric = false;
    defaultEffort = "none";
  }

  return {
    model_id: (model?.id || "").trim(),
    family,
    mode,
    source: family === "generic" ? "generic" : "model_family",
    supports_disable: supportsDisable,
    supports_numeric: supportsNumeric,
    numeric_min: COLABONE_REASONING_NUMERIC_MIN,
    numeric_max: COLABONE_REASONING_NUMERIC_MAX,
    numeric_default: numericDefault,
    default_effort: defaultEffort,
    presets,
    supported_efforts: supportedEfforts,
    supported_reasoning_levels: buildLevels(supportedEfforts),
    template_effort_key: "reasoning_effort",
    template_toggle_key: "enable_thinking",
    rejects_medium: rejectsMedium,
    model_label: modelLabel,
  };
}

export interface ColabOneAdaptedWirePreview {
  kind:
    | "auto"
    | "off"
    | "numeric_exact"
    | "numeric_mapped"
    | "binary_on"
    | "tier_mapped"
    | "custom_passthrough"
    | "fixed_on_notice"
    | "none_native_notice";
  wireExpr: string;
  mappedValue: string;
}

const NUMERIC_TIER_MAP: Record<string, number> = {
  minimal: 25,
  low: 50,
  medium: 62,
  high: 75,
  xhigh: 90,
  max: 100,
  ultra: 100,
  persistent: 100,
};

function numericToTier(num: number): string {
  if (num <= 20) return "minimal";
  if (num <= 45) return "low";
  if (num <= 68) return "medium";
  if (num <= 88) return "high";
  return "max";
}

export function describeColabOneAdaptedWire(
  effort: string,
  profile: ColabOneReasoningProfile,
): ColabOneAdaptedWirePreview {
  const parsed = parseColabOneReasoningEffort(effort, true) || "high";
  if (parsed === "auto") {
    return { kind: "auto", wireExpr: "", mappedValue: "" };
  }
  if (profile.mode === "fixed_on") {
    return { kind: "fixed_on_notice", wireExpr: "", mappedValue: parsed };
  }
  if (profile.mode === "none_native") {
    return { kind: "none_native_notice", wireExpr: "", mappedValue: parsed };
  }
  const effortKey = profile.template_effort_key || "reasoning_effort";
  const toggleKey = profile.template_toggle_key || "enable_thinking";
  const num = colabOneReasoningEffortToInt(parsed);

  if (parsed === "none") {
    if (profile.mode === "multi_tier" && !profile.supports_disable) {
      return {
        kind: "tier_mapped",
        wireExpr: `${effortKey} = "low"`,
        mappedValue: "low",
      };
    }
    return {
      kind: "off",
      wireExpr: `${toggleKey} = false`,
      mappedValue: "none",
    };
  }

  if (profile.mode === "numeric") {
    if (num !== null) {
      return {
        kind: "numeric_exact",
        wireExpr: `${effortKey} = ${num}`,
        mappedValue: String(num),
      };
    }
    const mappedNum = NUMERIC_TIER_MAP[parsed];
    if (mappedNum !== undefined) {
      return {
        kind: "numeric_mapped",
        wireExpr: `${effortKey} = ${mappedNum}`,
        mappedValue: String(mappedNum),
      };
    }
    return {
      kind: "custom_passthrough",
      wireExpr: `${effortKey} = "${parsed}"`,
      mappedValue: parsed,
    };
  }

  if (profile.mode === "binary") {
    return {
      kind: "binary_on",
      wireExpr: `${toggleKey} = true`,
      mappedValue: "true",
    };
  }

  if (profile.mode === "multi_tier") {
    const supported = (profile.supported_efforts || []).filter((s) => s !== "none");
    let mapped = num !== null ? numericToTier(num) : parsed;
    if (supported.length > 0 && !supported.includes(mapped)) {
      if ((mapped === "max" || mapped === "xhigh") && supported.includes("max")) {
        mapped = "max";
      } else if ((mapped === "max" || mapped === "xhigh") && supported.includes("high")) {
        mapped = "high";
      } else if (mapped === "minimal" && supported.includes("low")) {
        mapped = "low";
      }
    }
    if (mapped !== parsed) {
      return {
        kind: "tier_mapped",
        wireExpr: `${effortKey} = "${mapped}"`,
        mappedValue: mapped,
      };
    }
    return {
      kind: "custom_passthrough",
      wireExpr: `${effortKey} = "${mapped}"`,
      mappedValue: mapped,
    };
  }

  if (num !== null) {
    return {
      kind: "numeric_exact",
      wireExpr: `${effortKey} = ${num}`,
      mappedValue: String(num),
    };
  }
  return {
    kind: "custom_passthrough",
    wireExpr: `${effortKey} = "${parsed}"`,
    mappedValue: parsed,
  };
}
