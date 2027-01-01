import { expect, it } from "vitest";
import { highlight, isSameWord } from "@/lib/highlight";

const hits = (text: string, question: string) =>
  highlight(text, question)
    .filter(({ isHit }) => isHit)
    .map(({ text }) => text);

it("knows the same word with another ending", () => {
  const pairs = [
    "battery batteries",
    "charge charging",
    "last lasts",
    "fly flying",
    "carry carried",
    "use used",
  ];
  expect(pairs.every((pair) => isSameWord(...(pair.split(" ") as [string, string])))).toBe(true);
  const others = ["wind window", "car card", "can car", "light lightning"];
  expect(others.some((pair) => isSameWord(...(pair.split(" ") as [string, string])))).toBe(false);
});

it("marks the words of the question, and not the small ones", () => {
  const text = "A full battery lasts for 38 minutes in the air. Don't charge an FX3 in the rain.";
  expect(hits(text, "How long do the batteries of the FX3 last?")).toEqual([
    "battery",
    "lasts",
    "FX3",
  ]);
});

it("loses nothing", () => {
  const text = "Zwölf Akkus: «große» 50 % —\nund kleine!";
  const pieces = highlight(text, "akku groß");
  expect(pieces.map(({ text }) => text).join("")).toBe(text);
  expect(highlight("", "anything")).toEqual([]);
});
