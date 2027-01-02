/**
 * Typed calls of the vendors/ and services/ apps (/api/v1/vendors/).
 * Types match vendors/serializers.py and services/serializers.py;
 * the public page is in services/public.py.
 */
import { send, sendAuthed, type AuditEvent, type Page } from "./api";

export type Role = "owner" | "admin" | "staff";

export const ROLE_NAMES: Record<Role, string> = { owner: "Owner", admin: "Admin", staff: "Staff" };

export interface Vendor {
  id: string;
  name: string;
  description: string;
  email: string;
  phone_number: string;
  address: string; // where customers come to
  timezone: string;
  currency: string;
  is_verified: boolean;
  created_at: string;
}

export type VendorInput = Omit<Vendor, "id" | "is_verified" | "created_at">;

/** The company behind a business, and the state of its review. */
export interface Company {
  legal_name: string;
  country: string;
  registration_number: string;
  tax_number: string;
  address: string;
  status: "not_submitted" | "pending" | "approved" | "rejected";
  review_note: string;
  submitted_at: string | null;
  reviewed_at: string | null;
}

export type CompanyInput = Omit<Company, "status" | "review_note" | "submitted_at" | "reviewed_at">;

/** A business as seen by the current user. */
export interface Membership {
  member_id: string;
  role: Role;
  job_title: string;
  is_suspended: boolean;
  vendor: Vendor;
}

export interface Member {
  id: string;
  full_name: string;
  avatar: string | null;
  role: Role;
  job_title: string;
  is_suspended: boolean; // only the owner and admins see suspended members
  created_at: string;
}

/** An invitation the business has sent. */
export interface Invitation {
  id: string;
  email: string;
  job_title: string;
  created_at: string;
}

/** Something customers can book. Hidden ones cannot be booked. */
export interface Service {
  id: string;
  name: string;
  description: string;
  category_id: string | null;
  category: string | null; // its name
  duration_minutes: number;
  break_minutes: number; // before the next booking; customers do not see it
  price: string; // "500.00", in the currency of the business
  provider_ids: string[]; // ids of members
  providers_without_hours: string[]; // those who cannot be booked yet; staff only see themselves
  is_hidden: boolean;
  created_at: string;
}

/** The numbers are sent as typed: the backend checks them. */
export type ServiceInput =
  Pick<Service, "name" | "description" | "category_id" | "price" | "provider_ids"> & {
    duration_minutes: string;
    break_minutes: string;
  };

/** The same for all businesses. A service is in a main category or in a subcategory. */
export interface Category {
  id: string;
  name: string;
  subcategories: { id: string; name: string }[];
}

/** A category in which something can be booked. Types match services/catalog.py. */
export interface CatalogCategory {
  id: string;
  name: string;
  service_count: number; // with those of the subcategories
  subcategories: { id: string; name: string; service_count: number }[];
}

export interface CatalogService extends Pick<Service, "id" | "name" | "category" | "duration_minutes" | "price"> {
  vendor: Pick<Vendor, "id" | "name" | "address" | "currency" | "is_verified">;
}

/** What anyone sees of a business, without logging in. */
export interface PublicVendor extends Omit<Vendor, "created_at"> {
  services: Omit<Service, "category_id" | "break_minutes" | "providers_without_hours" | "is_hidden" | "created_at">[];
  staff: Pick<Member, "id" | "full_name" | "avatar" | "job_title">[]; // who can be booked
}

/** An invitation the current user has received. */
export interface MyInvitation {
  id: string;
  vendor_name: string;
  job_title: string;
  created_at: string;
}

export interface Interval {
  weekday: number; // 0 is Monday
  start_time: string; // "09:00"; the backend answers with "09:00:00"
  end_time: string; // "00:00" is midnight at the end of the day
}

export interface WorkingHours {
  timezone: string;
  intervals: Interval[];
  affected_bookings?: number; // after a change: bookings that do not fit the work time any more
}

export interface TimeOff {
  id: string;
  starts_at: string; // ISO 8601 in UTC
  ends_at: string;
  reason: string;
  created_at: string;
  affected_bookings?: number; // after adding it: see WorkingHours
}

export type TimeOffInput = Pick<TimeOff, "starts_at" | "ends_at" | "reason">;

const get = <T>(path: string) => sendAuthed<T>(`/vendors/${path}`);
const post = <T>(path: string, json?: unknown) => sendAuthed<T>(`/vendors/${path}`, { method: "POST", json });
const patch = <T>(path: string, json: unknown) => sendAuthed<T>(`/vendors/${path}`, { method: "PATCH", json });
const put = <T>(path: string, json: unknown) => sendAuthed<T>(`/vendors/${path}`, { method: "PUT", json });
const remove = (path: string) => sendAuthed<null>(`/vendors/${path}`, { method: "DELETE" });

// Ids can come from the address bar, so they are escaped.
const vendorPath = (vendorId: string) => `${encodeURIComponent(vendorId)}/`;
const memberPath = (vendorId: string, memberId: string) =>
  `${vendorPath(vendorId)}members/${encodeURIComponent(memberId)}/`;

