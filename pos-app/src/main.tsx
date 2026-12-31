import React from "react";
import ReactDOM from "react-dom/client";
import "@fontsource/figtree/400.css";
import "@fontsource/figtree/500.css";
import "@fontsource/figtree/600.css";
import "@fontsource/ibm-plex-sans-arabic/400.css";
import "@fontsource/ibm-plex-sans-arabic/500.css";
import "@fontsource/ibm-plex-sans-arabic/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import App from "./App";
import { CustomerDisplayView } from "./components/CustomerDisplayView";
import { CustomerStorefrontView } from "./components/CustomerStorefrontView";
import { TillGate } from "./components/TillGate";
import "./styles.css";

const params = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
const isCfdWindow = params?.get("cfd") === "1";
const isShopWindow = params?.get("shop") === "1";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {isCfdWindow ? <CustomerDisplayView /> : isShopWindow ? <CustomerStorefrontView /> : <TillGate><App /></TillGate>}
  </React.StrictMode>
);

// The dev server must always serve fresh code, so the offline shell is for built apps only.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    void navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
