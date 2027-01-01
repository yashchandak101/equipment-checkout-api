/** Words that are in every text, so they don't show where the answer is. */
const SMALL = new Set(
  (
    "a an and any are as at be been but by can could did do does for from had has have how i if in " +
    "into is it its may me much many must my no not of on or our should so that the their them " +
    "then there they this to up us was we were what when where which who why will with would you your"
  ).split(" "),
);
const ENDINGS = new Set(["", "s", "es", "ed", "ing", "y", "ies", "ied", "e", "er", "ers"]);

/** "battery" and "batteries" are the same word with another ending, and "wind" and "window" aren't. */
export function isSameWord(one: string, other: string): boolean {
  let same = 0;
  while (same < one.length && one[same] === other[same]) {
    same += 1;
  }
  if (same < 3) {
    return false;
  }
  // "charge" and "charged" end with "e" and "ed". With "" and "d", "car" would be a "card".
  const stem = one[same - 1] === "e" ? same - 1 : same;
  return ENDINGS.has(one.slice(stem)) && ENDINGS.has(other.slice(stem));
}

export type Piece = { text: string; isHit: boolean };

/** Cuts a text into pieces, so that the words of a question can be marked in it. */
export function highlight(text: string, question: string): Piece[] {
  const wanted = (question.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []).filter(
    (word) => !SMALL.has(word),
  );
  const pieces: Piece[] = [];
  for (const part of text.split(/([\p{L}\p{N}]+)/u)) {
    const word = part.toLowerCase();
    const isHit = wanted.some((other) => other === word || isSameWord(other, word));
    const last = pieces.at(-1);
    if (last && last.isHit === isHit) {
      last.text += part;
    } else if (part) {
      pieces.push({ text: part, isHit });
    }
  }
  return pieces;
}
