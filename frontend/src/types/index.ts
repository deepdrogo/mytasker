export type ID = number;
export type ISODateTime = string;
export type ISODate = string;

export type Priority = 'critical' | 'high' | 'normal' | 'low';
export type Visibility = 'private' | 'group';
export type TaskKind = 'personal' | 'business' | 'crypto';
/** `list` tasks belong to the Personal/Business lists (optionally linked to a project); `project` tasks live only in their project. */
export type TaskOrigin = 'list' | 'project';
export type TaskStatus = 'todo' | 'in_progress' | 'done' | 'cancelled';
export type ProjectKind = 'project' | 'active';
export type ProjectCategory = 'general' | 'startup';
export type ProjectMode = 'private' | 'group' | 'group_plus';
export type ProjectStatus = 'planned' | 'active' | 'paused' | 'completed' | 'archived';
/** Working projects board: yellow waiting, blue active, green in the working process. */
export type WorkState = 'waiting' | 'active' | 'working';
export type Role = 'owner' | 'admin' | 'member' | 'viewer';
export type RoutineKind = 'personal' | 'business';
export type TimeCategory = 'personal' | 'business' | 'fun' | 'exercise';
/** What a minute of the 24-hour cycle was spent on: a timer category, or sleep. */
export type CycleKind = TimeCategory | 'sleep';

export interface CycleSegment {
  kind: CycleKind;
  start: ISODateTime;
  end: ISODateTime;
}

/** The last 24 hours, rolling: split or shifted sleep still adds up. */
export interface CycleData {
  window_start: ISODateTime;
  window_end: ISODateTime;
  seconds: Record<CycleKind, number>;
  target_minutes: Record<'sleep' | 'business' | 'fun' | 'exercise', number>;
  tracked_seconds: number;
  free_seconds: number;
  running: { kind: CycleKind; started_at: ISODateTime } | null;
  segments: CycleSegment[];
  /** Set while a reset is newer than 24 hours: the ring counts from here instead of a day back. */
  reset_at: ISODateTime | null;
}

export interface DayTimeTally {
  date: ISODate;
  seconds: Record<CycleKind, number>;
  total: number;
}

export interface WeekTimeSummary {
  start: ISODate;
  end: ISODate;
  today: ISODate;
  seconds: Record<CycleKind, number>;
  total: number;
  days: DayTimeTally[];
}

export interface TimeHistoryItem {
  kind: CycleKind;
  start: ISODateTime;
  /** Null while it is still running. */
  end: ISODateTime | null;
  label: string;
}

/** What the 24-hour ring held when it was reset, kept for adding cycles up later. */
export interface CycleSnapshot {
  id: ID;
  started_at: ISODateTime;
  ended_at: ISODateTime;
  seconds: Record<CycleKind, number>;
  total: number;
  free_seconds: number;
}

export interface CycleSnapshotPage {
  count: number;
  results: CycleSnapshot[];
  next_page: number | null;
  /** Across every saved cycle, not only this page. */
  totals: { seconds: Record<CycleKind, number>; total: number };
}

export interface TimeHistoryPage {
  days: Array<DayTimeTally & { items: TimeHistoryItem[] }>;
  /** Pass as `before` for the next (older) page; null when there is nothing older. */
  next_before: ISODate | null;
}
export type Source =
  | 'web'
  | 'mobile_web'
  | 'telegram'
  | 'team'
  | 'share_link'
  | 'ai_web'
  | 'ai_telegram'
  | 'system';

export type HomeView = 'dashboard' | 'projects';

export interface UserPreferences {
  /** Which page is home after login: the classic dashboard, or the Working projects catalog. */
  home_view: HomeView;
  first_day_of_week: number;
  time_format: '24h' | '12h';
  default_task_type: TaskKind;
  default_reminder_minutes: number;
  business_hours_target_minutes: number;
  sleep_target_minutes: number;
  fun_target_minutes: number;
  exercise_target_minutes: number;
  /** Saturday and Sunday overrides; null = the same as a weekday. */
  weekend_business_target_minutes: number | null;
  weekend_sleep_target_minutes: number | null;
  weekend_fun_target_minutes: number | null;
  weekend_exercise_target_minutes: number | null;
  planned_bedtime: string | null;
  planned_wake_time: string | null;
  morning_summary_enabled: boolean;
  morning_summary_time: string;
  evening_summary_enabled: boolean;
  evening_summary_time: string;
  weekly_review_enabled: boolean;
  monthly_review_enabled: boolean;
  /** Run the everyday routine on Saturday and Sunday too. Off: routine pauses, rules still count. */
  routine_on_weekends: boolean;
  /** Crypto world's span on the project timeline; no start = off the calendar, no end = open-ended. */
  crypto_world_start: ISODate | null;
  crypto_world_end: ISODate | null;
}

