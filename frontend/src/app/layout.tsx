import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "./providers";
import { ThemeInit } from "@/components/theme-init";
import { DEFAULT_THEME, themeBootScript } from "@/lib/themes";

export const metadata: Metadata = {
  title: "Recolly",
  description: "A team workspace with a shared AI agent and searchable team memory.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased" data-theme={DEFAULT_THEME} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeBootScript }} />
      </head>
      <body className="h-full">
        <Providers>
          <ThemeInit />
          {children}
        </Providers>
      </body>
    </html>
  );
}
