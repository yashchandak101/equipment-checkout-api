import Link from "next/link";
import { Fragment } from "react";
import type { Schemas } from "@/api/queries";
import { blocksOf, type Piece } from "@/lib/answer";

type Source = Schemas["Source"];
type Props = { answer: string; links: Record<string, string>; sources: Source[] };

export function AnswerText({ answer, links, sources }: Props) {
  return (
    <div className="flex max-w-prose flex-col gap-3 text-base">
      {numbered(blocksOf(answer, links)).map(([place, { kind, lines }]) =>
        kind === "list" ? (
          <ul key={place} className="flex list-disc flex-col gap-1 pl-5 marker:text-soft">
            {numbered(lines).map(([line, pieces]) => (
              <li key={line}>
                <Pieces pieces={pieces} sources={sources} />
              </li>
            ))}
          </ul>
        ) : (
          <p key={place}>
            {numbered(lines).map(([line, pieces]) => (
              <Fragment key={line}>
                {line > 0 && <br />}
                <Pieces pieces={pieces} sources={sources} />
              </Fragment>
            ))}
          </p>
        ),
      )}
    </div>
  );
}

/** Text only grows at the end, so the place of a piece is a good key. */
const numbered = <Thing,>(things: Thing[]) => [...things.entries()];

function Pieces({ pieces, sources }: { pieces: Piece[]; sources: Source[] }) {
  return numbered(pieces).map(([place, piece]) => {
    switch (piece.kind) {
      case "bold":
        return <strong key={place}>{piece.text}</strong>;
      case "item":
        return (
          <Link
            key={place}
            href={piece.href}
            className="tag-text whitespace-nowrap underline underline-offset-3"
          >
            {piece.text}
          </Link>
        );
      case "source":
        return <SourceMark key={place} source={sources.find((s) => s.number === piece.number)} />;
      default:
        return <Fragment key={place}>{piece.text}</Fragment>;
    }
  });
}

/** Nothing, if the model has made up a number. */
function SourceMark({ source }: { source: Source | undefined }) {
  return source ? (
    <a
      href={source.url}
      target="_blank"
      rel="noreferrer"
      aria-label={`Source ${source.number}: ${source.title}`}
      className="ml-0.5 rounded-tag bg-enamel px-1 align-[0.2em] text-xs font-semibold no-underline hover:bg-tape"
    >
      {source.number}
    </a>
  ) : null;
}
