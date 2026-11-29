// MyTasker — route table. Landing is public, everything else lives behind ProtectedLayout.
// Built by drogoz · https://github.com/deepdrogo/mytasker

import { Navigate, type RouteDefinition } from '@solidjs/router';
import { lazy } from 'solid-js';
import { AuthLayout } from '~/layouts/AuthLayout';
import { ProtectedLayout } from '~/app/ProtectedLayout';

const Dashboard = lazy(() => import('~/routes/Dashboard'));
const TasksToday = lazy(() => import('~/routes/tasks/Today'));
const TasksTomorrow = lazy(() => import('~/routes/tasks/Tomorrow'));
const TasksDay = lazy(() => import('~/routes/tasks/Day'));
const TasksNew = lazy(() => import('~/routes/tasks/New'));
const Ads = lazy(() => import('~/routes/Ads'));
const TasksPersonal = lazy(() => import('~/routes/tasks/Personal'));
const TasksBusiness = lazy(() => import('~/routes/tasks/Business'));
const TasksCrypto = lazy(() => import('~/routes/tasks/Crypto'));
const TasksUpcoming = lazy(() => import('~/routes/tasks/Upcoming'));
const TasksCompleted = lazy(() => import('~/routes/tasks/Completed'));
const TasksAll = lazy(() => import('~/routes/tasks/All'));
const TasksNoDate = lazy(() => import('~/routes/tasks/NoDate'));
const TasksCalendar = lazy(() => import('~/routes/tasks/Calendar'));
const TasksClients = lazy(() => import('~/routes/tasks/Clients'));
const TasksArchive = lazy(() => import('~/routes/tasks/Archive'));
const People = lazy(() => import('~/routes/People'));
const From = lazy(() => import('~/routes/From'));
const ForPrincipal = lazy(() => import('~/routes/For'));
const ProjectsWorking = lazy(() => import('~/routes/projects/Working'));
const ProjectsActive = lazy(() => import('~/routes/projects/Active'));
const ProjectsAll = lazy(() => import('~/routes/projects/All'));
const ProjectsCanvas = lazy(() => import('~/routes/projects/Canvas'));
const ProjectsCheckins = lazy(() => import('~/routes/projects/Checkins'));
const ProjectsStartups = lazy(() => import('~/routes/projects/Startups'));
const Ideas = lazy(() => import('~/routes/projects/Ideas'));
const ProjectDetail = lazy(() => import('~/routes/projects/Detail'));
const Prompts = lazy(() => import('~/routes/prompts/List'));
const PromptDetail = lazy(() => import('~/routes/prompts/Detail'));
const RoutinePersonal = lazy(() => import('~/routes/routine/Personal'));
const RoutineBusiness = lazy(() => import('~/routes/routine/Business'));
const Rules = lazy(() => import('~/routes/routine/Rules'));
const Countdowns = lazy(() => import('~/routes/Countdowns'));
const InsightsDaily = lazy(() => import('~/routes/insights/Daily'));
const InsightsWeekly = lazy(() => import('~/routes/insights/Weekly'));
const InsightsMonthly = lazy(() => import('~/routes/insights/Monthly'));
const InsightsTime = lazy(() => import('~/routes/insights/Time'));
const TimeHistory = lazy(() => import('~/routes/time/History'));
const AIPage = lazy(() => import('~/routes/AI'));
const Settings = lazy(() => import('~/routes/settings/Settings'));
const Donate = lazy(() => import('~/routes/Donate'));
const Login = lazy(() => import('~/routes/auth/Login'));
const Register = lazy(() => import('~/routes/auth/Register'));
const ForgotPassword = lazy(() => import('~/routes/auth/ForgotPassword'));
const ResetPassword = lazy(() => import('~/routes/auth/ResetPassword'));
const VerifyEmail = lazy(() => import('~/routes/auth/VerifyEmail'));
const SharePage = lazy(() => import('~/routes/share/SharePage'));
const Landing = lazy(() => import('~/routes/Landing'));
const Support = lazy(() => import('~/routes/Support'));
const NotFound = lazy(() => import('~/routes/NotFound'));

