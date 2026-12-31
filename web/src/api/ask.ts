/**
 * Asks once more if the connection broke before there was an answer. That happens when the API
 * closes a connection in the same moment as we use it again, or when it's being replaced.
 *
 * Only for questions. Whether a change went through is something that nobody knows then.
 */
export async function ask(url: string, init: RequestInit = {}): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch (error) {
    const isQuestion = ["GET", "HEAD", undefined].includes(init.method);
    if (isQuestion && BROKEN.includes(codeOf(error)) && !init.signal?.aborted) {
      return fetch(url, init);
    }
    throw error;
  }
}

const BROKEN = ["UND_ERR_SOCKET", "ECONNRESET", "EPIPE"];

function codeOf(error: unknown): string {
  const cause =
    error instanceof Error ? (error.cause as { code?: unknown } | undefined) : undefined;
  return String(cause?.code ?? "");
}
