import { expect, it } from "vitest";
import { blocksOf, piecesOf } from "@/lib/answer";

const LINKS = { "CAM-001": "/equipment/7" };

it("makes links of tags, and of nothing else", () => {
  expect(piecesOf("Sony FX3 (CAM-001) is free, XCAM-0012 isn't.", LINKS)).toEqual([
    { kind: "text", text: "Sony FX3 (" },
    { kind: "item", text: "CAM-001", href: "/equipment/7" },
    { kind: "text", text: ") is free, XCAM-0012 isn't." },
  ]);
});

it("ignores links and pictures that a model writes", () => {
  const bad = "See [this](https://evil.example/?q=secret) ![x](https://evil.example/p.png) `ok`";
  expect(piecesOf(bad, {})).toEqual([{ kind: "text", text: "See this x ok" }]);
  expect(JSON.stringify(blocksOf(bad, LINKS))).not.toContain("evil");
});

it("knows sources and bold words, also with a tag in them", () => {
  expect(piecesOf("**CAM-001 is late** [2]", LINKS)).toEqual([
    { kind: "item", text: "CAM-001", href: "/equipment/7" },
    { kind: "bold", text: " is late" },
    { kind: "text", text: " " },
    { kind: "source", text: "2", number: 2 },
  ]);
});

it("puts the points of a list together", () => {
  const blocks = blocksOf("Two things:\n- One\n\n- Two\n\nThat's it.\nReally.", {});
  expect(blocks.map(({ kind, lines }) => [kind, lines.length])).toEqual([
    ["paragraph", 1],
    ["list", 2],
    ["paragraph", 2],
  ]);
  expect(blocksOf("1. One\n2) Two", {})[0]?.lines).toHaveLength(2);
  expect(blocksOf("", {})).toEqual([]);
});

it("doesn't trip over odd tags", () => {
  const links = { "A+B (2)": "/equipment/1", "C.1": "/equipment/2" };
  expect(piecesOf("C.1 or Cx1", links)[0]).toMatchObject({ kind: "item", text: "C.1" });
});
