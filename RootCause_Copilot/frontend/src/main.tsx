import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./index.css";

try {
  const theme = localStorage.getItem("rootcause.theme");
  if (theme) document.documentElement.setAttribute("data-theme", theme);
} catch {
  // Storage can be blocked; the system theme still applies.
}

createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
