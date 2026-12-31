import { CanvasTexture, RepeatWrapping, SRGBColorSpace } from "three";
import type { PegState } from "@/components/board/board";
import { HOOK, heightOf, type Rack, widthOf } from "@/lib/storeroom";

export const COLORS = {
  wall: "#174b46",
  hole: "#0c2f2c",
  shadow: "#0e3532",
  enamel: "#e4f0e9",
  tape: "#ffd23f",
  late: "#ff7a4d",
  repair: "#3d6f69",
  paper: "#f7faf8",
  ink: "#14312d",
  floor: "#dbe6e0",
  air: "#eaf1ee",
};

const HOLES = HOOK / 4;

/** Four holes between two hooks, as on a real pegboard. */
export function pegboard(rack: Pick<Rack, "rows" | "columns">): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const pen = canvas.getContext("2d");
  if (pen) {
    pen.fillStyle = COLORS.wall;
    pen.fillRect(0, 0, 64, 64);
    pen.fillStyle = COLORS.hole;
    pen.beginPath();
    pen.arc(32, 32, 7, 0, 2 * Math.PI);
    pen.fill();
  }
  const texture = new CanvasTexture(canvas);
  texture.wrapS = texture.wrapT = RepeatWrapping;
  const [across, down] = [widthOf(rack) / HOLES, heightOf(rack) / HOLES];
  texture.repeat.set(across, down);
  // The same on the left as on the right.
  texture.offset.set(-(across / 2) % 1, -(down / 2) % 1);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

type Words = { texture: CanvasTexture; shape: number };
type Look = { weight: number; stretch: string; paper: string; ink: string; room: number };

const LINE = 72;

/** Words on a strip, and how many times wider than high it is. */
function strip(text: string, { weight, stretch, paper, ink, room }: Look): Words {
  const canvas = document.createElement("canvas");
  const pen = canvas.getContext("2d");
  const write = (color: string) => {
    if (pen) {
      pen.font = `${weight} ${LINE}px ${getComputedStyle(document.body).fontFamily}`;
      pen.fontStretch = stretch as CanvasFontStretch;
      pen.fillStyle = color;
      pen.textBaseline = "middle";
      pen.textAlign = "center";
    }
  };
  write(ink);
  canvas.width = Math.max(Math.ceil(pen?.measureText(text).width ?? 0) + room * LINE, 1.6 * LINE);
  canvas.height = LINE * 1.35;
  if (pen) {
    pen.fillStyle = paper;
    pen.fillRect(0, 0, canvas.width, canvas.height);
    // A new size made it forget the font.
    write(ink);
    pen.fillText(text, canvas.width / 2, canvas.height * 0.54);
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 8;
  return { texture, shape: canvas.width / canvas.height };
}

/** The name of a rack, on yellow label tape. */
export const label = (text: string) =>
  strip(text, {
    ...{ weight: 750, stretch: "expanded", room: 0.8 },
    ...{ paper: COLORS.tape, ink: COLORS.ink },
  });

const TAGS: Record<PegState, { paper: string; ink: string }> = {
  here: { paper: COLORS.enamel, ink: COLORS.ink },
  out: { paper: COLORS.paper, ink: COLORS.ink },
  mine: { paper: COLORS.tape, ink: COLORS.ink },
  late: { paper: COLORS.late, ink: COLORS.ink },
  repair: { paper: COLORS.repair, ink: COLORS.enamel },
};

/** Who has an item, on a small tag in its place. */
export const tag = (text: string, state: PegState) =>
  strip(text, { weight: 650, stretch: "condensed", room: 0.55, ...TAGS[state] });
