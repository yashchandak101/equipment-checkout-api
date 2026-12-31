import type { Change, Item } from "../offline/changes";
import type { Server } from "../offline/sync";
import { ask } from "./answers";
import type { Api } from "./client";

/** What this needs from the phone's file system. */
export type PhotoFiles = {
  /** In bytes, or null if the file is gone. */
  size(name: string): number | null;
  /** Puts the file at an address. Gives back the HTTP status, or throws without a connection. */
  put(name: string, address: string, type: string): Promise<number>;
};

export function kitroomServer(api: Api, me: { employee_code: string }, files: PhotoFiles) {
  const post = (change: Change, photos: string[]) => {
    const header = { "Idempotency-Key": change.id };
    const common = { happened_at: change.happenedAt, photos };
    if (change.kind === "take") {
      return api.POST("/api/v1/checkouts/", {
        params: { header },
        body: { ...common, asset_tag: change.tag, due_at: change.dueAt },
      });
    }
    const path = { id: change.checkOutId ?? 0 };
    return api.POST("/api/v1/checkouts/{id}/return/", {
      params: { header, path },
      body: { ...common, condition_note: change.note, needs_maintenance: change.needsRepair },
    });
  };

  const server: Server & { find(code: string): Promise<Item | "unknown" | "later"> } = {
    async send(change, photos) {
      const answer = await ask(post(change, photos));
      if (answer.kind === "ok") {
        return { kind: "done", checkOutId: answer.data.id };
      }
      const isPhotoGone = answer.kind === "refused" && answer.code === "photo_not_found";
      return isPhotoGone ? { kind: "photos-gone" } : answer;
    },

    async upload(name) {
      const size = files.size(name);
      if (size === null) {
        return { kind: "file-gone" };
      }
      const type = "image/jpeg";
      const place = await ask(api.POST("/api/v1/photos/", { body: { content_type: type, size } }));
      if (place.kind !== "ok") {
        return place;
      }
      try {
        const status = await files.put(name, place.data.upload_url, type);
        return status < 300 ? { kind: "done", id: place.data.id } : { kind: "fault" };
      } catch {
        return { kind: "later" };
      }
    },

    async board() {
      const answer = await ask(api.GET("/api/v1/board/"));
      return answer.kind === "ok" ? { kind: "done", board: answer.data } : answer;
    },

    async find(code) {
      const answer = await ask(
        api.GET("/api/v1/assets/by-label/{code}/", { params: { path: { code } } }),
      );
      if (answer.kind !== "ok") {
        return answer.kind === "refused" ? "unknown" : "later";
      }
      const { current_holder, ...asset } = answer.data;
      return {
        id: asset.id,
        asset_tag: asset.asset_tag,
        label_code: asset.label_code,
        name: asset.name,
        category: asset.category,
        status: asset.status,
        checkout_id: current_holder?.checkout_id ?? null,
        due_at: current_holder?.due_at ?? null,
        holder: current_holder?.full_name ?? null,
        is_mine: current_holder?.employee_code === me.employee_code,
        is_rented: current_holder?.is_customer ?? false,
      };
    },
  };
  return server;
}
