/** Shapes returned by the API. Money is always whole cents. */

export type User = { id: number; email: string; name: string; role: string; permissions: string[] };
export type SessionInfo = { user: User; csrf_token: string };

export type Hours = Record<string, { open: string; close: string } | null>;
export type PublicStore = {
  name: string;
  tagline: string | null;
  phone: string | null;
  email: string | null;
  address_line1: string | null;
  address_line2: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  hours: Hours;
  about_text: string | null;
  shipping_policy: string | null;
  returns_policy: string | null;
  privacy_policy: string | null;
  terms_text: string | null;
  return_window_days: number;
  ship_flat_cents: number;
  ship_free_over_cents: number | null;
  pickup_enabled: boolean;
  logo_url: string | null;
  test_mode: boolean;
};

export type Fitment = {
  year_from: number;
  year_to: number;
  make: string;
  model: string;
  engine: string | null;
  notes: string | null;
};

export type PartCard = {
  id: number;
  sku: string;
  slug: string;
  name: string;
  brand: string | null;
  part_number: string | null;
  condition: string;
  grade: string | null;
  price_cents: number;
  compare_at_cents: number | null;
  core_charge_cents: number;
  universal: boolean;
  pickup_only: boolean;
  available: number;
  thumb_url: string | null;
};
export type PartDetail = PartCard & {
  description: string | null;
  condition_note: string | null;
  warranty_months: number;
  weight_oz: number;
  category: { name: string; slug: string } | null;
  cross_numbers: string[];
  photos: { url: string; thumb_url: string; width: number; height: number }[];
  fitments: Fitment[];
  related: PartCard[];
};
export type Facet = { value: string; label: string; count: number };
export type SearchResult = {
  items: PartCard[];
  total: number;
  page: number;
  pages: number;
  facets: { categories: Facet[]; brands: Facet[]; conditions: Facet[] };
};
export type HomeData = {
  categories: { slug: string; name: string; count: number; thumb_url: string | null }[];
  newest: PartCard[];
};

export type Method = "ship" | "pickup";
export type QuoteLine = {
  part_id: number;
  quantity: number;
  problem: null | "gone" | "sold_out" | "fewer" | "pickup_only";
  name?: string;
  slug?: string;
  sku?: string;
  price_cents?: number;
  core_charge_cents?: number;
  available?: number;
  thumb_url?: string | null;
};
export type Quote = {
  lines: QuoteLine[];
  goods_cents: number;
  cores_cents: number;
  shipping_cents: number;
  tax_cents: number | null;
  total_cents: number;
  free_shipping_in_cents: number | null;
  pickup_enabled: boolean;
};

export type OrderItem = {
  id: number;
  part_id: number;
  sku: string;
  name: string;
  slug: string;
  quantity: number;
  unit_cents: number;
  core_cents: number;
  thumb_url: string | null;
};
export type ReturnInfo = {
  id: number;
  number: string;
  status: string;
  reason: string;
  answer: string | null;
  refund_cents: number;
  created_at: string;
  items: { id: number; name: string; sku: string; quantity: number; resellable: boolean | null }[];
};
type OrderBase = {
  number: string | null;
  status: string;
  method: Method;
  name: string;
  email: string;
  phone: string | null;
  vehicle: string | null;
  customer_note: string | null;
  ship_line1: string | null;
  ship_line2: string | null;
  ship_city: string | null;
  ship_state: string | null;
  ship_postal_code: string | null;
  goods_cents: number;
  cores_cents: number;
  shipping_cents: number;
  tax_cents: number | null;
  total_cents: number;
  paid_cents: number;
  refunded_cents: number;
  placed_at: string | null;
};
export type CustomerOrder = OrderBase & {
  items: OrderItem[];
  pay_url: string | null;
  can_cancel: boolean;
  returnable: Record<string, number>;
  events: { message: string; at: string }[];
  returns: ReturnInfo[];
  tracking: { carrier: string; number: string; url: string | null } | null;
  pickup: { lines: string[]; instructions: string | null } | null;
};

export type StaffReturn = ReturnInfo & { suggested_refund_cents: number };
export type StaffOrder = OrderBase & {
  id: number;
  attention: string | null;
  customer_id: number | null;
  items: (OrderItem & { bin: string | null; on_hand: number; unit_cost_cents?: number | null })[];
  events: { message: string; at: string; user: string | null; public: boolean }[];
  returns: StaffReturn[];
  returnable: Record<string, number>;
  payment: {
    status: string;
    amount_cents: number;
    refunded_cents: number;
    provider_id: string | null;
    refunds: { amount_cents: number; note: string | null; created_at: string }[];
  } | null;
  weight_oz: number;
  box: [number, number, number] | null;
  shipment: {
    status: string;
    carrier: string;
    service: string | null;
    tracking_number: string;
    tracking_url: string | null;
    has_label: boolean;
    cost_cents: number | null;
  } | null;
  labels_available: boolean;
};
export type OrderRow = {
  id: number;
  number: string;
  status: string;
  name: string;
  email: string;
  method: Method;
  total_cents: number;
  refunded_cents: number;
  placed_at: string;
  attention: boolean;
  units: number;
  summary: string;
  ship_state: string | null;
};
export type Counts = { to_pack: number; to_ship: number; ready: number; attention: number; returns: number };

export type StaffPartRow = PartCard & {
  status: string;
  on_hand: number;
  reserved: number;
  bin: string | null;
  reorder_at: number | null;
  category: string | null;
  average_cost_cents: number | null;
};
export type StaffPart = StaffPartRow & {
  category_id: number | null;
  vendor_id: number | null;
  description: string | null;
  condition_note: string | null;
  weight_oz: number;
  length_in: number | null;
  width_in: number | null;
  height_in: number | null;
  warranty_months: number;
  cross_numbers: string[];
  fitments: Fitment[];
  photos: { id: number; url: string; thumb_url: string }[];
};
export type Category = { id: number; name: string; slug: string; position: number; parts: number };
export type Vendor = {
  id: number;
  name: string;
  phone: string | null;
  email: string | null;
  website: string | null;
  account_number: string | null;
  notes: string | null;
  archived: boolean;
};
export type DayTotal = { date: string; orders: number; total_cents: number };
