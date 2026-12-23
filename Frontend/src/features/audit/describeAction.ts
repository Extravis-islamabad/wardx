/** The audit trail's action codes, in words. Codes without an entry are spelled out. */
const LABEL: Record<string, string> = {
  'access.denied': 'Was refused',
  'action.failed': 'Tried a change that failed',
  'auth.login': 'Signed in',
  'auth.logout': 'Signed out',
  'auth.mfa': 'Entered an MFA code',
  'auth.password_change': 'Changed their password',
  'audit.export': 'Exported the audit trail',
  'checkout.create': 'Checked out an account',
  'checkout.return': 'Returned an account',
  'checkout.revoke': 'Ended a check-out',
  'checkout.expire': 'Check-out expired',
  'secret.reveal': 'Revealed a password',
  'secret.emergency_reveal': 'Broke glass: revealed a password',
  'secret.inject': 'Password used by the gateway',
  'secret.set': 'Stored a password',
  'session.start': 'Started a session',
  'session.end': 'Session ended',
  'session.terminate': 'Ended a live session',
  'session.command_blocked': 'Ran a blocked command',
  'session.recording_view': 'Watched a recording',
  'safe.create': 'Created a folder',
  'safe.update': 'Changed a folder',
  'safe.move': 'Moved a folder',
  'safe.policy_update': "Changed a folder's approval policy",
  'safe.rotation_policy_update': "Changed a folder's rotation policy",
  'safe_member.add': 'Added a folder member',
  'safe_member.update': "Changed a member's permissions",
  'safe_member.remove': 'Removed a folder member',
  'accounts.open_account': 'Opened an account',
  'account.fields_update': "Changed an account's details",
  'template.create': 'Created a template',
  'template.update': 'Changed a template',
  'template.delete': 'Deleted a template',
  'network.create': 'Added a sign-in network',
  'network.update': 'Changed a sign-in network',
  'network.delete': 'Removed a sign-in network',
  'network.clear': 'Removed every sign-in network from the server',
  'tenant.create': 'Added a company',
  'tenant.update': 'Changed a company',
  'user.grant': 'Granted break-glass',
  'user.revoke': 'Revoked break-glass',
};

const AREA: Record<string, string> = {
  accounts: 'accounts',
  alerts: 'security alerts',
  apps: 'applications',
  audit: 'the audit trail',
  checkouts: 'check-outs',
  command_rules: 'command rules',
  dashboard: 'the dashboard',
  directory: 'the directory settings',
  emergency: 'the break-glass list',
  health: 'system health',
  requests: 'access requests',
  roles: 'roles',
  rotation: 'password rotation',
  safes: 'folders',
  sessions: 'sessions',
  sign_in_networks: 'sign-in networks',
  targets: 'targets',
  templates: 'templates',
  tenants: 'companies',
  users: 'users',
};

const OBJECT: Record<string, string> = {
  account: 'an account',
  app: 'an application',
  rotation_job: 'a rotation job',
  safe: 'a folder',
  session: 'a session',
  target: 'a target',
};

export function describeAction(action: string, objectType?: string | null): string {
  const known = LABEL[action];
  if (known) return known;
  const [area = '', verb = ''] = action.split('.');
  if (verb === 'view') return `Viewed ${(objectType && OBJECT[objectType]) ?? AREA[area] ?? area.replace(/_/g, ' ')}`;
  const words = `${area} ${verb}`.replace(/_/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
