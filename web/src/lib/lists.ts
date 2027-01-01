const AND = new Intl.ListFormat("en-IN", { type: "conjunction" });

/** "Battery, Charger and Body cap". */
export const listText = (things: string[]): string => AND.format(things);

/** One thing for each line that someone typed, without empty ones and doubles. */
export const linesOf = (text: string): string[] => [
  ...new Set(
    text
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean),
  ),
];
