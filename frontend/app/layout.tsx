import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import AppShell from "@/components/AppShell";
import { ToastProvider } from "@/components/Toaster";
import { ImagesProvider } from "@/hooks/useImages";

export const metadata: Metadata = {
  title: { default: "SatQuery AI | Satellite imagery intelligence", template: "%s | SatQuery AI" },
  description: "Explore satellite imagery, inspect geospatial evidence, ask questions and create reports with SatQuery AI.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet" />
      </head>
      <body>
        <ToastProvider>
          <ImagesProvider>
            <AppShell>{children}</AppShell>
          </ImagesProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
