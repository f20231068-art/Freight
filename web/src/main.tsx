import "@fontsource-variable/overpass";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "./styles.css";

import { MotionConfig } from "motion/react";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Shell } from "./components/Shell";
import { Inbox } from "./screens/Inbox";
import { NotBuilt } from "./screens/NotBuilt";
import { Workspace } from "./screens/Workspace";
import { StoreProvider } from "./store";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user" transition={{ duration: 0.22, ease: "easeOut" }}>
      <BrowserRouter>
        <StoreProvider>
          <Routes>
            <Route element={<Shell />}>
              <Route index element={<Inbox key="inbox" queue="inbox" />} />
              <Route path="data-review" element={<Inbox key="review" queue="review" />} />
              <Route path="exceptions" element={<Inbox key="exceptions" queue="exceptions" />} />
              <Route path="duplicates" element={<Inbox key="duplicates" queue="duplicates" />} />
              <Route path="invoices" element={<Inbox key="all" queue="all" />} />
              <Route path="invoices/:id" element={<Workspace />} />
              <Route path="purchase-orders" element={<NotBuilt title="Purchase orders" />} />
              <Route path="vendors" element={<NotBuilt title="Vendors" />} />
              <Route path="overview" element={<NotBuilt title="Overview" />} />
              <Route path="rules" element={<NotBuilt title="Rules and audit" />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </StoreProvider>
      </BrowserRouter>
    </MotionConfig>
  </StrictMode>,
);
