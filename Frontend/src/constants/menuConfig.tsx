import {
  ApartmentOutlined,
  ApiOutlined,
  AuditOutlined,
  BankOutlined,
  CloudServerOutlined,
  CodeOutlined,
  DeploymentUnitOutlined,
  DashboardOutlined,
  DesktopOutlined,
  FileTextOutlined,
  FolderOutlined,
  FormOutlined,
  GlobalOutlined,
  HistoryOutlined,
  KeyOutlined,
  LockOutlined,
  LoginOutlined,
  MailOutlined,
  MobileOutlined,
  RadarChartOutlined,
  SafetyCertificateOutlined,
  SafetyOutlined,
  SendOutlined,
  SettingOutlined,
  SyncOutlined,
  TagsOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  UnlockOutlined,
} from '@ant-design/icons';
import type { ReactNode } from 'react';
import { ROUTES } from './enums/routes';
import { routeAccessOf, type RouteAccessConfig } from './routeAccess';

export interface NavItem {
  key: ROUTES;
  label: string;
  icon: ReactNode;
}

/** An area of the console: a sidebar entry that lists its pages while it is open. */
export interface NavSection {
  key: string;
  label: string;
  icon: ReactNode;
  items: NavItem[];
}

export const VAULT_SECTION = 'vault';

const sections: NavSection[] = [
  {
    key: 'overview',
    label: 'Overview',
    icon: <DashboardOutlined />,
    items: [{ key: ROUTES.HOME, label: 'Dashboard', icon: <DashboardOutlined /> }],
  },
  {
    // Its panel is the shelves and the folder tree (VaultPanel).
    key: VAULT_SECTION,
    label: 'Vault',
    icon: <KeyOutlined />,
    items: [{ key: ROUTES.ACCOUNTS, label: 'Accounts', icon: <KeyOutlined /> }],
  },
  {
    key: 'approvals',
    label: 'Approvals',
    icon: <SafetyCertificateOutlined />,
    items: [{ key: ROUTES.REQUESTS, label: 'Requests', icon: <SafetyCertificateOutlined /> }],
  },
  {
    key: 'activity',
    label: 'Activity',
    icon: <HistoryOutlined />,
    items: [
      { key: ROUTES.CHECKOUTS, label: 'Check-outs', icon: <UnlockOutlined /> },
      { key: ROUTES.SESSIONS, label: 'Sessions', icon: <DesktopOutlined /> },
      { key: ROUTES.ROTATION, label: 'Password rotation', icon: <SyncOutlined /> },
      { key: ROUTES.AUDIT, label: 'Audit trail', icon: <AuditOutlined /> },
      { key: ROUTES.REPORTS, label: 'Reports', icon: <FileTextOutlined /> },
    ],
  },
  {
    key: 'people',
    label: 'People',
    icon: <TeamOutlined />,
    items: [
      { key: ROUTES.USERS, label: 'Users', icon: <TeamOutlined /> },
      { key: ROUTES.ROLES, label: 'Roles', icon: <SafetyOutlined /> },
      { key: ROUTES.NETWORKS, label: 'Sign-in networks', icon: <GlobalOutlined /> },
      { key: ROUTES.DIRECTORY, label: 'Directory', icon: <ApartmentOutlined /> },
      { key: ROUTES.SSO, label: 'Single sign-on', icon: <LoginOutlined /> },
      { key: ROUTES.SECOND_STEP, label: 'Second step', icon: <MobileOutlined /> },
      { key: ROUTES.APPS, label: 'Applications', icon: <ApiOutlined /> },
    ],
  },
  {
    key: 'setup',
    label: 'Setup',
    icon: <SettingOutlined />,
    items: [
      { key: ROUTES.SAFES, label: 'Folders', icon: <FolderOutlined /> },
      { key: ROUTES.TARGETS, label: 'Targets', icon: <CloudServerOutlined /> },
      { key: ROUTES.SITES, label: 'Sites', icon: <DeploymentUnitOutlined /> },
      { key: ROUTES.DISCOVERY, label: 'Discovery', icon: <RadarChartOutlined /> },
      { key: ROUTES.TEMPLATES, label: 'Templates', icon: <FormOutlined /> },
      { key: ROUTES.CHANGERS, label: 'Password changers', icon: <SyncOutlined /> },
      { key: ROUTES.COMMAND_POLICY, label: 'Command policy', icon: <CodeOutlined /> },
      { key: ROUTES.EVENT_RULES, label: 'Event rules', icon: <ThunderboltOutlined /> },
      { key: ROUTES.MAIL, label: 'E-mail', icon: <MailOutlined /> },
      { key: ROUTES.LOG_FORWARDING, label: 'Log forwarding', icon: <SendOutlined /> },
      { key: ROUTES.TICKET_SYSTEMS, label: 'Ticket systems', icon: <TagsOutlined /> },
      { key: ROUTES.KEYS, label: 'Encryption keys', icon: <LockOutlined /> },
      { key: ROUTES.COMPANIES, label: 'Companies', icon: <BankOutlined /> },
    ],
  },
];

/** `canAccess` from `useAuth()` — passed in because this file can't call hooks. */
type CanAccess = (_check: RouteAccessConfig) => boolean;

/** The sections with at least one page the user can open, and only those pages. */
export function getAccessibleSections(canAccess: CanAccess): NavSection[] {
  return sections
    .map((s) => ({ ...s, items: s.items.filter((i) => canAccess(routeAccessOf(i.key))) }))
    .filter((s) => s.items.length > 0);
}

/** Where a signed-in user starts: the first page they can open, or their own security page. */
export const landingRoute = (canAccess: CanAccess): ROUTES =>
  getAccessibleSections(canAccess)[0]?.items[0]?.key ?? ROUTES.SECURITY;

const covers = (item: NavItem, pathname: string) =>
  pathname === item.key || (item.key !== ROUTES.HOME && pathname.startsWith(`${item.key}/`));

/** Where a path sits; pages outside the nav (own security) belong to no section. */
export function locate(all: NavSection[], pathname: string): { section?: NavSection; item?: NavItem } {
  for (const section of all) {
    const item = section.items.find((i) => covers(i, pathname));
    if (item) return { section, item };
  }
  return {};
}
