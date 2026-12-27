import "@fontsource/alata/latin-400.css";
import "@fontsource-variable/instrument-sans";
// latin-ext holds the rupee sign.
import "@fontsource/red-hat-mono/latin-500.css";
import "@fontsource/red-hat-mono/latin-ext-500.css";
import "./styles.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
