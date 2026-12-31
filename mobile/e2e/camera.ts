import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { encode } from "uqr";

const jsQR = readFileSync(require.resolve("jsqr"), "utf8");

/** Gives the browser a camera that shows whatever the test holds in front of it. */
export async function installCamera(page: Page) {
  await page.context().grantPermissions(["camera"]);
  await page.addInitScript(`(() => {
    const module = { exports: {} }; const exports = module.exports;
    ${jsQR}
    window.jsQR = module.exports.default ?? module.exports;
  })()`);
  await page.addInitScript(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 640;
    canvas.height = 640;
    const pen = canvas.getContext("2d") as CanvasRenderingContext2D;
    let squares: boolean[][] = [];
    const draw = () => {
      pen.fillStyle = "#8a9a96";
      pen.fillRect(0, 0, 640, 640);
      if (squares.length > 0) {
        const size = Math.floor(400 / squares.length);
        pen.fillStyle = "white";
        pen.fillRect(80, 80, 480, 480);
        pen.fillStyle = "black";
        for (const [y, row] of squares.entries()) {
          for (const [x, isDark] of row.entries()) {
            if (isDark) {
              pen.fillRect(120 + x * size, 120 + y * size, size, size);
            }
          }
        }
      }
    };
    setInterval(draw, 100);
    draw();
    Object.assign(window, {
      holdUp: (next: boolean[][]) => {
        squares = next;
        draw();
      },
    });
    Object.defineProperty(navigator, "mediaDevices", {
      value: {
        getUserMedia: async () => canvas.captureStream(15),
        enumerateDevices: async () => [
          { kind: "videoinput", deviceId: "1", groupId: "1", label: "Back camera" },
        ],
        getSupportedConstraints: () => ({ facingMode: true }),
        addEventListener() {},
        removeEventListener() {},
      },
    });
    // Phones read QR codes natively. This Chrome doesn't, so a small library stands in for it.
    class BarcodeDetector {
      async detect(source: ImageBitmap) {
        const { width, height } = source;
        const copy = new OffscreenCanvas(width, height).getContext(
          "2d",
        ) as OffscreenCanvasRenderingContext2D;
        copy.drawImage(source, 0, 0);
        const { data } = copy.getImageData(0, 0, width, height);
        const { jsQR } = window as unknown as {
          jsQR: (data: Uint8ClampedArray, width: number, height: number) => { data: string } | null;
        };
        const found = jsQR(data, width, height);
        if (!found) {
          return [];
        }
        const cornerPoints = [
          { x: 0, y: 0 },
          { x: 1, y: 0 },
          { x: 1, y: 1 },
          { x: 0, y: 1 },
        ];
        const boundingBox = { x: 0, y: 0, width: 1, height: 1 };
        return [{ rawValue: found.data, format: "qr_code", cornerPoints, boundingBox }];
      }
    }
    Object.assign(window, { BarcodeDetector });
  });
}

/** Holds a QR code in front of the camera until something else is held up. */
export async function holdUp(page: Page, text: string | null) {
  const squares = text ? encode(text, { ecc: "M", border: 0 }).data : [];
  await page.evaluate(
    (data) => (window as unknown as { holdUp: (data: boolean[][]) => void }).holdUp(data),
    squares,
  );
}
