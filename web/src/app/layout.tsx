import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { archivo, archivoExtended } from "./fonts";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Kitroom", template: "%s | Kitroom" },
  description: "Know what's out, who has it, and when it's back.",
};
// Every page is made for one request, because its scripts carry that request's nonce (see proxy.ts).
export const dynamic = "force-dynamic";
export const viewport: Viewport = { themeColor: "#174b46" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${archivo.variable} ${archivoExtended.variable}`}>
      <body>{children}</body>
    </html>
  );
}
