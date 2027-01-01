import { Navigate, Route, Routes } from "react-router-dom";
import { RequireAuth } from "../lib/auth";
import { AdminLayout } from "./AdminLayout";
import { Dashboard } from "./Dashboard";
import { OrderDetail, SampleLabel } from "./OrderDetail";
import { Orders } from "./Orders";
import { PartEditor } from "./PartEditor";
import { Parts } from "./Parts";
import { Customers, Messages } from "./People";
import { Expenses, Reports } from "./Reports";
import { ReturnsPage } from "./Returns";
import { Emails, SettingsPage, Staff } from "./Settings";
import { Forgot, Login, SetPassword } from "./SignIn";
import { ImportPage, Receive, Reorder, Vendors } from "./Stock";

export default function AdminRoutes() {
  return (
    <Routes>
      <Route path="login" element={<Login />} />
      <Route path="forgot" element={<Forgot />} />
      <Route path="set-password" element={<SetPassword />} />
      <Route
        path="orders/:id/sample-label"
        element={
          <RequireAuth>
            <SampleLabel />
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <AdminLayout />
          </RequireAuth>
        }
      >
        <Route index element={<Dashboard />} />
        <Route path="orders" element={<Orders />} />
        <Route path="orders/:id" element={<OrderDetail />} />
        <Route path="returns" element={<ReturnsPage />} />
        <Route path="parts" element={<Parts />} />
        <Route path="parts/new" element={<PartEditor />} />
        <Route path="parts/:id" element={<PartEditor />} />
        <Route path="receive" element={<Receive />} />
        <Route path="reorder" element={<Reorder />} />
        <Route path="import" element={<ImportPage />} />
        <Route path="vendors" element={<Vendors />} />
        <Route path="customers" element={<Customers />} />
        <Route path="messages" element={<Messages />} />
        <Route path="reports" element={<Reports />} />
        <Route path="expenses" element={<Expenses />} />
        <Route path="staff" element={<Staff />} />
        <Route path="emails" element={<Emails />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/admin" replace />} />
      </Route>
    </Routes>
  );
}
