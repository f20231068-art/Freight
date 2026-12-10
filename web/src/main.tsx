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
import { FilterProvider } from "./filters";
import { Approved } from "./screens/Approved";
import { Compare } from "./screens/Compare";
import { Duplicates } from "./screens/Duplicates";
import { Inbox } from "./screens/Inbox";
import { LiveCheck } from "./screens/LiveCheck";
import { Logs } from "./screens/Logs";
import { PoForm } from "./screens/PoForm";
import { PurchaseOrderPage, PurchaseOrders } from "./screens/PurchaseOrders";
import { Rejected } from "./screens/Rejected";
import { Settings } from "./screens/Settings";
import { TaxRules } from "./screens/TaxRules";
import { RecycleBin } from "./screens/RecycleBin";
import { VendorPage, Vendors } from "./screens/Vendors";
import { Workspace } from "./screens/Workspace";
import { StoreProvider } from "./store";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user" transition={{ duration: 0.22, ease: "easeOut" }}>
      <BrowserRouter>
        <StoreProvider>
          <FilterProvider>
          <Routes>
            <Route element={<Shell />}>
              <Route index element={<Inbox key="inbox" queue="inbox" />} />
              <Route path="data-review" element={<Inbox key="review" queue="review" />} />
              <Route path="exceptions" element={<Inbox key="exceptions" queue="exceptions" />} />
              <Route path="duplicates" element={<Duplicates />} />
              <Route path="duplicates/:id" element={<Compare />} />
              <Route path="approved" element={<Approved />} />
              <Route path="rejected" element={<Rejected />} />
              <Route path="invoices" element={<Inbox key="all" queue="all" />} />
              <Route path="invoices/:id" element={<Workspace />} />
              <Route path="invoices/:id/logs" element={<Logs />} />
              <Route path="purchase-orders" element={<PurchaseOrders />} />
              <Route path="purchase-orders/new" element={<PoForm />} />
              <Route path="purchase-orders/:po" element={<PurchaseOrderPage />} />
              <Route path="purchase-orders/:po/edit" element={<PoForm />} />
              <Route path="vendors" element={<Vendors />} />
              <Route path="vendors/:id" element={<VendorPage />} />
              <Route path="recycle-bin" element={<RecycleBin />} />
              <Route path="live" element={<LiveCheck />} />
              <Route path="tax-rules" element={<TaxRules />} />
              <Route path="settings" element={<Settings />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
          </FilterProvider>
        </StoreProvider>
      </BrowserRouter>
    </MotionConfig>
  </StrictMode>,
);
