import { redirect } from "next/navigation";
import { explain } from "@/api/prefetch";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";

/** Where a label's QR code leads. Labels last for years, so this address must never change. */
export default async function Page({ params }: PageProps<"/i/[code]">) {
  const { code } = await params;
  const client = await serverApi();
  const item = await unwrap(
    client.GET("/api/v1/assets/by-label/{code}/", { params: { path: { code } } }),
  ).catch(explain);
  redirect(`/equipment/${item.id}`);
}
