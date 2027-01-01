import { MutationCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import "./index.css";
import { LinkButton, Loading, useTitle } from "./components/ui";
import { ApiError } from "./lib/api";
import { AuthProvider } from "./lib/auth";
import { CartPage } from "./store/Cart";
import { CheckoutPage } from "./store/Checkout";
import { Home } from "./store/Home";
import { About, Contact, DemoPay, FindOrders, Policies } from "./store/Info";
import { OrderPage } from "./store/OrderPage";
import { PartPage } from "./store/PartPage";
import { Shop } from "./store/Shop";
import { StoreLayout } from "./store/StoreLayout";

// Shoppers never download the dashboard.
const AdminRoutes = lazy(() => import("./admin/AdminRoutes"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2 },
  },
  // After any successful change, refresh what's on screen. Simple invalidation is more
  // reliable than hand-tuned cache updates.
  mutationCache: new MutationCache({
    onSuccess: () => {
      queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    },
  }),
});

function NotFound() {
  useTitle("Page not found");
  return (
    <div className="wrap py-16">
      <h1 className="mb-5 font-display text-4xl font-bold">Page not found</h1>
      <LinkButton to="/shop" variant="primary">
        Shop parts
      </LinkButton>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route
            path="/admin/*"
            element={
              <AuthProvider>
                <Suspense fallback={<Loading />}>
                  <AdminRoutes />
                </Suspense>
              </AuthProvider>
            }
          />
          <Route element={<StoreLayout />}>
            <Route index element={<Home />} />
            <Route path="shop" element={<Shop />} />
            <Route path="parts/:slug" element={<PartPage />} />
            <Route path="cart" element={<CartPage />} />
            <Route path="checkout" element={<CheckoutPage />} />
            <Route path="order/:token" element={<OrderPage />} />
            <Route path="find-orders" element={<FindOrders />} />
            <Route path="about" element={<About />} />
            <Route path="contact" element={<Contact />} />
            <Route path="policies" element={<Policies />} />
            <Route path="demo-pay/:id" element={<DemoPay />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
