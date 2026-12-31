"use client";

import { Button } from "./button";

export function PrintButton() {
  return (
    <Button onClick={() => window.print()} className="print:hidden">
      Print or save as PDF
    </Button>
  );
}
