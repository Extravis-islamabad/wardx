import { lazy, type ReactElement } from 'react';
import { createBrowserRouter, Navigate } from 'react-router-dom';
import { ROUTES } from '@/constants/enums/routes';
import { routeAccessOf } from '@/constants/routeAccess';
import { BaseLayout } from '@/components/layout/BaseLayout';
import ProtectedRoute from '@/components/ProtectedRoute';
import SuspenseBoundary from '@/components/SuspenseBoundary';
import PageError from './PageError';

// Login sits outside the layout's Suspense, so it carries its own boundary.
const Login = lazy(() => import('@/pages/Login'));

const Dashboard = lazy(() => import('@/pages/dashboard/Dashboard'));

// Inventory
const Targets = lazy(() => import('@/pages/inventory/Targets'));
const Accounts = lazy(() => import('@/pages/inventory/Accounts'));
const AccountDetail = lazy(() => import('@/pages/inventory/AccountDetail'));
const Safes = lazy(() => import('@/pages/safes/Safes'));
const Templates = lazy(() => import('@/pages/inventory/Templates'));
const PasswordChangers = lazy(() => import('@/pages/rotation/PasswordChangers'));
const RotationJobs = lazy(() => import('@/pages/rotation/RotationJobs'));

// Access
const Requests = lazy(() => import('@/pages/access/Requests'));
const Checkouts = lazy(() => import('@/pages/access/Checkouts'));

// Sessions
const Sessions = lazy(() => import('@/pages/sessions/Sessions'));
const RemoteDesktop = lazy(() => import('@/pages/sessions/RemoteDesktop'));
const CommandPolicy = lazy(() => import('@/pages/sessions/CommandPolicy'));

// Audit
const AuditTrail = lazy(() => import('@/pages/audit/AuditTrail'));
const TicketSystems = lazy(() => import('@/pages/ticket-systems/TicketSystems'));
const ReportBuilder = lazy(() => import('@/pages/reports/ReportBuilder'));
const EventRules = lazy(() => import('@/pages/event-rules/EventRules'));
const Reports = lazy(() => import('@/pages/reports/Reports'));

// Identity
const Users = lazy(() => import('@/pages/identity/Users'));
const Roles = lazy(() => import('@/pages/identity/Roles'));
const ExtraLocks = lazy(() => import('@/pages/inventory/ExtraLocks'));
const EncryptionKeys = lazy(() => import('@/pages/identity/EncryptionKeys'));
const Sites = lazy(() => import('@/pages/inventory/Sites'));
const Discovery = lazy(() => import('@/pages/discovery/Discovery'));
const Mail = lazy(() => import('@/pages/mail/Mail'));
const LogForwarding = lazy(() => import('@/pages/log-forwarding/LogForwarding'));
const SecondStep = lazy(() => import('@/pages/identity/SecondStep'));
const SingleSignOn = lazy(() => import('@/pages/identity/SingleSignOn'));
const SignInNetworks = lazy(() => import('@/pages/identity/SignInNetworks'));
const Directory = lazy(() => import('@/pages/identity/Directory'));
const AppIdentities = lazy(() => import('@/pages/identity/AppIdentities'));

// Platform
const Companies = lazy(() => import('@/pages/platform/Companies'));

// Own account
const ConnectApp = lazy(() => import('@/pages/auth/ConnectApp'));
const Security = lazy(() => import('@/pages/auth/Security'));

/** Gates a page on its route's entry in ROUTE_ACCESS — the same gate the nav reads. */
function guard(path: ROUTES, element: ReactElement) {
  return <ProtectedRoute {...routeAccessOf(path)}>{element}</ProtectedRoute>;
}

