export type AttendanceVisit = {
  id: string;
  koha_patron_id: string;
  patron_label: string | null;
  department_id: string;
  location: string;
  check_in_device_id: string;
  check_in_device: string;
  check_out_device_id: string | null;
  check_out_device: string;
  check_in_at: string;
  check_out_at: string | null;
  visit_status: string;
  stale: boolean;
};

export type AttendanceVisitsPage = {
  items: AttendanceVisit[];
  page: number;
  per_page: number;
  total: number;
  has_next: boolean;
};

export type AttendanceActiveResponse = {
  items: AttendanceVisit[];
};

export type AttendanceExceptionVisit = {
  id: string;
  koha_patron_id: string;
  patron_label: string | null;
  visit_status: string;
  check_in_at: string;
  check_out_at: string | null;
  location: string;
  check_in_device_id: string;
  stale: boolean;
};

export type AttendanceCrossDepartment = {
  id: string;
  visit_id: string;
  koha_patron_id: string;
  open_department_id: string;
  device_id: string;
  department_id: string;
  created_at: string;
};

export type AttendanceExceptionsResponse = {
  visits: AttendanceExceptionVisit[];
  cross_department: AttendanceCrossDepartment[];
};

export type AttendanceDevice = {
  id: string;
  name: string;
  device_code: string;
  location: string;
  status: string;
  last_seen_at: string | null;
  department_id: string;
  has_active_session: boolean;
};

export type AttendanceDevicesResponse = {
  items: AttendanceDevice[];
};

export type AttendanceVisitEvent = {
  id: string;
  event_type: string;
  event_at: string;
  device_id: string;
  department_id: string;
  koha_patron_id: string;
};

export type AttendanceCorrection = {
  id: string;
  correction_type: string;
  reason: string;
  original_values: Record<string, unknown>;
  corrected_values: Record<string, unknown>;
  created_at: string;
  corrected_by: string | null;
};

export type AttendanceVisitDetailResponse = {
  visit: AttendanceVisit;
  events: AttendanceVisitEvent[];
  corrections: AttendanceCorrection[];
};

export type AttendanceActivateResponse = {
  device_id: string;
  expires_at: string;
};

export type AttendanceSessionLimits = {
  student_limit_hours: 4 | 5 | null;
  faculty_limit_hours: 4 | 5 | null;
  updated_at: string | null;
  updated_by: string | null;
};

export type VisitHistoryFilters = {
  status: string;
  device_id: string;
  patron_id: string;
  check_in_from: string;
  check_in_to: string;
};