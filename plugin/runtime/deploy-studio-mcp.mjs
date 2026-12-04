import { createInterface } from "node:readline";
import { createDeployStudioSource, DeployStudioSourceError } from "./deploy-studio-source.mjs";

const source = createDeployStudioSource();
const input = properties => ({ type: "object", properties, additionalProperties: false });
const annotations = { readOnlyHint: true, openWorldHint: true };
const tools = [
  {
    name: "list_projects",
    description: "List public OCI Deploy Studio projects and their use cases.",
    inputSchema: input({}),
    annotations,
  },
  {
    name: "resolve_form",
    description: "Return the public form definition for a selected OCI Deploy Studio project and its exact GitHub commit. Defaults to the latest stable release.",
    inputSchema: {
      ...input({ projectId: { type: "string" }, tag: { type: "string" } }),
      required: ["projectId"],
    },
    annotations,
  },
];

const text = value => [{ type: "text", text: value }];
const invalid = () => ({ isError: true, content: text("Select a project and release from the Deploy Studio catalog.") });

async function call(params, signal) {
  const args = params?.arguments ?? {};
  const tool = tools.find(tool => tool.name === params?.name);
  if (!tool || !args || typeof args !== "object" || Array.isArray(args) ||
      Object.keys(args).some(key => !Object.hasOwn(tool.inputSchema.properties, key))) return invalid();

  try {
    if (tool.name === "list_projects") {
      const projects = await source.projects();
      return { structuredContent: { projects }, content: text(JSON.stringify(projects)) };
    }
    const { project, tag, sha, groups } = await source.open(args.projectId, args.tag, signal);
    return { structuredContent: { schemaVersion: 1, project, tag, sha, groups },
      content: text("Form resolved for " + project.title + " " + tag + " at commit " + sha + ".") };
  } catch (error) {
    if (signal.aborted) return { isError: true, content: text("The lookup was cancelled.") };
    return { isError: true, content: text(error instanceof DeployStudioSourceError
      ? error.message : "OCI Deploy Studio could not resolve the form.") };
  }
}

const active = new Map();

async function handleCall(request) {
  if (active.size >= 8 || active.has(request.id))
    return respond(request, { error: { code: -32000, message: "Too many pending Deploy Studio requests." } });
  const controller = new AbortController();
  active.set(request.id, controller);
  try { return respond(request, { result: await call(request.params, controller.signal) }); }
  finally { active.delete(request.id); }
}

function respond(request, body) {
  process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: request?.id ?? null, ...body }) + "\n");
}

async function handle(line) {
  let request;
  try { request = JSON.parse(line); }
  catch { return respond(null, { error: { code: -32700, message: "Invalid JSON." } }); }
  if (request?.jsonrpc !== "2.0" || typeof request.method !== "string")
    return respond(request, { error: { code: -32600, message: "Invalid request." } });
  if (!Object.hasOwn(request, "id")) {
    if (request.method === "notifications/cancelled") active.get(request.params?.requestId)?.abort();
    return;
  }
  if (typeof request.id !== "string" && !Number.isSafeInteger(request.id))
    return respond(null, { error: { code: -32600, message: "Invalid request ID." } });
  switch (request.method) {
    case "initialize":
      return respond(request, { result: { protocolVersion: "2025-06-18", capabilities: { tools: {} },
        serverInfo: { name: "OCI Deploy Studio", version: "1" } } });
    case "ping": return respond(request, { result: {} });
    case "tools/list": return respond(request, { result: { tools } });
    case "tools/call": return handleCall(request);
    default: return respond(request, { error: { code: -32601, message: "Unknown method." } });
  }
}

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of lines) {
  void handle(line).catch(() => { process.exitCode = 1; lines.close(); });
}
