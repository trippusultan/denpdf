import type { Metadata } from "next";
import "../imported.css";

export const metadata: Metadata = {
  title: "denPDF",
  description: "Private PDF bindery. Originals stay on your machine.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
