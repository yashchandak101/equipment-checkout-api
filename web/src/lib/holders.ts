/** Whoever has something or booked it: an employee, or a customer who rents it. */
export function holderOf(row: { employee_name: string | null; customer_name: string | null }) {
  return row.employee_name ?? row.customer_name ?? "";
}
