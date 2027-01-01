import type { components } from "./schema";

type Messages = string[] | string;

type Problem = components["schemas"]["Problem"] & {
  errors?: Record<string, Messages | Record<string, Messages>>;
  problems?: { row: number; column: string; message: string }[];
};

/** What the API answers when it refuses a request. `message` is written for people. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  /** What's wrong with each field, by the field's name in the API. */
  readonly fields: Record<string, string>;
  /** The same, for fields that are in a group, such as "customer". */
  readonly nested: Record<string, Record<string, Messages>>;
  readonly rows: NonNullable<Problem["problems"]>;

  constructor(status: number, body: unknown) {
    const problem = (typeof body === "object" && body !== null ? body : {}) as Partial<Problem>;
    super(problem.detail ?? "Something went wrong. Please try again.");
    this.name = "ApiError";
    this.status = status;
    this.code = problem.code ?? "unknown";
    this.rows = problem.problems ?? [];
    const errors = Object.entries(problem.errors ?? {});
    this.fields = Object.fromEntries(
      errors.flatMap(([field, messages]) =>
        isGroup(messages) ? [] : [[field, [messages].flat().join(" ")]],
      ),
    );
    this.nested = Object.fromEntries(
      errors.flatMap(([field, group]) => (isGroup(group) ? [[field, group]] : [])),
    );
  }
}

const isGroup = (value: Messages | Record<string, Messages>): value is Record<string, Messages> =>
  typeof value === "object" && !Array.isArray(value);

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
    const inGroups = Object.values(error.nested).flatMap((group) => Object.values(group).flat());
    const [first] = [...Object.values(error.fields), ...inGroups];
    return first ?? error.message;
  }
  return "Kitroom can't be reached right now. Check your connection and try again.";
}

/** What's wrong with the details of a customer. The API puts them in a group of their own. */
export function customerProblems(error: unknown): Record<string, string> {
  const group = error instanceof ApiError ? error.nested.customer : undefined;
  return Object.fromEntries(
    Object.entries(group ?? {}).map(([name, messages]) => [name, [messages].flat().join(" ")]),
  );
}