export interface NotificationPreferences {
  mode: 'important' | 'all' | 'custom';
  telegram_enabled: boolean;
  in_app_enabled: boolean;
  on_task_created: boolean;
  on_task_completed: boolean;
  on_task_reopened: boolean;
  on_subtask_created: boolean;
  on_subtask_completed: boolean;
  on_comment_created: boolean;
  on_deadline_changed: boolean;
  on_assignment_changed: boolean;
  on_member_joined: boolean;
  on_member_removed: boolean;
  on_share_task_completed: boolean;
  on_share_opened: boolean;
  on_reminder: boolean;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
}

export interface Me {
  id: ID;
  email: string;
  full_name: string;
  display_name: string;
  timezone: string;
  locale: string;
  email_verified: boolean;
  telegram_linked: boolean;
  is_staff: boolean;
  /** Server-computed: provider configured AND this user is an administrator. */
  ai_enabled: boolean;
  /** Restricted login that only adds tasks on behalf of `principal`. */
  is_assistant: boolean;
  principal: UserRef | null;
  created_at: ISODateTime;
  preferences: UserPreferences;
  notification_preferences: NotificationPreferences;
}

export interface Assistant {
  id: ID;
  email: string;
  full_name: string;
  display_name: string;
  is_active: boolean;
  last_seen_at: ISODateTime | null;
  created_at: ISODateTime;
  tasks_created: number;
  /** Only present right after creation / password reset. Shown once, never stored. */
  password?: string;
}

export interface PublicConfig {
  require_email_verification: boolean;
  telegram_bot_username: string;
  /** Server-level availability only - use `authStore.aiEnabled()` for per-user access. */
  ai_enabled: boolean;
  ai_admins_only: boolean;
  site_url: string;
}

export interface UserRef {
  id: ID;
  display_name: string;
  email?: string;
}

export interface ProjectRef {
  id: ID;
  name: string;
  kind: ProjectKind;
  mode: ProjectMode;
}

export interface Task {
  id: ID;
  kind: TaskKind;
  origin: TaskOrigin;
  title: string;
  description: string;
  notes: string;
  status: TaskStatus;
  priority: Priority;
  visibility: Visibility;
  project: ProjectRef | null;
  parent: ID | null;
  assignee: UserRef | null;
  /** Everyone the task was handed to (People); `assignee` mirrors the first of them. */
  assignees: UserRef[];
  owner: UserRef;
  /** Who added the task; differs from `owner` for assistant-created and member-created tasks. */
  created_by: UserRef | null;
  /** `created_by` is the owner's assistant (an assistant login or an account linked as one). */
  added_by_assistant?: boolean;
  start_at: ISODateTime | null;
  due_at: ISODateTime | null;
  due_has_time: boolean;
  reminder_at: ISODateTime | null;
  estimated_minutes: number | null;
  /** Long-term work: ticked once a day, completed only when the whole thing is finished. */
  /** start_at / due_at were copied from the project calendar and move with it until set on the task itself. */
  dates_from_project: boolean;
  is_ongoing: boolean;
  /** Client work: promised to a customer. Pinned to the top of lists and collected on the Clients page. */
  is_client: boolean;
  /** Advertising work (violet): also listed on the Ads page. */
  is_ad: boolean;
  today_checked: boolean;
  /** Deliberately skipped today (recorded, breaks the streak). */
  today_skipped: boolean;
  /** All-time tally of daily check-ins: days done vs days skipped on purpose. */
  checkin_done_count: number;
  checkin_skipped_count: number;
  checkin_streak: number;
  tracked_seconds: number;
  tags: string[];
  sort_order: number;
  version: number;
  is_overdue: boolean;
  subtask_total: number;
  subtask_done: number;
  comment_count: number;
  completed_at: ISODateTime | null;
  completed_by: UserRef | null;
  completed_by_name: string | null;
  completion_source: Source | '';
  recurrence: RecurrenceRule | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  /** Reversible archive: set when the task was moved to the Archive section. */
  archived_at: ISODateTime | null;
  is_archived: boolean;
  can_edit: boolean;
  can_delete: boolean;
  /** Present when the list was requested with `include_subtasks=1` or on task detail. */
  subtasks?: Task[];
}

