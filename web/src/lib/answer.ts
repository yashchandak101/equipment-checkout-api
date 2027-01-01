/**
 * Turns what a language model wrote into pieces to show.
 *
 * Only bold words, lists, tags of items and numbers of sources mean something. Links and pictures
 * don't, on purpose: someone could hide an instruction in the name of an item, and get the model
 * to write an address with private data in it. Nobody would even have to click on a picture.
 */
export type Piece =
  | { kind: "text" | "bold"; text: string }
  | { kind: "item"; text: string; href: string }
  | { kind: "source"; text: string; number: number };
export type Block = { kind: "paragraph" | "list"; lines: Piece[][] };

const BULLET = /^\s*(?:[-*•]|\d+[.)])\s+/;

export function blocksOf(answer: string, links: Record<string, string>): Block[] {
  const blocks: Block[] = [];
  let isNew = true;
  for (const line of answer.split("\n")) {
    if (!line.trim()) {
      isNew = true;
      continue;
    }
    const kind = BULLET.test(line) ? "list" : "paragraph";
    const text = line.replace(BULLET, "").replace(/^\s*#{1,6}\s+/, "");
    const last = blocks.at(-1);
    // Lists often have empty lines between their points.
    if (last?.kind === kind && (!isNew || kind === "list")) {
      last.lines.push(piecesOf(text, links));
    } else {
      blocks.push({ kind, lines: [piecesOf(text, links)] });
    }
    isNew = false;
  }
  return blocks;
}

export function piecesOf(text: string, links: Record<string, string>): Piece[] {
  const plain = text
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/`([^`]+)`/g, "$1");
  const tags = Object.keys(links).map((tag) => tag.replace(/[^\w]/g, "\\$&"));
  const patterns = [
    String.raw`\*\*(?<bold>[^*]+)\*\*`,
    String.raw`\[(?<source>\d{1,2})\]`,
    ...(tags.length > 0 ? [String.raw`\b(?<tag>${tags.join("|")})\b`] : []),
  ];
  const pieces: Piece[] = [];
  let done = 0;
  for (const match of plain.matchAll(new RegExp(patterns.join("|"), "g"))) {
    if (match.index > done) {
      pieces.push({ kind: "text", text: plain.slice(done, match.index) });
    }
    done = match.index + match[0].length;
    const { bold, source, tag } = match.groups ?? {};
    if (bold) {
      // There can be a tag in the bold part.
      const inside = piecesOf(bold, links);
      pieces.push(...inside.map((p) => (p.kind === "text" ? { ...p, kind: "bold" as const } : p)));
    } else if (source) {
      pieces.push({ kind: "source", text: source, number: Number(source) });
    } else if (tag) {
      pieces.push({ kind: "item", text: tag, href: links[tag] ?? "" });
    }
  }
  if (done < plain.length) {
    pieces.push({ kind: "text", text: plain.slice(done) });
  }
  return pieces;
}
