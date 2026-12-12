import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "FolioCase · Mission Control",
  description: "Private control room for the FolioCase documentary pipeline.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
