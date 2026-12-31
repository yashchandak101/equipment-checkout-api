"use client";

import { useSuspenseQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries } from "@/api/queries";
import { CheckOutDialog } from "@/components/actions/check-out-dialog";
import { ItemPicker } from "@/components/actions/pickers";
import { useChange } from "@/components/actions/use-change";
import { type Item, Legend, stateOf, stateText } from "@/components/board/board";
import { useSize } from "@/components/map/use-view";
import { useHere, useNow } from "@/components/shell/context";
import { ArrangePanel } from "@/components/storeroom/arrange-panel";
import { AsAList } from "@/components/storeroom/as-a-list";
import type { Hung } from "@/components/storeroom/items";
import { NEW_RACK, type RackDraft, RackForm } from "@/components/storeroom/rack-form";
import { useMoves } from "@/components/storeroom/use-moves";
import { Button, buttonClass } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { say, sayProblem } from "@/components/ui/messages";
import { Nothing, PageHeader } from "@/components/ui/page";
import { cx } from "@/lib/cx";
import {
  type Hook,
  isSame,
  type Look,
  lookAtAll,
  lookAtHook,
  placesOf,
  placeText,
  type Rack,
} from "@/lib/storeroom";

const Room = dynamic(() => import("@/components/storeroom/room"), {
  ssr: false,
  loading: () => <p className="grid h-full place-items-center text-soft">Opening the door</p>,
});
/** The same as in room.tsx, which isn't loaded yet. */
const VIEW_ANGLE = 38;
/** A rack that doesn't have a number yet. */
const NEW = 0;

export function StoreroomScreen({ startWith }: { startWith: number | null }) {
  const { can } = useHere();
  const { data: racks } = useSuspenseQuery(queries.racks());
  const canArrange = can("manage_assets");
  if (racks.length === 0) {
    return (
      <>
        <Header />
        <Nothing action={canArrange && <SetUp />}>
          {canArrange
            ? "There are no racks yet. Kitroom can make one for every category, with everything in it. You can change all of it later."
            : "Nobody has said yet where things hang."}
        </Nothing>
      </>
    );
  }
  return <Storeroom racks={racks} startWith={startWith} canArrange={canArrange} />;
}

function Header() {
  return (
    <PageHeader
      title="Storeroom"
      lead="Where everything belongs. What's here hangs on its hook, and what isn't leaves its shadow."
      actions={
        <Link href="/board" className={buttonClass()}>
          Back to the board
        </Link>
      }
    />
  );
}

function SetUp() {
  const setUp = useChange({
    run: () => unwrap(api.POST("/api/v1/racks/set-up/")),
    success: (racks) => `Made ${racks.length} racks.`,
    onError: sayProblem,
  });
  return (
    <Button look="main" busy={setUp.isPending} onClick={() => setUp.mutate(undefined)}>
      Make racks for me
    </Button>
  );
}

type Props = { racks: Rack[]; startWith: number | null; canArrange: boolean };