export const routes: RouteDefinition[] = [
  // Public landing; signed-in users are bounced straight to /dashboard inside the component.
  { path: '/', component: Landing },
  // Public: donation addresses + author contact, reachable from the landing without an account.
  { path: '/support', component: Support },
  {
    path: '/',
    component: ProtectedLayout,
    children: [
      { path: '/dashboard', component: Dashboard },
      // Today / Tomorrow are plain task lists: only what is due on that day (Today also carries overdue work).
      { path: '/today', component: TasksToday },
      { path: '/tomorrow', component: TasksTomorrow },
      { path: '/day/:date?', component: TasksDay },
      { path: '/tasks', component: () => <Navigate href="/tasks/all" /> },
      { path: '/tasks/new', component: TasksNew },
      { path: '/tasks/clients', component: TasksClients },
      // Advertising work: ad-candidate companies (the violet dot) and every ad task.
      { path: '/ads', component: Ads },
      // People: administrators hand work to other accounts; each receiver gets a "From <name>" page.
      { path: '/people', component: People },
      { path: '/from/:ownerId', component: From },
      // Linked assistants: write tasks into someone's lists from your own account.
      { path: '/for/:principalId', component: ForPrincipal },
      { path: '/tasks/personal', component: TasksPersonal },
      { path: '/tasks/business', component: TasksBusiness },
      { path: '/tasks/crypto', component: TasksCrypto },
      { path: '/tasks/upcoming', component: TasksUpcoming },
      { path: '/tasks/completed', component: TasksCompleted },
      { path: '/tasks/archive', component: TasksArchive },
      { path: '/tasks/all', component: TasksAll },
      { path: '/tasks/no-date', component: TasksNoDate },
      { path: '/tasks/calendar', component: TasksCalendar },
      { path: '/projects', component: () => <Navigate href="/projects/active" /> },
      { path: '/projects/working', component: ProjectsWorking },
      { path: '/projects/active', component: ProjectsActive },
      { path: '/projects/startups', component: ProjectsStartups },
      { path: '/projects/all', component: ProjectsAll },
      { path: '/projects/canvas', component: ProjectsCanvas },
      { path: '/projects/checkins', component: ProjectsCheckins },
      { path: '/projects/ideas', component: Ideas },
      { path: '/projects/:id/*tab', component: ProjectDetail },
      { path: '/prompts', component: Prompts },
      { path: '/prompts/:id', component: PromptDetail },
      { path: '/routine', component: () => <Navigate href="/routine/personal" /> },
      { path: '/routine/personal', component: RoutinePersonal },
      { path: '/routine/business', component: RoutineBusiness },
      { path: '/routine/rules', component: Rules },
      { path: '/countdowns', component: Countdowns },
      { path: '/insights', component: () => <Navigate href="/insights/daily" /> },
      { path: '/insights/daily', component: InsightsDaily },
      { path: '/insights/weekly', component: InsightsWeekly },
      { path: '/insights/monthly', component: InsightsMonthly },
      { path: '/insights/time', component: InsightsTime },
      { path: '/time/history', component: TimeHistory },
      { path: '/ai', component: AIPage },
      { path: '/donate', component: Donate },
      { path: '/settings/*section', component: Settings },
      { path: '/settings', component: Settings },
    ],
  },
  {
    path: '/auth',
    component: AuthLayout,
    children: [
      { path: '/', component: () => <Navigate href="/auth/login" /> },
      { path: '/login', component: Login },
      { path: '/register', component: Register },
      { path: '/forgot', component: ForgotPassword },
      { path: '/reset', component: ResetPassword },
      { path: '/verify', component: VerifyEmail },
    ],
  },
  { path: '/s/:token', component: SharePage },
  { path: '*404', component: NotFound },
];