export const vendorsApi = {
  list: () => get<Membership[]>(""),
  create: (input: VendorInput) => post<Membership>("", input),
  detail: (vendorId: string) => get<Membership>(vendorPath(vendorId)),
  update: (vendorId: string, input: Partial<VendorInput>) =>
    patch<Membership>(vendorPath(vendorId), input),

  /** Works without logging in. */
  publicPage: (vendorId: string) => send<PublicVendor>(`/public/vendors/${vendorPath(vendorId)}`),
  /** Tell the administrators that it breaks the rules. Without a login, `email` is required. */
  complain: (id: string, input: { reason: string; text: string; email?: string }, loggedIn: boolean) =>
    (loggedIn ? sendAuthed : send)<null>(`/public/vendors/${encodeURIComponent(id)}/complaints/`, { method: "POST", json: input }),

  company: (vendorId: string) => get<Company>(`${vendorPath(vendorId)}verification/`),
  /** Starts a new review, also if the company was verified before. */
  submitCompany: (vendorId: string, input: CompanyInput) =>
    put<Company>(`${vendorPath(vendorId)}verification/`, input),
  history: (vendorId: string, page: number) =>
    get<Page<AuditEvent>>(`${vendorPath(vendorId)}history/?page=${page}`),
  exportData: (vendorId: string) => post<unknown>(`${vendorPath(vendorId)}export/`),

  myInvitations: () => get<MyInvitation[]>("invitations/"),
  acceptInvitation: (id: string) => post<Membership>(`invitations/${id}/accept/`),
  declineInvitation: (id: string) => post<null>(`invitations/${id}/decline/`),

  members: (vendorId: string) => get<Member[]>(`${vendorPath(vendorId)}members/`),
  updateMember: (vendorId: string, memberId: string, input: Pick<Member, "job_title">) =>
    patch<Member>(memberPath(vendorId, memberId), input),
  setRole: (vendorId: string, memberId: string, role: Exclude<Role, "owner">) =>
    put<Member>(`${memberPath(vendorId, memberId)}role/`, { role }),
  suspendMember: (vendorId: string, memberId: string) =>
    post<Member>(`${memberPath(vendorId, memberId)}suspend/`),
  restoreMember: (vendorId: string, memberId: string) =>
    post<Member>(`${memberPath(vendorId, memberId)}restore/`),
  /** Returns the old owner's membership: they are an admin now. */
  transferOwnership: (vendorId: string, member_id: string, password: string) =>
    post<Membership>(`${vendorPath(vendorId)}transfer-ownership/`, { member_id, password }),
  /** Removes a member, or leaves the business. */
  removeMember: (vendorId: string, memberId: string) => remove(memberPath(vendorId, memberId)),

  invitations: (vendorId: string) => get<Invitation[]>(`${vendorPath(vendorId)}invitations/`),
  invite: (vendorId: string, input: Pick<Invitation, "email" | "job_title">) =>
    post<Invitation>(`${vendorPath(vendorId)}invitations/`, input),
  cancelInvitation: (vendorId: string, id: string) =>
    remove(`${vendorPath(vendorId)}invitations/${id}/`),

  categories: () => send<Category[]>("/public/categories/"),
  /** Of all businesses. `category` may be empty. */
  catalog: (category: string, page: number) =>
    send<Page<CatalogService>>(`/public/services/?${new URLSearchParams({ page: String(page), ...(category && { category }) })}`),
  catalogCategories: () => send<CatalogCategory[]>("/public/services/categories/"),
  services: (vendorId: string) => get<Service[]>(`${vendorPath(vendorId)}services/`),
  createService: (vendorId: string, input: ServiceInput) =>
    post<Service>(`${vendorPath(vendorId)}services/`, input),
  /** Also hides and shows a service; it cannot be deleted. */
  updateService: (vendorId: string, id: string, input: Partial<ServiceInput> | Pick<Service, "is_hidden">) =>
    patch<Service>(`${vendorPath(vendorId)}services/${id}/`, input),

  workingHours: (vendorId: string, memberId: string) =>
    get<WorkingHours>(`${memberPath(vendorId, memberId)}working-hours/`),
  /** Replaces the whole week. */
  setWorkingHours: (vendorId: string, memberId: string, intervals: Interval[]) =>
    put<WorkingHours>(`${memberPath(vendorId, memberId)}working-hours/`, { intervals }),

  timeOff: (vendorId: string, memberId: string) =>
    get<TimeOff[]>(`${memberPath(vendorId, memberId)}time-off/`),
  addTimeOff: (vendorId: string, memberId: string, input: TimeOffInput) =>
    post<TimeOff>(`${memberPath(vendorId, memberId)}time-off/`, input),
  removeTimeOff: (vendorId: string, memberId: string, id: string) =>
    remove(`${memberPath(vendorId, memberId)}time-off/${id}/`),
};
