// Child-session error classification (SPIKE P1-1). Pure, dependency-free.
// Input: the `info.error` object of an assistant message ({ name, data }), same shape in the
// V1 SDK (dist/gen/types.gen.d.ts) and V2 (dist/v2/gen/types.gen.d.ts). Only fields that exist in
// those types are read: name, data.message, data.statusCode, data.isRetryable, data.responseBody,
// data.responseHeaders (keys only), data.metadata values.
export const ERROR_CLASSES = Object.freeze(["aborted", "auth", "unavailable", "context_overflow", "output_limit", "technical"]);

const UNAVAILABLE_STATUS = new Set([429, 503, 529]);
const AUTH_STATUS = new Set([401, 403]);
const UNAVAILABLE_TEXT = /rate[-_\s]?limit|too[_\s]?many[_\s]?requests|quota|insufficient[-_\s]?balance|usage limit|overloaded|resource[_\s]?exhausted/i;
const CONTEXT_TEXT = /context[_\s]?length[_\s]?exceeded|maximum context length|context window|contextwindowexceeded|prompt is too long|exceeds the context|context size/i;

function text(value) {
  return typeof value === "string" ? value : "";
}

function wording(data) {
  const meta = data.metadata && typeof data.metadata === "object" ? Object.values(data.metadata).map(text) : [];
  return [text(data.message), text(data.responseBody), ...meta].join("\n");
}

export function classifyChildError(error) {
  if (!error || typeof error !== "object") return "technical";
  const name = text(error.name);
  const data = error.data && typeof error.data === "object" ? error.data : {};
  if (name === "MessageAbortedError") return "aborted";
  if (name === "ProviderAuthError") return "auth";
  if (name === "ContextOverflowError") return "context_overflow";
  if (name === "MessageOutputLengthError") return "output_limit";
  const status = Number.isInteger(data.statusCode) ? data.statusCode : undefined;
  if (status !== undefined && AUTH_STATUS.has(status)) return "auth";
  const words = wording(data);
  if ((status !== undefined && UNAVAILABLE_STATUS.has(status)) || UNAVAILABLE_TEXT.test(words)) return "unavailable";
  if (CONTEXT_TEXT.test(words)) return "context_overflow";
  return "technical";
}
