import Link from "next/link";
import { DemoButton } from "@/components/landing/demo-button";
import { TryWall } from "@/components/landing/try-wall";
import { buttonClass } from "@/components/ui/button";
import { Mark } from "@/components/ui/icons";

const SOURCE = "https://github.com/yashchandak101/equipment-checkout-api";

const POINTS = [
  {
    title: "One item, one person",
    text: "Two people can't take or book the same item for the same time, even if they press the button in the same second.",
  },
  {
    title: "Late things stand out",
    text: "When something isn't back on time, its tag turns red on everyone's board, and your other systems can hear about it too.",
  },
  {
    title: "A history to rely on",
    text: "Every check-out, return and repair is written down. Nobody can change or delete a line of it.",
  },
  {
    title: "Starts from your spreadsheet",
    text: "Import the Excel list you have now. Connect the rest of your software with API keys and signed webhooks.",
  },
];

export default function Home() {
  return (
    <>
      <main>
        <div className="pegboard">
          <div className="mx-auto max-w-7xl px-5 sm:px-10">
            <header className="flex items-center justify-between gap-4 py-5">
              <span className="flex items-center gap-2.5">
                <Mark className="size-8" />
                <span className="title text-xl">Kitroom</span>
              </span>
              <nav aria-label="Account" className="flex items-center gap-2 sm:gap-3">
                <Link
                  href="/sign-in"
                  className="px-2 font-semibold underline-offset-4 hover:underline"
                >
                  Sign in
                </Link>
                <Link href="/sign-up" className={`${buttonClass("onWall")} max-sm:hidden`}>
                  Create a company
                </Link>
              </nav>
            </header>
            <div className="grid items-center gap-x-16 gap-y-12 pt-10 pb-16 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:pt-16 lg:pb-24">
              <div>
                <h1 className="title text-[clamp(2.5rem,5.4vw,4.25rem)] leading-[1.02]">
                  Know what's out, who has it, and when it's back.
                </h1>
                <p className="mt-6 max-w-lg text-lg text-enamel/90">
                  Kitroom keeps track of the equipment your team shares, from cameras and laptops to
                  survey gear and vans.
                </p>
                <div className="mt-8">
                  <DemoButton />
                  <p className="mt-3 text-enamel/80">
                    No sign-up. It's yours for a day, with 60 items to play with.
                  </p>
                </div>
              </div>
              <TryWall />
            </div>
          </div>
        </div>
        <section className="bg-paper">
          <div className="mx-auto grid max-w-7xl gap-x-16 gap-y-10 px-5 py-16 sm:grid-cols-2 sm:px-10 lg:py-20">
            {POINTS.map(({ title, text }) => (
              <div key={title} className="max-w-md">
                <h2 className="title text-2xl">{title}</h2>
                <p className="mt-2 text-base text-soft">{text}</p>
              </div>
            ))}
          </div>
        </section>
      </main>
      <footer className="border-t border-rule">
        <div className="mx-auto flex max-w-7xl flex-wrap justify-between gap-x-8 gap-y-2 px-5 py-7 text-soft sm:px-10">
          <p>Kitroom is open source, made by Yash Chandak.</p>
          <a href={SOURCE} className="font-semibold text-ink underline underline-offset-3">
            See how it's built
          </a>
        </div>
      </footer>
    </>
  );
}
