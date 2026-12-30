import type { components } from "./schema";

type Problem = components["schemas"]["Problem"] & {
  errors?: Record<string, string[] | string>;
  problems?: { row: number; column: string; message: string }[];
};

/** What the API answers when it refuses a request. `message` is written for people. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  /** What's wrong with each field, by the field's name in the API. */
  readonly fields: Record<string, string>;
  readonly rows: NonNullable<Problem["problems"]>;

  constructor(status: number, body: unknown) {
    const problem = (typeof body === "object" && body !== null ? body : {}) as Partial<Problem>;
    super(problem.detail ?? "Something went wrong. Please try again.");
    this.name = "ApiError";
    this.status = status;
    this.code = problem.code ?? "unknown";
    this.rows = problem.problems ?? [];
    this.fields = Object.fromEntries(
      Object.entries(problem.errors ?? {}).map(([field, messages]) => [
        field,
        [messages].flat().join(" "),
      ]),
    );
  }
}

type Answer<T> = { data?: T; error?: unknown; response: Response };

/** Turns openapi-fetch's answer into the data, or throws what the API said. */
export async function unwrap<T>(call: Promise<Answer<T>>): Promise<T> {
  const { data, error, response } = await call;
  if (!response.ok) {
    throw new ApiError(response.status, error);
  }
  return data as T;
}

export function messageOf(error: unknown): string {
  if (error instanceof ApiError) {
    const [first] = Object.values(error.fields);
    return first ?? error.message;
  }
  return "Kitroom can't be reached right now. Check your connection and try again.";
}