const routes = createBrowserRouter([
  {
    path: ROUTES.LOGIN,
    errorElement: <PageError />,
    element: (
      <SuspenseBoundary>
        <Login />
      </SuspenseBoundary>
    ),
  },
  {
    path: ROUTES.CONNECT_APP,
    errorElement: <PageError />,
    element: <SuspenseBoundary>{guard(ROUTES.CONNECT_APP, <ConnectApp />)}</SuspenseBoundary>,
  },
  {
    path: ROUTES.DESKTOP,
    errorElement: <PageError />,
    element: <SuspenseBoundary>{guard(ROUTES.DESKTOP, <RemoteDesktop />)}</SuspenseBoundary>,
  },
  {
    errorElement: <PageError />,
    element: (
      <ProtectedRoute>
        <BaseLayout />
      </ProtectedRoute>
    ),
    children: [
      { path: ROUTES.HOME, element: guard(ROUTES.HOME, <Dashboard />) },
      { path: ROUTES.ACCOUNTS, element: guard(ROUTES.ACCOUNTS, <Accounts />) },
      { path: ROUTES.ACCOUNT_DETAIL, element: guard(ROUTES.ACCOUNT_DETAIL, <AccountDetail />) },
      { path: ROUTES.SAFES, element: guard(ROUTES.SAFES, <Safes />) },
      { path: ROUTES.TEMPLATES, element: guard(ROUTES.TEMPLATES, <Templates />) },
      { path: ROUTES.EXTRA_LOCKS, element: guard(ROUTES.EXTRA_LOCKS, <ExtraLocks />) },
      { path: ROUTES.CHANGERS, element: guard(ROUTES.CHANGERS, <PasswordChangers />) },
      { path: ROUTES.ROTATION, element: guard(ROUTES.ROTATION, <RotationJobs />) },
      { path: ROUTES.CHECKOUTS, element: guard(ROUTES.CHECKOUTS, <Checkouts />) },
      { path: ROUTES.REQUESTS, element: guard(ROUTES.REQUESTS, <Requests />) },
      { path: ROUTES.TARGETS, element: guard(ROUTES.TARGETS, <Targets />) },
      { path: ROUTES.SESSIONS, element: guard(ROUTES.SESSIONS, <Sessions />) },
      { path: ROUTES.COMMAND_POLICY, element: guard(ROUTES.COMMAND_POLICY, <CommandPolicy />) },
      { path: ROUTES.AUDIT, element: guard(ROUTES.AUDIT, <AuditTrail />) },
      { path: ROUTES.REPORTS, element: guard(ROUTES.REPORTS, <Reports />) },
      { path: ROUTES.TICKET_SYSTEMS, element: guard(ROUTES.TICKET_SYSTEMS, <TicketSystems />) },
      { path: ROUTES.REPORT_BUILDER, element: guard(ROUTES.REPORT_BUILDER, <ReportBuilder />) },
      { path: ROUTES.MAIL, element: guard(ROUTES.MAIL, <Mail />) },
      { path: ROUTES.LOG_FORWARDING, element: guard(ROUTES.LOG_FORWARDING, <LogForwarding />) },
      { path: ROUTES.EVENT_RULES, element: guard(ROUTES.EVENT_RULES, <EventRules />) },
      { path: ROUTES.SECURITY, element: guard(ROUTES.SECURITY, <Security />) },
      { path: ROUTES.USERS, element: guard(ROUTES.USERS, <Users />) },
      { path: ROUTES.ROLES, element: guard(ROUTES.ROLES, <Roles />) },
      { path: ROUTES.SITES, element: guard(ROUTES.SITES, <Sites />) },
      { path: ROUTES.DISCOVERY, element: guard(ROUTES.DISCOVERY, <Discovery />) },
      { path: ROUTES.SECOND_STEP, element: guard(ROUTES.SECOND_STEP, <SecondStep />) },
      { path: ROUTES.SSO, element: guard(ROUTES.SSO, <SingleSignOn />) },
      { path: ROUTES.NETWORKS, element: guard(ROUTES.NETWORKS, <SignInNetworks />) },
      { path: ROUTES.DIRECTORY, element: guard(ROUTES.DIRECTORY, <Directory />) },
      { path: ROUTES.KEYS, element: guard(ROUTES.KEYS, <EncryptionKeys />) },
      { path: ROUTES.COMPANIES, element: guard(ROUTES.COMPANIES, <Companies />) },
      { path: ROUTES.APPS, element: guard(ROUTES.APPS, <AppIdentities />) },
    ],
  },
  { path: '*', element: <Navigate to={ROUTES.HOME} replace /> },
]);

export default routes;
