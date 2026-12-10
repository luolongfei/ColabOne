const REPO_PATTERN = /^[\w.-]+\/[\w.-]+$/;
const PART_PATTERN = /^[\w.-]+$/;

const HF_COLLECTION_URL_PATTERN =
  /^https?:\/\/(?:www\.)?(?:huggingface\.co|hf\.co)\/collections\/([\w.-]+)\/([\w.-]+)\/?(?:\?[^#]*)?(?:#.*)?$/i;

const HF_COLLECTION_SLUG_PATTERN =
  /^collections\/([\w.-]+)\/([\w.-]+)\/?$/i;

const HF_REPO_URL_PATTERN =
  /^https?:\/\/(?:www\.)?(?:huggingface\.co|hf\.co)\/([\w.-]+\/[\w.-]+)(?:\/(?:blob|resolve|tree)\/([^/?#]+)(?:\/([^?#]+))?)?\/?(?:\?[^#]*)?(?:#.*)?$/i;

const HF_RESERVED_NAMESPACES = new Set([
  "collections",
  "datasets",
  "spaces",
  "papers",
  "models",
  "docs",
  "settings",
  "organizations",
  "posts",
  "blog",
]);

export type ColabOneParsedHubQuery =
  | {
      kind: "collection";
      owner: string;
      slug: string;
      canonicalQuery: string;
      url: string;
    }
  | {
      kind: "repo";
      repo: string;
      preferredFile: string;
      fromUrl: boolean;
    }
  | {
      kind: "text";
      query: string;
    };

function isValidHubSegment(part: string): boolean {
  return PART_PATTERN.test(part) && part !== "." && part !== "..";
}

function safeDecodeURIComponent(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

export function buildColabOneCollectionURL(owner: string, slug: string): string {
  const cleanOwner = String(owner || "").trim();
  const cleanSlug = String(slug || "").trim();
  if (!isValidHubSegment(cleanOwner) || !isValidHubSegment(cleanSlug)) {
    return "https://huggingface.co/";
  }
  return `https://huggingface.co/collections/${encodeURIComponent(cleanOwner)}/${encodeURIComponent(cleanSlug)}`;
}

export function parseColabOneHubQuery(raw: string): ColabOneParsedHubQuery {
  const trimmed = String(raw || "").trim();
  if (!trimmed) {
    return { kind: "text", query: "" };
  }

  const colMatch =
    trimmed.match(HF_COLLECTION_URL_PATTERN) ||
    trimmed.match(HF_COLLECTION_SLUG_PATTERN);
  if (colMatch && colMatch[1] && colMatch[2]) {
    const owner = colMatch[1];
    const slug = colMatch[2];
    if (isValidHubSegment(owner) && isValidHubSegment(slug)) {
      return {
        kind: "collection",
        owner,
        slug,
        canonicalQuery: `collections/${owner}/${slug}`,
        url: buildColabOneCollectionURL(owner, slug),
      };
    }
  }

  const repoUrlMatch = trimmed.match(HF_REPO_URL_PATTERN);
  if (repoUrlMatch && repoUrlMatch[1]) {
    const [owner = "", name = ""] = repoUrlMatch[1].split("/");
    if (
      isValidHubSegment(owner) &&
      isValidHubSegment(name) &&
      !HF_RESERVED_NAMESPACES.has(owner.toLowerCase())
    ) {
      const candidateFile = repoUrlMatch[3]
        ? safeDecodeURIComponent(repoUrlMatch[3])
        : "";
      const lowFile = candidateFile.toLowerCase();
      const preferredFile =
        lowFile.endsWith(".gguf") || lowFile.endsWith(".safetensors")
          ? candidateFile
          : "";
      return {
        kind: "repo",
        repo: repoUrlMatch[1],
        preferredFile,
        fromUrl: true,
      };
    }
  }

  if (REPO_PATTERN.test(trimmed)) {
    const [owner = "", name = ""] = trimmed.split("/");
    if (
      isValidHubSegment(owner) &&
      isValidHubSegment(name) &&
      !HF_RESERVED_NAMESPACES.has(owner.toLowerCase())
    ) {
      return {
        kind: "repo",
        repo: trimmed,
        preferredFile: "",
        fromUrl: false,
      };
    }
  }

  return { kind: "text", query: trimmed };
}
