import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AIO Karaoke",
  description: "A local-first karaoke workspace",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
