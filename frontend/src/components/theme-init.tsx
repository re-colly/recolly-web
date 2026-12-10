"use client";

import { useEffect } from "react";
import { useUi } from "@/lib/store";
import { isThemeId } from "@/lib/themes";

/** Syncs the store with the theme the boot script already applied. */
export function ThemeInit() {
  useEffect(() => {
    const t = document.documentElement.dataset.theme;
    if (isThemeId(t)) useUi.setState({ theme: t });
  }, []);
  return null;
}
