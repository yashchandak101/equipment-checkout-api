import {
  type InfiniteData,
  infiniteQueryOptions,
  keepPreviousData,
  queryOptions,
} from "@tanstack/react-query";
import type { Client } from "openapi-fetch";
import { api } from "./browser";
import { unwrap } from "./problem";
import type { components, operations, paths } from "./schema";

export type Schemas = components["schemas"];
/** For how many days a report counts. */
export type ReportDays = 30 | 90 | 365;

type Page<Row> = { next: string | null; results: Row[] };
type Filters<Operation extends keyof operations> = Omit<
  NonNullable<operations[Operation]["parameters"]["query"]>,
  "cursor" | "page_size"
>;

function pages<Row, Key extends readonly unknown[]>(
  queryKey: Key,
  load: (cursor: string | undefined) => Promise<Page<Row>>,
) {
  return infiniteQueryOptions({
    queryKey,
    queryFn: ({ pageParam }) => load(pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: ({ next }) =>
      (next && URL.parse(next)?.searchParams.get("cursor")) || undefined,
    // While a filter changes, the old rows stay instead of flashing away.
    placeholderData: keepPreviousData,
  });
}

/** For `select`: the rows of every page that's loaded so far. */
export function rowsOf<Row>(data: InfiniteData<Page<Row>, unknown>): Row[] {
  return data.pages.flatMap((page) => page.results);
}

/**
 * Everything the screens read, each with the key that it's cached under. The server uses these
 * too, with its own connection to the API, so a page arrives with its data already in it.
 */
export function queriesFor(client: Client<paths>) {
  return {
    board: () =>
      queryOptions({
        queryKey: ["board"],
        queryFn: () => unwrap(client.GET("/api/v1/board/")),
      }),
    dashboard: () =>
      queryOptions({
        queryKey: ["dashboard"],
        queryFn: () => unwrap(client.GET("/api/v1/dashboard/")),
      }),
    categories: () =>
      queryOptions({
        queryKey: ["categories"],
        queryFn: () => unwrap(client.GET("/api/v1/categories/")),
      }),
    locations: () =>
      queryOptions({
        queryKey: ["locations"],
        queryFn: () => unwrap(client.GET("/api/v1/locations/")),
      }),
    assets: (query: Filters<"assets_list">) =>
      pages(["assets", "list", query], (cursor) =>
        unwrap(client.GET("/api/v1/assets/", { params: { query: { ...query, cursor } } })),
      ),
    asset: (id: number) =>
      queryOptions({
        queryKey: ["assets", "one", id],
        queryFn: () => unwrap(client.GET("/api/v1/assets/{id}/", { params: { path: { id } } })),
      }),
    schedule: (id: number) =>
      queryOptions({
        queryKey: ["assets", "schedule", id],
        queryFn: () =>
          unwrap(client.GET("/api/v1/assets/{id}/schedule/", { params: { path: { id } } })),
      }),
    history: (id: number) =>
      pages(["assets", "history", id], (cursor) =>
        unwrap(
          client.GET("/api/v1/assets/{asset_id}/history/", {
            params: { path: { asset_id: id }, query: { cursor } },
          }),
        ),
      ),
    checkOut: (id: number) =>
      queryOptions({
        queryKey: ["check-outs", "one", id],
        queryFn: () => unwrap(client.GET("/api/v1/checkouts/{id}/", { params: { path: { id } } })),
      }),
    checkOuts: (query: Filters<"checkouts_list">) =>
      pages(["check-outs", query], (cursor) =>
        unwrap(client.GET("/api/v1/checkouts/", { params: { query: { ...query, cursor } } })),
      ),
    lateWarnings: () =>
      queryOptions({
        queryKey: ["check-outs", "late-warnings"],
        queryFn: () => unwrap(client.GET("/api/v1/predictions/late/")),
      }),
    bookings: (query: Filters<"reservations_list">) =>
      pages(["bookings", query], (cursor) =>
        unwrap(client.GET("/api/v1/reservations/", { params: { query: { ...query, cursor } } })),
      ),
    people: (query: Filters<"employees_list">) =>
      pages(["people", query], (cursor) =>
        unwrap(client.GET("/api/v1/employees/", { params: { query: { ...query, cursor } } })),
      ),
    activity: (query: Filters<"activity_list">) =>
      pages(["activity", query], (cursor) =>
        unwrap(client.GET("/api/v1/activity/", { params: { query: { ...query, cursor } } })),
      ),
    login: () =>
      queryOptions({
        queryKey: ["login"],
        queryFn: () => unwrap(client.GET("/api/v1/me/login/")),
      }),
    apiKeys: () =>
      pages(["api-keys"], (cursor) =>
        unwrap(client.GET("/api/v1/api-keys/", { params: { query: { cursor } } })),
      ),
    webhooks: () =>
      pages(["webhooks"], (cursor) =>
        unwrap(client.GET("/api/v1/webhooks/", { params: { query: { cursor } } })),
      ),
    deliveries: (query: Filters<"webhook_deliveries_list">) =>
      pages(["deliveries", query], (cursor) =>
        unwrap(
          client.GET("/api/v1/webhook-deliveries/", { params: { query: { ...query, cursor } } }),
        ),
      ),
    search: (q: string) =>
      queryOptions({
        queryKey: ["search", q],
        queryFn: () => unwrap(client.GET("/api/v1/search/", { params: { query: { q } } })),
      }),
    rentals: (query: Filters<"rentals_list">) =>
      pages(["rentals", "list", query], (cursor) =>
        unwrap(client.GET("/api/v1/rentals/", { params: { query: { ...query, cursor } } })),
      ),
    rental: (reference: string) =>
      queryOptions({
        queryKey: ["rentals", "one", reference],
        queryFn: () =>
          unwrap(client.GET("/api/v1/rentals/{reference}/", { params: { path: { reference } } })),
      }),
    /** What can be rented out on these days, in the shop or not. */
    offers: (query: NonNullable<operations["rentals_offers_list"]["parameters"]["query"]>) =>
      queryOptions({
        queryKey: ["rentals", "offers", query],
        queryFn: () => unwrap(client.GET("/api/v1/rentals/offers/", { params: { query } })),
        placeholderData: keepPreviousData,
      }),
    /** What some more days would cost. */
    extension: (reference: string, last_day: string) =>
      queryOptions({
        queryKey: ["rentals", "extension", reference, last_day],
        queryFn: () =>
          unwrap(
            client.GET("/api/v1/rentals/{reference}/extension/", {
              params: { path: { reference }, query: { last_day } },
            }),
          ),
      }),
    messages: (reference: string) =>
      queryOptions({
        queryKey: ["rentals", "messages", reference],
        queryFn: () =>
          unwrap(
            client.GET("/api/v1/rentals/{reference}/messages/", {
              params: { path: { reference } },
            }),
          ),
      }),
    customers: (query: Filters<"customers_list">) =>
      pages(["customers", "list", query], (cursor) =>
        unwrap(client.GET("/api/v1/customers/", { params: { query: { ...query, cursor } } })),
      ),
    customer: (id: number) =>
      queryOptions({
        queryKey: ["customers", "one", id],
        queryFn: () => unwrap(client.GET("/api/v1/customers/{id}/", { params: { path: { id } } })),
      }),
    racks: () =>
      queryOptions({
        queryKey: ["racks"],
        queryFn: () => unwrap(client.GET("/api/v1/racks/")),
      }),
    map: () =>
      queryOptions({
        queryKey: ["map"],
        queryFn: () => unwrap(client.GET("/api/v1/map/")),
      }),
    /** The way that something took in the last hours. */
    track: (id: number, hours: number) =>
      queryOptions({
        queryKey: ["track", id, hours],
        queryFn: () => {
          const since = new Date(Date.now() - hours * 60 * 60 * 1000).toISOString();
          return unwrap(
            client.GET("/api/v1/trackers/{id}/track/", {
              params: { path: { id }, query: { since } },
            }),
          );
        },
      }),
    trackerOf: (asset: number) =>
      queryOptions({
        queryKey: ["trackers", asset],
        queryFn: async () => {
          const query = { asset, is_active: true };
          const page = await unwrap(client.GET("/api/v1/trackers/", { params: { query } }));
          return page.results[0] ?? null;
        },
      }),
    openAlerts: () =>
      queryOptions({
        queryKey: ["alerts", "open"],
        queryFn: async () => {
          const query = { is_open: true, page_size: 100 };
          return (await unwrap(client.GET("/api/v1/alerts/", { params: { query } }))).results;
        },
      }),
    shop: () =>
      queryOptions({
        queryKey: ["shop"],
        queryFn: () => unwrap(client.GET("/api/v1/shop/")),
      }),
    products: () =>
      queryOptions({
        queryKey: ["products"],
        queryFn: () => unwrap(client.GET("/api/v1/products/")),
      }),
    shelf: () =>
      queryOptions({
        queryKey: ["products", "not-in-shop"],
        queryFn: () => unwrap(client.GET("/api/v1/products/not-in-shop/")),
      }),
    money: () =>
      queryOptions({
        queryKey: ["money", "now"],
        queryFn: () => unwrap(client.GET("/api/v1/money/")),
      }),
    cashBox: () =>
      queryOptions({
        queryKey: ["money", "cash"],
        queryFn: () => unwrap(client.GET("/api/v1/money/cash/")),
      }),
    cashChanges: () =>
      pages(["money", "cash-changes"], (cursor) =>
        unwrap(client.GET("/api/v1/money/cash/changes/", { params: { query: { cursor } } })),
      ),
    gst: (month: string) =>
      queryOptions({
        queryKey: ["money", "gst", month],
        queryFn: () => unwrap(client.GET("/api/v1/reports/gst/", { params: { query: { month } } })),
        placeholderData: keepPreviousData,
      }),
    entries: () =>
      pages(["money", "entries"], (cursor) =>
        unwrap(client.GET("/api/v1/money/entries/", { params: { query: { cursor } } })),
      ),
    payouts: () =>
      pages(["money", "payouts"], (cursor) =>
        unwrap(client.GET("/api/v1/money/payouts/", { params: { query: { cursor } } })),
      ),
    mismatches: () =>
      pages(["money", "mismatches"], (cursor) =>
        unwrap(client.GET("/api/v1/money/mismatches/", { params: { query: { cursor } } })),
      ),
    monthReport: () =>
      queryOptions({
        queryKey: ["reports", "months"],
        queryFn: () => unwrap(client.GET("/api/v1/reports/months/")),
      }),
    usageReport: (days: ReportDays) =>
      queryOptions({
        queryKey: ["reports", "use", days],
        queryFn: () => unwrap(client.GET("/api/v1/reports/use/", { params: { query: { days } } })),
        placeholderData: keepPreviousData,
      }),
    productReport: (days: ReportDays) =>
      queryOptions({
        queryKey: ["reports", "products", days],
        queryFn: () =>
          unwrap(client.GET("/api/v1/reports/products/", { params: { query: { days } } })),
        placeholderData: keepPreviousData,
      }),
    workbooks: () =>
      queryOptions({
        queryKey: ["reports", "workbooks"],
        queryFn: () => unwrap(client.GET("/api/v1/reports/workbooks/")),
      }),
    workbook: (id: string) =>
      queryOptions({
        queryKey: ["reports", "workbook", id],
        queryFn: () =>
          unwrap(client.GET("/api/v1/reports/workbooks/{id}/", { params: { path: { id } } })),
      }),
    documents: () =>
      pages(["documents", "list"], (cursor) =>
        unwrap(client.GET("/api/v1/documents/", { params: { query: { cursor } } })),
      ),
    passages: (q: string) =>
      queryOptions({
        queryKey: ["documents", "search", q],
        queryFn: () =>
          unwrap(client.GET("/api/v1/documents/search/", { params: { query: { q } } })),
      }),
    assistant: () =>
      queryOptions({
        queryKey: ["assistant", "about"],
        queryFn: () => unwrap(client.GET("/api/v1/assistant/")),
      }),
    conversations: () =>
      pages(["assistant", "conversations"], (cursor) =>
        unwrap(client.GET("/api/v1/assistant/conversations/", { params: { query: { cursor } } })),
      ),
    conversation: (id: string) =>
      queryOptions({
        queryKey: ["assistant", "conversation", id],
        queryFn: () =>
          unwrap(client.GET("/api/v1/assistant/conversations/{id}/", { params: { path: { id } } })),
      }),
    paymentAccount: () =>
      queryOptions({
        queryKey: ["payment-account"],
        queryFn: () => unwrap(client.GET("/api/v1/payment-account/")),
      }),
  };
}

export const queries = queriesFor(api);
