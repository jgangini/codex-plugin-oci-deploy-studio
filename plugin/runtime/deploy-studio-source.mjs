import { readFile } from "node:fs/promises";
import { sharedCache, waitForSource } from "./release-cache.mjs";

const catalogPath = new URL("../references/deployment-projects.json", import.meta.url);
const githubApi = "https://api.github.com/repos/";
const githubRaw = "https://raw.githubusercontent.com/";
const maxBytes = 1024 * 1024;
const projectId = /^[a-z0-9][a-z0-9-]{0,79}$/;
const revision = /^[a-f0-9]{40}$/;
const tag = /^[a-z0-9][a-z0-9._-]{0,127}$/i;
const githubRepository = /^https:\/\/github\.com\/([a-z\d][a-z\d-]*\/[a-z\d][\w.-]*)$/i;
const throttled = () => fail("GitHub reached its request limit for Deploy Studio. Try again later.", 429);
export class DeployStudioSourceError extends Error {
  constructor(message, status = 502) {
    super(message);
    this.status = status;
  }
}

const fail = (message, status) => new DeployStudioSourceError(message, status);

function publicText(value, max) {
  return typeof value === "string" && value.trim().length > 0 && value.length <= max &&
    !/[\x00-\x1f]|ocid1\.|-----BEGIN |\b(?:key_file|password|pass_phrase)\s*[=:]/i.test(value);
}

async function readJson(response) {
  if (!response.body) throw fail("GitHub did not return a Deploy Studio source.");
  const reader = response.body.getReader();
  const chunks = [];
  let bytes = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return JSON.parse(Buffer.concat(chunks).toString("utf8"));
      bytes += value.length;
      if (bytes > maxBytes) {
        await reader.cancel();
        throw fail("The Deploy Studio source is too large.");
      }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
}

export function createDeployStudioSource({
  fetchGitHub = fetch,
  readCatalog = async () => JSON.parse(await readFile(catalogPath, "utf8")),
  now = Date.now,
} = {}) {
  const releaseCache = sharedCache(60_000, now);
  const manifestCache = sharedCache(30 * 60_000, now);
  const blockedUntil = new Map();

  async function get(url, signal, missing) {
    const origin = new URL(url).origin;
    if (blockedUntil.get(origin) > now()) throw throttled();
    try {
      const timeout = AbortSignal.timeout(25_000);
      const response = await fetchGitHub(url, {
        headers: { Accept: "application/json" },
        redirect: "error",
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      });
      if (!response.ok) {
        const exhausted = response.headers.get("x-ratelimit-remaining") === "0";
        const retryAfter = response.headers.get("retry-after");
        const secondary = response.status === 403 && !exhausted && !retryAfter
          && /secondary rate limit/i.test((await readJson(response).catch(() => null))?.message ?? "");
        if (!response.bodyUsed) await response.body?.cancel();
        if (response.status === 429 || (response.status === 403 && (exhausted || retryAfter || secondary))) {
          const time = now();
          const retry = /^\d+$/.test(retryAfter ?? "") ? time + Number(retryAfter) * 1000 : NaN;
          const resetHeader = response.headers.get("x-ratelimit-reset");
          const reset = exhausted && /^\d+$/.test(resetHeader ?? "") ? Number(resetHeader) * 1000 : NaN;
          const deadline = Math.max(...[retry, reset].filter(value => Number.isSafeInteger(value) && value > time));
          blockedUntil.set(origin, Math.max(blockedUntil.get(origin) ?? 0,
            Number.isFinite(deadline) ? deadline : time + 60_000));
          throw throttled();
        }
        if (response.status === 404 && missing) throw fail(missing, 404);
        throw fail("GitHub could not load the Deploy Studio source.");
      }
      return await readJson(response);
    } catch (error) {
      if (error instanceof DeployStudioSourceError) throw error;
      throw fail("GitHub could not load the Deploy Studio source.");
    }
  }

  async function projects() {
    const missing = "The installed OCI Deploy Studio plugin does not provide a valid project catalog.";
    const result = await Promise.resolve().then(readCatalog).catch(() => { throw fail(missing); });
    if (!Array.isArray(result?.items) || !result.items.length || result.items.length > 250) throw fail(missing);
    const seen = new Set();
    return result.items.map(item => {
      if (typeof item?.id !== "string" || !projectId.test(item.id) || seen.has(item.id) ||
          !publicText(item.title, 120) || typeof item.repository !== "string" || !githubRepository.test(item.repository)) throw fail(missing);
      const { id, title, repository, summary } = item;
      seen.add(id);
      return { id, title, repository, ...(publicText(summary, 512) && { summary }) };
    });
  }

  async function commitForTag(api, releaseTag, signal) {
    const response = await get(api + "/git/ref/tags/" + encodeURIComponent(releaseTag), signal, "GitHub could not find the release tag.");
    const invalid = "GitHub did not resolve the release tag to a valid commit.";
    if (response?.ref !== "refs/tags/" + releaseTag) throw fail(invalid);
    let target = response.object;
    for (let depth = 0; depth < 6; depth++) {
      if (typeof target?.sha !== "string" || !revision.test(target.sha)) throw fail(invalid);
      if (target.type === "commit") return target.sha;
      if (target.type !== "tag" || depth === 5) break;
      target = (await get(api + "/git/tags/" + target.sha, signal))?.object;
    }
    throw fail(invalid);
  }

  async function resolve(project, ref) {
    const slug = githubRepository.exec(project.repository)[1];
    const api = githubApi + slug;
    const request = AbortSignal.timeout(25_000);
    const release = await get(api + (ref ? "/releases/tags/" + encodeURIComponent(ref) : "/releases/latest"),
      request, "GitHub does not have a published release for the selected project or tag.");
    const releaseTag = release?.tag_name;
    if (typeof releaseTag !== "string" || !tag.test(releaseTag) || (ref && releaseTag !== ref) ||
        release.draft !== false || release.prerelease !== false) {
      throw fail("GitHub did not return a stable published release.");
    }
    const sha = await commitForTag(api, releaseTag, request);
    return manifestView(project, releaseTag, sha);
  }

  async function manifestView(project, releaseTag, sha) {
    const slug = githubRepository.exec(project.repository)[1];
    const { manifest, groups } = await manifestCache(JSON.stringify([project.id, slug, sha]), async () => {
      const manifest = await get(githubRaw + slug + "/" + sha + "/terraform/deploy-studio.json",
        AbortSignal.timeout(25_000), "This release does not include a Deploy Studio manifest.");
      if (manifest?.project_id !== project.id || manifest.schema_version !== 2 || manifest.execution_source !== "oci_resource_manager") {
        throw fail("The Deploy Studio manifest is incompatible with the selected project.");
      }
      return { manifest, groups: projectGroups(manifest.form) };
    });
    const view = { project, tag: releaseTag, sha, groups };
    Object.defineProperty(view, "contract", { value: manifest });
    return view;
  }

  async function findProject(id, ref) {
    if (typeof id !== "string" || !projectId.test(id) ||
        (ref !== undefined && (typeof ref !== "string" || !tag.test(ref)))) {
      throw fail("Select a project and release from the Deploy Studio catalog.", 400);
    }
    const project = (await projects()).find(item => item.id === id);
    if (!project) throw fail("The project is not in the Deploy Studio catalog.", 404);
    return project;
  }

  async function open(id, ref, signal) {
    const project = await findProject(id, ref);
    signal?.throwIfAborted();
    const deadline = AbortSignal.timeout(25_000);
    return waitForSource(releaseCache(JSON.stringify([id, project.repository, ref]), () => resolve(project, ref)),
      signal ? AbortSignal.any([deadline, signal]) : deadline);
  }

  async function openPinned(id, ref, sha, signal) {
    if (typeof ref !== "string" || typeof sha !== "string" || !revision.test(sha))
      throw fail("Select the exact resolved Deploy Studio commit.", 400);
    const project = await findProject(id, ref);
    signal?.throwIfAborted();
    return waitForSource(manifestView(project, ref, sha), signal);
  }

  return { projects, open, openPinned };
}

