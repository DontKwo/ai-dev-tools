import React from "react";
import { createRoot } from "react-dom/client";
import "@dontkwo/astryx-ui/tokens.css";
import { App } from "./App";

const rootElem = document.getElementById("root");
if (rootElem) {
  createRoot(rootElem).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>
  );
}