export interface RecurrenceRule {
  id?: ID;
  freq: 'daily' | 'weekdays' | 'weekly' | 'monthly' | 'custom';
  interval: number;
  byweekday: number[];
  bymonthday: number | null;
  until: ISODate | null;
}

export interface Project {
  id: ID;
  name: string;
  /** The project's own site; its favicon is the project's icon. */
  website: string;
  /** Same-origin URL of the stored favicon, or null: then the UI draws a generated avatar. */
  icon_url: string | null;
  description: string;
  kind: ProjectKind;
  category: ProjectCategory;
  mode: ProjectMode;
  status: ProjectStatus;
  priority: Priority;
  work_state: WorkState;
  /** Same as `work_state === 'working'`. */
  is_working: boolean;
  /** Shelf on the Working projects board. Null means the project is not in a group yet. */
  work_group_id: number | null;
  /** Advertising candidate (violet dot): also listed under Advertising work. */
  is_ad: boolean;
  start_date: ISODate | null;
  deadline: ISODate | null;
  notes: string;
  owner: UserRef;
  role: Role | null;
  /** Percent of top-level tasks done; `null` until the project has at least one task. */
  progress: number | null;
  task_total: number;
  task_done: number;
  open_tasks: number;
  member_count: number;
  prompt_count: number;
  tracked_seconds: number;
  /** Hand-made order shared by the calendar and the dashboard; 0 everywhere means "by date". */
  sort_order: number;
  version: number;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  capabilities: Record<string, boolean>;
}

export interface ProjectMember {
  id: ID;
  user: UserRef | null;
  invited_email: string;
  role: Role;
  accepted_at: ISODateTime | null;
  created_at: ISODateTime;
}

export interface Idea {
  id: ID;
  title: string;
  raw_text: string;
  improved_text: string;
  notes: string;
  category: string;
  priority: Priority;
  converted_project: ProjectRef | null;
  converted_at: ISODateTime | null;
  created_at: ISODateTime;
}

export interface PromptListItem {
  id: ID;
  title: string;
  snippet: string;
  description: string;
  category: string;
  tags: string[];
  project: ProjectRef | null;
  visibility: Visibility;
  is_favorite: boolean;
  is_archived: boolean;
  /** Used up: lives in the Done list instead of the library. */
  is_done: boolean;
  done_at: ISODateTime | null;
  body_length: number;
  version: number;
  updated_at: ISODateTime;
  created_at: ISODateTime;
  is_owner: boolean;
}

export interface Prompt extends PromptListItem {
  body: string;
  created_by: UserRef | null;
  last_edited_by: UserRef | null;
  version_count: number;
  can_edit: boolean;
}

export interface PromptVersion {
  id: ID;
  number: number;
  title: string;
  snippet: string;
  edited_by: UserRef | null;
  created_at: ISODateTime;
}

export interface RoutineItem {
  id: ID;
  routine: ID;
  kind: RoutineKind;
  name: string;
  description: string;
  target_minutes: number;
  start_time: string | null;
  end_time: string | null;
  repeat_days: number;
  order: number;
  counts_as_business: boolean;
  is_active: boolean;
  today_completed: boolean;
  today_minutes: number;
}

export interface Rule {
  id: ID;
  text: string;
  description: string;
  order: number;
  is_enabled: boolean;
  /** Daily self-check: null = not checked today, true = kept, false = broken. */
  today_kept: boolean | null;
  /** Consecutive days kept (counted from yesterday when today is not checked yet). */
  streak: number;
}

export interface TimeEntry {
  id: ID;
  category: TimeCategory;
  project: ProjectRef | null;
  task: { id: ID; title: string } | null;
  routine_item: { id: ID; name: string } | null;
  started_at: ISODateTime;
  ended_at: ISODateTime | null;
  duration_seconds: number;
  note: string;
  is_manual: boolean;
  is_running: boolean;
  source: Source;
}

export interface SleepSession {
  id: ID;
  started_at: ISODateTime;
  ended_at: ISODateTime | null;
  duration_seconds: number;
  is_running: boolean;
  is_manual: boolean;
  note: string;
}

export interface Comment {
  id: ID;
  author: UserRef;
  body: string;
  task: ID | null;
  project: ID | null;
  edited_at: ISODateTime | null;
  created_at: ISODateTime;
  can_edit: boolean;
  can_delete: boolean;
}