const named = value => typeof value === "string" && /^[a-zA-Z_][\w-]{0,127}$/.test(value);
const fieldKinds = new Set(["text", "password", "select", "number", "boolean"]);
function requiredText(value, max) {
  if (!publicText(value, max)) throw fail("The release has an unsupported Deploy Studio form control.");
  return value;
}

function options(values) {
  if (!Array.isArray(values) || values.length > 150) throw fail("The release has an unsupported option list.");
  return values.map(option => ({ value: requiredText(option?.value, 512), label: requiredText(option?.label, 512) }));
}

function projectItem(item, fields, files) {
  if (!named(item?.name) || !["field", "file", "control"].includes(item.kind))
    throw fail("The release has an unsupported Deploy Studio form control.");
  const definition = item.kind === "field" ? fields.get(item.name) : item.kind === "file" ? files.get(item.name) : item;
  if (!definition || (item.kind === "field" && !fieldKinds.has(definition.type)))
    throw fail("The release has an unsupported Deploy Studio form control.");
  const secret = definition.secret === true || definition.type === "password";
  const defaultValue = definition.default;
  const when = definition.visible_when;
  if (when && (!fields.has(when.field) || !publicText(when.equals, 512)))
    throw fail("The release has an unsupported field dependency.");
  return {
    name: item.name,
    label: requiredText(definition.label, 512),
    kind: item.kind === "field" ? secret ? "password" : definition.type : item.kind,
    span: item.span === 2 ? 2 : 1,
    required: definition.required === true,
    description: publicText(definition.help_text, 1024) ? definition.help_text : undefined,
    defaultValue: item.kind === "field" && !secret && !definition.options_source &&
      (typeof defaultValue === "number" || typeof defaultValue === "boolean" || publicText(defaultValue, 512))
      ? String(defaultValue) : undefined,
    options: !secret && Array.isArray(definition.options) ? options(definition.options) : [],
    multiple: definition.multiple === true,
    inventory: Boolean(definition.options_source),
    condition: when ? { field: when.field, equals: when.equals } : undefined,
  };
}

function projectGroups(form) {
  if (!Array.isArray(form?.groups) || form.groups.length === 0 || form.groups.length > 40 ||
      !Array.isArray(form.fields) || form.fields.length > 150 ||
      (form.files !== undefined && (!Array.isArray(form.files) || form.files.length > 150))) throw fail("Invalid Deploy Studio form.");
  const fields = indexedDefinitions(form.fields);
  const files = indexedDefinitions(form.files ?? []);
  let bytes = 0;
  return form.groups.map(group => {
    if (!named(group?.id) || !Array.isArray(group.items) || group.items.length > 80) throw fail("Invalid Deploy Studio group.");
    return { id: group.id, title: requiredText(group.title, 512), items: group.items.map(item => {
      const projected = projectItem(item, fields, files);
      bytes += Buffer.byteLength(JSON.stringify(projected));
      if (bytes > 256 * 1024) throw fail("The Deploy Studio form is too large.");
      return projected;
    }) };
  });
}

function indexedDefinitions(items) {
  const definitions = new Map();
  for (const item of items) {
    if (!named(item?.name) || definitions.has(item.name)) throw fail("Invalid Deploy Studio form.");
    definitions.set(item.name, item);
  }
  return definitions;
}
