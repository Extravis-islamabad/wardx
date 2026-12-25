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
  FileProtectOutlined,
  FileTextOutlined,
  FolderOutlined,
  FormOutlined,
  GlobalOutlined,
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
  /** What one does there, in plain words. */
  hint: string;
}

/** An area of the console: one entry of the menu, its pages as tabs in the top bar. */
export interface NavSection {
  key: string;
  label: string;
  icon: ReactNode;
  hint: string;
  /** Starts a new block of the menu. */
  apart?: boolean;
  items: NavItem[];
}

export const VAULT_SECTION = 'vault';

/** Daily work first; then setting up, in the order it is done; then looking back and settings. */
const sections: NavSection[] = [
  {
    key: 'home',
    label: 'Home',
    icon: <DashboardOutlined />,
    hint: 'An overview, and what to do next',
    items: [{ key: ROUTES.HOME, label: 'Home', icon: <DashboardOutlined />, hint: 'An overview, and what to do next' }],
  },
  {
    // Its shelves and folder tree stand beside the page (VaultPanel).
    key: VAULT_SECTION,
    label: 'Credentials',
    icon: <KeyOutlined />,
    hint: 'Passwords and keys you may use',
    items: [
      { key: ROUTES.ACCOUNTS, label: 'Credentials', icon: <KeyOutlined />, hint: 'Passwords and keys you may use: open, connect, copy' },
    ],
  },
  {
    key: 'requests',
    label: 'Requests',
    icon: <SafetyCertificateOutlined />,
    hint: 'Ask for access, approve it, give it back',
    items: [
      { key: ROUTES.REQUESTS, label: 'Access requests', icon: <SafetyCertificateOutlined />, hint: 'Ask for access, and decide what others ask for' },
      { key: ROUTES.CHECKOUTS, label: 'In use now', icon: <UnlockOutlined />, hint: 'Who holds which credential; show it or give it back' },
    ],
  },
  {
    key: 'sessions',
    label: 'Sessions',
    icon: <DesktopOutlined />,
    hint: 'Watch live connections and replay recorded ones',
    items: [
      { key: ROUTES.SESSIONS, label: 'Sessions', icon: <DesktopOutlined />, hint: 'Watch live connections and replay recorded ones' },
      { key: ROUTES.COMMAND_POLICY, label: 'Blocked commands', icon: <CodeOutlined />, hint: 'Commands nobody may run' },
    ],
  },
  {
    key: 'assets',
    label: 'Assets',
    icon: <CloudServerOutlined />,
    hint: 'Servers, network devices, databases and web sites',
    apart: true,
    items: [
      { key: ROUTES.TARGETS, label: 'Assets', icon: <CloudServerOutlined />, hint: 'Servers, network devices, databases and web sites' },
      { key: ROUTES.DISCOVERY, label: 'Find assets', icon: <RadarChartOutlined />, hint: 'Search your networks for systems and logins' },
      { key: ROUTES.SITES, label: 'Remote networks', icon: <DeploymentUnitOutlined />, hint: 'Branch offices and clouds PAMX reaches through a helper' },
    ],
  },
  {
    key: 'vault-setup',
    label: 'Vault setup',
    icon: <LockOutlined />,
    hint: 'Folders, password changes and encryption',
    items: [
      { key: ROUTES.SAFES, label: 'Folders and access', icon: <FolderOutlined />, hint: 'Who may use which credentials' },
      { key: ROUTES.ROTATION, label: 'Password changes', icon: <SyncOutlined />, hint: 'Passwords PAMX changes by itself' },
      { key: ROUTES.CHANGERS, label: 'Change scripts', icon: <CodeOutlined />, hint: 'How to change passwords on systems PAMX does not know' },
      { key: ROUTES.TEMPLATES, label: 'Credential types', icon: <FormOutlined />, hint: 'Extra details to keep with a credential' },
      { key: ROUTES.EXTRA_LOCKS, label: 'Extra locks', icon: <FileProtectOutlined />, hint: 'Credentials that not even an administrator can open' },
      { key: ROUTES.KEYS, label: 'Encryption keys', icon: <LockOutlined />, hint: 'What the vault is locked with' },
    ],
  },
  {
    key: 'users',
    label: 'User management',
    icon: <TeamOutlined />,
    hint: 'Users, roles and how people sign in',
    items: [
      { key: ROUTES.USERS, label: 'Users', icon: <TeamOutlined />, hint: 'Add people and give them a role' },
      { key: ROUTES.ROLES, label: 'Roles and rights', icon: <SafetyOutlined />, hint: 'What each kind of user may do' },
      { key: ROUTES.DIRECTORY, label: 'Active Directory', icon: <ApartmentOutlined />, hint: 'Sign in with the Windows or LDAP password' },
      { key: ROUTES.SSO, label: 'Single sign-on', icon: <LoginOutlined />, hint: 'Sign in with Microsoft, Google or Okta' },
      { key: ROUTES.SECOND_STEP, label: 'Two-step sign-in', icon: <MobileOutlined />, hint: 'Duo or a RADIUS server after the password' },
      { key: ROUTES.NETWORKS, label: 'Allowed networks', icon: <GlobalOutlined />, hint: 'Where people may sign in from' },
    ],
  },
  {
    key: 'reports',
    label: 'Reports',
    icon: <FileTextOutlined />,
    hint: 'Who did what, and when',
    apart: true,
    items: [
      { key: ROUTES.AUDIT, label: 'Activity log', icon: <AuditOutlined />, hint: 'Who did what, when and from where' },
      { key: ROUTES.REPORTS, label: 'Reports', icon: <FileTextOutlined />, hint: 'Ready-made, your own, and on a schedule' },
    ],
  },
  {
    key: 'settings',
    label: 'Settings',
    icon: <SettingOutlined />,
    hint: 'E-mail, alerts and connected systems',
    items: [
      { key: ROUTES.EVENT_RULES, label: 'Alerts and automation', icon: <ThunderboltOutlined />, hint: 'When something happens: tell people or act' },
      { key: ROUTES.MAIL, label: 'E-mail', icon: <MailOutlined />, hint: 'The mail server PAMX sends through' },
      { key: ROUTES.LOG_FORWARDING, label: 'Log forwarding', icon: <SendOutlined />, hint: 'Send the activity log to a SIEM' },
      { key: ROUTES.TICKET_SYSTEMS, label: 'Ticket systems', icon: <TagsOutlined />, hint: 'ServiceNow and BMC Remedy' },
      { key: ROUTES.APPS, label: 'Applications', icon: <ApiOutlined />, hint: 'Programs that fetch passwords by themselves' },
      { key: ROUTES.COMPANIES, label: 'Companies', icon: <BankOutlined />, hint: 'Companies that use this installation' },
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