function Storeroom({ racks, startWith, canArrange }: Props) {
  const now = useNow();
  const { data: board } = useSuspenseQuery(queries.board());
  const items = useMemo(() => new Map(board.items.map((item) => [item.id, item])), [board]);
  const places = useMemo(() => placesOf(racks), [racks]);

  const [chosenId, setChosenId] = useState(startWith);
  const [isArranging, setIsArranging] = useState(false);
  const [held, setHeld] = useState<Item | null>(null);
  const [draft, setDraft] = useState<RackDraft | null>(null);
  const [isLost, setIsLost] = useState(false);
  const [pointed, setPointed] = useState<{ hook: Hook; x: number; y: number } | null>(null);
  const move = useMoves();
  const isStill = useMedia("(prefers-reduced-motion: reduce)");
  const canDraw = useCanDraw() && !isLost;

  const box = useRef<HTMLDivElement>(null);
  const size = useSize(box);
  const shape = size.width / Math.max(size.height, 1);
  const chosen = items.get(chosenId ?? -1) ?? null;
  const chosenPlace = chosen ? places.get(chosen.id) : undefined;

  const [look, setLook] = useState<Look | null>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: only once, when the size is known.
  useEffect(() => {
    if (!look && size.width > 0) {
      setLook(chosenPlace ? at(chosenPlace) : everything());
    }
  }, [size.width]);
  const everything = () => lookAtAll(racks, shape, VIEW_ANGLE);
  const at = ({ rack, hook }: { rack: Rack; hook: Hook }) => lookAtHook(rack, hook, shape);

  const hung = useMemo(() => {
    const shapes = new Map(board.categories.map((category) => [category.slug, category.shape]));
    const all: Hung[] = [];
    for (const [id, place] of places) {
      const item = items.get(id);
      if (item) {
        const kind = shapes.get(item.category) ?? "case";
        all.push({ item, state: stateOf(item, now), shape: kind, ...withDraft(place, draft) });
      }
    }
    return all;
  }, [board, places, items, now, draft]);
  const shown = useMemo(() => {
    if (!draft) {
      return racks;
    }
    const changed = { ...draft, id: draft.id ?? NEW, spots: [] };
    return draft.id === null
      ? [...racks, changed]
      : racks.map((rack) => (rack.id === draft.id ? changed : rack));
  }, [racks, draft]);

  const itemAt = (hook: Hook | null) =>
    hook && hung.find((one) => isSame(one.hook, hook) && one.item.id !== held?.id)?.item;

  function choose(item: Item | null) {
    setChosenId(item?.id ?? null);
    window.history.replaceState(
      null,
      "",
      item ? `/board/storeroom?item=${item.id}` : "/board/storeroom",
    );
    const place = item && places.get(item.id);
    if (place) {
      setLook(at(place));
    }
  }

  function press(hook: Hook) {
    const there = itemAt(hook);
    if (!isArranging) {
      choose(there ?? null);
    } else if (held) {
      hang(held, hook);
    } else if (there) {
      setHeld(there);
    }
  }

  function hang(item: Item, to: Hook | null) {
    const there = itemAt(to);
    if (there && !places.has(item.id)) {
      say(`${there.asset_tag} hangs there. Take that one first.`);
      return;
    }
    move.mutate({ item: item.id, to });
    setHeld(null);
  }

  function arrange(start: boolean) {
    choose(null);
    setHeld(null);
    setDraft(null);
    setIsArranging(start);
  }

  const hovered = itemAt(pointed?.hook ?? null);
  const marked = pointed && (held || hovered) ? pointed.hook : (chosenPlace?.hook ?? null);
  const homeless = useMemo(
    () => board.items.filter(({ id }) => !places.has(id)),
    [board.items, places],
  );
  const isPointing = Boolean(hovered || (held && pointed));

  return (
    <>
      <Header />
      <div className="grid gap-x-8 gap-y-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <div className="self-start lg:sticky lg:top-4">
          <div
            ref={box}
            className={cx(
              "relative aspect-square max-h-[74vh] w-full overflow-hidden rounded-sm bg-[#eaf1ee] sm:aspect-[16/10]",
              isPointing ? "cursor-pointer" : "cursor-grab active:cursor-grabbing",
            )}
          >
            {canDraw && look && (
              <Room
                label={`${racks.length} racks with ${hung.length} hooks in use. The list below says the same.`}
                racks={shown}
                hung={hung}
                look={look}
                isStill={isStill}
                heldId={held?.id ?? null}
                marked={marked}
                chosenRack={draft ? (draft.id ?? NEW) : null}
                onHook={(hook, event) => {
                  const frame = box.current?.getBoundingClientRect();
                  setPointed(
                    hook && event && frame
                      ? { hook, x: event.clientX - frame.left, y: event.clientY - frame.top }
                      : null,
                  );
                }}
                onPress={press}
                {...(isArranging && { onSign: (rack: Rack) => setDraft(draftOf(rack)) })}
                onLost={() => setIsLost(true)}
              />
            )}
            {!canDraw && (
              <p className="grid h-full place-items-center p-8 text-center text-soft">
                Your browser can't draw in 3D right now. The list below has the same.
              </p>
            )}
            {pointed && (hovered || held) && (
              <Hint x={pointed.x} y={pointed.y} width={size.width}>
                {held ? (
                  <HeldHint held={held} there={hovered ?? null} canSwap={places.has(held.id)} />
                ) : (
                  hovered && (
                    <>
                      <span className="block font-semibold">{hovered.name}</span>
                      <span className="tag-text block text-xs text-soft">{hovered.asset_tag}</span>
                      <span
                        className={cx(
                          "mt-0.5 block",
                          stateOf(hovered, now) === "late" && "text-late-ink",
                        )}
                      >
                        {stateText(hovered, now)}
                      </span>
                    </>
                  )
                )}
              </Hint>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-soft">
              Drag to look around. Scroll or pinch to come closer.
            </p>
            <Button size="small" onClick={() => setLook(everything())}>
              Show everything
            </Button>
          </div>
        </div>
        <div>
          {draft ? (
            <RackForm draft={draft} onDraft={setDraft} onClose={() => setDraft(null)} />
          ) : isArranging ? (
            <ArrangePanel
              racks={racks}
              held={held}
              homeless={homeless}
              onHold={setHeld}
              onHang={hang}
              onEdit={(rack) => setDraft(draftOf(rack))}
              onAdd={() => setDraft(NEW_RACK)}
              onDone={() => arrange(false)}
            />
          ) : (
            <LookPanel
              chosen={chosen}
              place={chosenPlace}
              onChoose={(id) => choose(items.get(id) ?? null)}
              onClose={() => choose(null)}
              onArrange={canArrange ? () => arrange(true) : undefined}
              now={now}
            />
          )}
        </div>
      </div>
      <Legend />
      <AsAList racks={racks} items={items} now={now} />
    </>
  );
}

type LookProps = {
  chosen: Item | null;
  place: { rack: Rack; hook: Hook } | undefined;
  onChoose: (id: number) => void;
  onClose: () => void;
  onArrange: (() => void) | undefined;
  now: number;
};

function LookPanel({ chosen, place, onChoose, onClose, onArrange, now }: LookProps) {
  const [isCheckingOut, setIsCheckingOut] = useState(false);
  return (
    <div className="flex flex-col gap-6">
      <Field label="Where does it hang?">
        {(control) => (
          <ItemPicker
            // A click in the picture chooses too.
            key={chosen?.id ?? "none"}
            control={control}
            value={chosen}
            onChange={(item) => (item ? onChoose(item.id) : onClose())}
          />
        )}
      </Field>
      {chosen && (
        <section aria-label={chosen.name} className="border-t border-rule pt-4">
          <h2 className="title text-xl">
            <Link href={`/equipment/${chosen.id}`} className="underline-offset-3 hover:underline">
              {chosen.name}
            </Link>
          </h2>
          <p className="tag-text text-soft">{chosen.asset_tag}</p>
          <p className="mt-3">
            {place ? (
              <>
                It belongs on <strong>{placeText(place.rack, place.hook)}</strong>.
              </>
            ) : (
              "It doesn't have a place yet."
            )}
          </p>
          <p className={cx("mt-1", stateOf(chosen, now) === "late" && "text-late-ink")}>
            {chosen.status === "AVAILABLE" ? "It's there now." : `${stateText(chosen, now)}.`}
          </p>
          {chosen.status === "AVAILABLE" && (
            <Button look="main" className="mt-4" onClick={() => setIsCheckingOut(true)}>
              Check out
            </Button>
          )}
          <CheckOutDialog open={isCheckingOut} onOpenChange={setIsCheckingOut} item={chosen} />
        </section>
      )}
      {onArrange && (
        <section className="border-t border-rule pt-4">
          <p className="mb-3 text-soft">Does it look different in your storeroom?</p>
          <Button onClick={onArrange}>Rearrange</Button>
        </section>
      )}
    </div>
  );
}

type HeldHintProps = { held: Item; there: Item | null; canSwap: boolean };

function HeldHint({ held, there, canSwap }: HeldHintProps) {
  if (!there) {
    return <>Hang {held.asset_tag} here</>;
  }
  return canSwap ? (
    <>
      Swap {held.asset_tag} and {there.asset_tag}
    </>
  ) : (
    <>{there.asset_tag} hangs here</>
  );
}

type HintProps = { x: number; y: number; width: number; children: React.ReactNode };

/** Next to the pointer. Whoever doesn't have one finds the same in the list. */
function Hint({ x, y, width, children }: HintProps) {
  const isRight = x > width - 220;
  return (
    <div
      aria-hidden="true"
      style={{ left: x, top: y }}
      className={cx(
        "pointer-events-none absolute z-10 max-w-56 rounded-md bg-paper px-3 py-2",
        "shadow-[0_6px_24px_-6px_rgb(9_38_35/70%)]",
        isRight ? "-translate-x-full -ml-3" : "ml-4",
        y > 120 ? "-translate-y-full -mt-2" : "mt-4",
      )}
    >
      {children}
    </div>
  );
}

function draftOf({ spots: _, ...rack }: Rack): RackDraft {
  return rack;
}

/** What hangs on a rack moves along with it. */
function withDraft(place: { rack: Rack; hook: Hook }, draft: RackDraft | null) {
  return draft?.id === place.rack.id
    ? { ...place, rack: { ...draft, id: place.rack.id, spots: place.rack.spots } }
    : place;
}

function useMedia(question: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const media = window.matchMedia(question);
      media.addEventListener("change", onChange);
      return () => media.removeEventListener("change", onChange);
    },
    () => window.matchMedia(question).matches,
    () => false,
  );
}

let canDrawHere: boolean | undefined;

/** Some browsers can't draw in 3D, such as in a virtual machine without a graphics card. */
function useCanDraw(): boolean {
  return useSyncExternalStore(
    () => () => {},
    () => {
      canDrawHere ??= document.createElement("canvas").getContext("webgl2") !== null;
      return canDrawHere;
    },
    () => true,
  );
}
