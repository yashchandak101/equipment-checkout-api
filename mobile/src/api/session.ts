import type { components } from "./schema";

type Me = components["schemas"]["Me"];

/** Who is signed in on this phone, and where. The tokens are kept apart from this. */
export type Session = {
  server: string;
  person: Pick<Me, "employee_code" | "full_name" | "permissions">;
  company: Me["company"];
};

export const sessionFrom = (server: string, me: Me): Session => ({
  server,
  person: {
    employee_code: me.employee_code,
    full_name: me.full_name,
    permissions: me.permissions,
  },
  company: me.company,
});

/**
 * The name for a person's files. Everyone who uses this phone has their own, so nobody ever
 * sends what someone else did.
 */
export function ownerNameOf({ server, company, person }: Session): string {
  const parts = [new URL(server).host, company.slug, person.employee_code];
  return `${parts.map((part) => part.toLowerCase().replace(/[^a-z0-9]+/g, "-")).join("--")}`;
}
