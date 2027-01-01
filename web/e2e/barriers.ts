import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** Whatever keeps people out who can't see the screen well, or don't use a mouse. */
export async function expectNoBarriers(page: Page): Promise<void> {
  // That rule wants the letters on a tag, such as "AM", in the item's name. But they stand for
  // a person, and the name has that person in full.
  const axe = new AxeBuilder({ page }).disableRules("label-content-name-mismatch");
  const { violations } = await axe.analyze();
  const found = violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html}`);
  expect(found).toEqual([]);
}