export interface ActivityItem {
  id: ID;
  name: string;
  actor_display: string;
  actor_kind: 'user' | 'guest' | 'ai' | 'telegram' | 'system';
  source: Source;
  target_type: string;
  target_id: ID;
  project: ProjectRef | null;
  payload: Record<string, unknown>;
  created_at: ISODateTime;
}

export interface ShareLink {
  id: ID;
  title: string;
  url: string;
  token_prefix: string;
  requires_password: boolean;
  expires_at: ISODateTime | null;
  ask_guest_name: boolean;
  allow_complete: boolean;
  allow_reopen: boolean;
  one_time: boolean;
  max_uses: number | null;
  use_count: number;
  is_active: boolean;
  revoked_at: ISODateTime | null;
  last_opened_at: ISODateTime | null;
  task_count: number;
  created_at: ISODateTime;
}

export interface GuestTask {
  id: ID;
  title: string;
  description: string;
  status: TaskStatus;
  priority: Priority;
  due_at: ISODateTime | null;
  due_has_time: boolean;
  completed_at: ISODateTime | null;
  completed_by_name: string | null;
  subtasks: GuestTask[];
}

export interface GuestShareView {
  title: string;
  requires_password: boolean;
  ask_guest_name: boolean;
  allow_complete: boolean;
  allow_reopen: boolean;
  guest_name: string | null;
  authenticated: boolean;
  tasks: GuestTask[];
  expires_at: ISODateTime | null;
}

export interface AppNotification {
  id: ID;
  category: string;
  event_name: string;
  title: string;
  body: string;
  url: string;
  payload: Record<string, unknown>;
  read_at: ISODateTime | null;
  created_at: ISODateTime;
}

export interface DayMetrics {
  date: ISODate;
  tasks_planned: number;
  tasks_completed: number;
  tasks_missed: number;
  personal_completed: number;
  business_completed: number;
  team_completed: number;
  guest_completed: number;
  business_minutes: number;
  personal_minutes: number;
  business_target_minutes: number;
  sleep_minutes: number;
  sleep_target_minutes: number;
  routine_items_total: number;
  routine_items_completed: number;
  project_minutes: Record<string, number>;
  completion_rate: number;
  routine_rate: number;
  business_target_pct: number;
}

export interface PeriodTotals extends Omit<DayMetrics, 'date'> {
  active_days: number;
  avg_business_minutes: number;
  avg_sleep_minutes: number;
}

/** One line of the project calendar on a given day: a scheduled project, or the Crypto world span. */
export interface DailyCheckinItem {
  /** `p{projectId}` or `crypto`. */
  key: string;
  subject: 'project' | 'crypto';
  label: string;
  project: { id: ID; name: string; priority: Priority; category: ProjectCategory } | null;
  start: ISODate;
  end: ISODate | null;
  checked: boolean;
  checked_at: ISODateTime | null;
  /** Consecutive ticked days up to today (or yesterday while today is still open). */
  streak: number;
}

export interface DailyCheckinHistoryItem {
  key: string;
  label: string;
  project_id: ID | null;
  subject: 'project' | 'crypto';
  checked: boolean;
}

export interface DailyCheckinHistory {
  start: ISODate;
  end: ISODate;
  /** Newest first. */
  days: Array<{ date: ISODate; done: number; total: number; items: DailyCheckinHistoryItem[] }>;
  /** Per line over the window: days ticked vs days it was on the calendar. */
  lines: Array<{ key: string; label: string; project_id: ID | null; subject: 'project' | 'crypto'; done: number; scheduled: number }>;
}

export interface TodayData {
  date: ISODate;
  now: ISODateTime;
  metrics: DayMetrics;
  streak: number;
  timer: { running: TimeEntry | null; sleep: SleepSession | null };
  /** The user's own work; nothing they handed to People. Work handed to them sits apart in `delegated`. */
  tasks: {
    /** Open work other people handed to me, ordered by giver - its own "Handed to you" block. */
    delegated: Task[];
    /** Open client work, ordered by project - the first block on the dashboard. */
    clients: Task[];
    overdue: Task[];
    due_today: Task[];
    focus: Task[];
    personal: Task[];
    business: Task[];
    upcoming: Task[];
    completed: Task[];
  };
  routine: {
    /** Weekend with the everyday routine switched off (Preferences); rules are unaffected. */
    paused: boolean;
    current_item_id: ID | null;
    business: RoutineItem[];
    personal: RoutineItem[];
  };
  rules: Rule[];
  active_projects: TodayProject[];
  /** Today's lines from the project calendar, to tick once each. */
  daily_checkins: DailyCheckinItem[];
}

