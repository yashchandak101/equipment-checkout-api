import Link from "next/link";
import { buttonClass } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page";

export default function NotFound() {
  return (
    <>
      <PageHeader
        title="There's nothing here"
        lead="It may have been removed, or your role doesn't allow you to see it."
      />
      <Link href="/board" className={buttonClass("main")}>
        Go to the board
      </Link>
    </>
  );
}
