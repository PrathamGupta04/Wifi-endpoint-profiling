import { useCallback, useEffect, useState } from "react";

export function useTheme() {
  const [theme, setTheme] = useState(() => localStorage.getItem("ep_theme") || "light");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("ep_theme", theme);
  }, [theme]);

  const toggle = useCallback(() => setTheme((current) => (current === "light" ? "dark" : "light")), []);
  return [theme, toggle];
}