export interface TodayProject {
  id: ID;
  name: string;
  priority: Priority;
  kind: ProjectKind;
  category: ProjectCategory;
  status: ProjectStatus;
  start_date: ISODate | null;
  deadline: ISODate | null;
  task_total: number | null;
  task_done: number | null;
  task_open: number | null;
  next_tasks: Array<{ id: ID; title: string; priority: Priority; due_at: ISODateTime | null; status: TaskStatus }>;
}

export interface DailyReview {
  date: ISODate;
  metrics: DayMetrics;
  previous: DayMetrics;
  projects: Record<string, string>;
}

export interface WeeklyReview {
  start_date: ISODate;
  end_date: ISODate;
  days: DayMetrics[];
  totals: PeriodTotals;
  previous_totals: PeriodTotals;
  projects: Record<string, string>;
}

export interface MonthlyReview extends WeeklyReview {
  weeks: Array<PeriodTotals & { start_date: ISODate; end_date: ISODate }>;
}

export interface TimeTotals {
  business: number;
  personal: number;
  total: number;
  sleep: number;
  start_date: ISODate;
  end_date: ISODate;
  by_project: Array<{ project_id: ID; seconds: number }>;
  by_task: Array<{ task_id: ID; seconds: number }>;
  by_routine_item: Array<{ routine_item_id: ID; seconds: number }>;
}

export interface AIToolCall {
  name: string;
  input: Record<string, unknown>;
  status?: 'ok' | 'error' | 'proposed';
  result?: unknown;
  error?: string;
}

export interface AIPending {
  tool: string;
  input: Record<string, unknown>;
  preview: { kind: string; items: string[]; summary: string };
}

export type AIActionStatus = 'pending' | 'proposed' | 'executed' | 'rejected' | 'failed';

export interface AICommandResult {
  action_id: ID;
  status: AIActionStatus;
  reply: string;
  tool_calls: AIToolCall[];
  pending_action_id: ID | null;
  pending: AIPending | null;
  changed: boolean;
}

export interface AIAction {
  id: ID;
  status: AIActionStatus;
  input_text: string;
  reply_text: string;
  tool_calls: AIToolCall[];
  result: Record<string, unknown>;
  requires_confirmation: boolean;
  error: string;
  source: Source;
  created_at: ISODateTime;
  duration_ms: number;
}

/** Someone an administrator hands work to (People page). */
export interface Person {
  id: ID;
  user: UserRef & { email: string };
  note: string;
  open_count: number;
  done_count: number;
  last_assigned_at: ISODateTime | null;
  created_at: ISODateTime;
}

/** An existing account linked as my assistant: it writes tasks into my lists from its own login. */
export interface LinkedAssistant {
  id: ID;
  user: UserRef & { email: string };
  tasks_created: number;
  created_at: ISODateTime;
}

/** Someone I write tasks for as their linked assistant - one "For <name>" page each. */
export interface Helping {
  user: UserRef;
  open_count: number;
  done_count: number;
}

/** Someone who handed work to me - one "From <name>" page each. */
export interface Delegator {
  user: UserRef;
  open_count: number;
  done_count: number;
  last_assigned_at: ISODateTime | null;
}

export interface SearchResults {
  tasks: Task[];
  projects: Project[];
  prompts: PromptListItem[];
  ideas: Idea[];
  routine_items: RoutineItem[];
}

export interface DonationAddress {
  id: ID;
  asset: string;
  network: string;
  address: string;
  memo: string;
  note: string;
}

export interface CountdownSummary {
  status: 'upcoming' | 'active' | 'finished';
  /** The user's today on the server - use it instead of the browser clock. */
  today: ISODate;
  total_days: number;
  /** 1 on the start date; 0 before the start and after the end. */
  day_number: number;
  elapsed_days: number;
  /** Days after today up to the end date: 0 on the last day. */
  days_left: number;
  days_until_start: number;
  progress: number;
  broken_days: number;
  kept_days: number;
  broken_dates: ISODate[];
  today_broken: boolean;
  clean_streak: number;
}

export interface Countdown {
  id: ID;
  title: string;
  start_date: ISODate;
  end_date: ISODate;
  show_on_dashboard: boolean;
  order: number;
  summary: CountdownSummary;
}

export interface TelegramStatus {
  linked: boolean;
  username?: string;
  first_name?: string;
  bot_username: string;
  configured: boolean;
  linked_at?: ISODateTime | null;
  last_interaction_at?: ISODateTime | null;
}
