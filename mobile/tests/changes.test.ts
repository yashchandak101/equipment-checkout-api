import { describe, expect, it } from "vitest";
import { unsentTakeOf, withChanges, withDependents } from "@/offline/changes";
import { isSafe, read } from "@/offline/links";
import { giveBack, item, take } from "./things";

describe("the items as this phone knows them", () => {
  it("shows what you did before the server knows", () => {
    const [mine] = withChanges([item()], [take()]);
    expect(mine).toMatchObject({ status: "CHECKED_OUT", is_mine: true, checkout_id: null });

    const [back] = withChanges([item()], [take(), giveBack()]);
    expect(back).toMatchObject({ status: "AVAILABLE", is_mine: false });

    const [broken] = withChanges([item()], [take(), giveBack({ needsRepair: true })]);
    expect(broken?.status).toBe("MAINTENANCE");
  });

  it("leaves out what the server refused", () => {
    const items = [item()];
    expect(withChanges(items, [take({ state: "refused" })])).toBe(items);
  });

  it("finds the check-out that a return has to wait for", () => {
    const [old, taken] = [take({ state: "refused" }), take()];
    expect(unsentTakeOf(1, [old, taken, take({ itemId: 2 })])).toBe(taken);
    expect(unsentTakeOf(1, [old])).toBeUndefined();
  });

  it("removes a return together with the check-out that it needs", () => {
    const taken = take();
    const returned = giveBack({ after: taken.id });
    const all = [taken, returned, take()];
    expect(withDependents(taken.id, all)).toEqual([taken, returned]);
    expect(withDependents(returned.id, all)).toEqual([returned]);
  });
});

describe("a scanned code", () => {
  it("is a label, whichever server it was printed for", () => {
    const label = { kind: "label", code: "7K3M9QX2TB" };
    expect(read("https://kitroom.example/i/7K3M9QX2TB")).toEqual(label);
    expect(read(" http://192.168.1.4:3000/i/7k3m9qx2tb/ ")).toEqual(label);
  });

  it("can sign in this phone", () => {
    const text =
      "https://kitroom.example/phone#server=https%3A%2F%2Fapi.kitroom.example%2F&code=abc";
    expect(read(text)).toEqual({
      kind: "sign-in",
      server: "https://api.kitroom.example",
      code: "abc",
    });
  });

  it.each([
    "CAM-001",
    "https://example.com/",
    "https://kitroom.example/i/",
    "https://kitroom.example/phone#code=abc",
    "https://kitroom.example/phone#server=http%3A%2F%2Fevil.example&code=abc",
    "WIFI:S:Studio;T:WPA;P:secret;;",
  ])("means nothing here: %s", (text) => {
    expect(read(text)).toEqual({ kind: "unknown" });
  });

  it("never sends a password over an open connection", () => {
    expect(isSafe("https://api.kitroom.example")).toBe(true);
    expect(isSafe("http://localhost:8000")).toBe(true);
    expect(isSafe("http://172.20.1.5:8000")).toBe(true);
    expect(isSafe("http://172.15.1.5:8000")).toBe(false);
    expect(isSafe("http://api.kitroom.example")).toBe(false);
    expect(isSafe("http://10.evil.example")).toBe(false);
  });
});
