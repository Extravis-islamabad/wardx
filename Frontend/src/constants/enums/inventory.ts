export const PLATFORMS: { value: string; label: string }[] = [
  { value: 'cisco_ios', label: 'Cisco IOS / IOS-XE' },
  { value: 'cisco_nxos', label: 'Cisco NX-OS' },
  { value: 'huawei_vrp', label: 'Huawei VRP' },
  { value: 'h3c_comware', label: 'H3C Comware' },
  { value: 'juniper_junos', label: 'Juniper Junos' },
  { value: 'mikrotik_routeros', label: 'MikroTik RouterOS' },
  { value: 'fortinet_fortios', label: 'Fortinet FortiOS' },
  { value: 'paloalto_panos', label: 'Palo Alto PAN-OS' },
  { value: 'linux', label: 'Linux / Unix' },
  { value: 'windows', label: 'Windows' },
  { value: 'active_directory', label: 'Active Directory' },
  { value: 'postgresql', label: 'PostgreSQL' },
  { value: 'mysql', label: 'MySQL / MariaDB' },
  { value: 'mssql', label: 'SQL Server' },
  { value: 'oracle', label: 'Oracle Database' },
  { value: 'vmware_esxi', label: 'VMware ESXi' },
  { value: 'vmware_vcenter', label: 'VMware vCenter' },
  { value: 'sap', label: 'SAP (ABAP, S/4HANA)' },
  { value: 'ibm_zos', label: 'IBM z/OS (RACF)' },
  { value: 'aws', label: 'Amazon Web Services' },
  { value: 'gcp', label: 'Google Cloud' },
  { value: 'azure', label: 'Microsoft Azure (Entra ID)' },
  { value: 'generic', label: 'Other' },
];

export const DEFAULT_PLATFORM = 'cisco_ios';
export const WINDOWS = 'windows';
/** Systems without a built-in password changer; over SSH they can use a written one. */
export const OTHER = 'generic';


/** Platforms rotated over a TLS API (MikroTik API-SSL): they also pin a TLS certificate. */
export const TLS_API_PLATFORMS: readonly string[] = ['mikrotik_routeros'];
export const API_SSL_DEFAULT_PORT = 8729;
/** Platforms reached one way only; choosing one sets the protocol. */
const ONLY_PROTOCOL: Readonly<Record<string, string>> = {
  postgresql: 'db',
  mysql: 'db',
  mssql: 'db',
  oracle: 'db',
  vmware_esxi: 'https',
  vmware_vcenter: 'https',
  sap: 'https',
  ibm_zos: 'https',
  active_directory: 'ldaps',
  aws: 'api',
  gcp: 'api',
  azure: 'api',
};
/** Clouds have one address for everyone, and a key instead of a login. */
export const CLOUDS: Readonly<Record<string, { address: string; login: string }>> = {
  aws: { address: 'amazonaws.com', login: 'an access key: its id as the user name, its secret as the password' },
  gcp: { address: 'googleapis.com', login: 'a service account: its e-mail as the user name, its key file (JSON) as the password' },
  azure: { address: '', login: 'an application: its client id as the user name, its client secret as the password' },
};
export const onlyProtocol = (platform: string) => ONLY_PROTOCOL[platform] as Protocol | undefined;
/** Those whose one identity is the TLS certificate on their own port. */
const PINNED_BY_CERTIFICATE: readonly string[] = ['postgresql', 'mysql', 'mssql', 'oracle', 'active_directory'];
export const ORACLE = 'oracle';
export const SAP = 'sap';
export const usesTlsApi = (platform: string | null | undefined) => !!platform && TLS_API_PLATFORMS.includes(platform);

/** The certificate a target has to pin before its passwords change (or its desktop opens), or null when it has none. */
export const certificateName = (t: { platform: string; protocol: string; api_tls?: boolean }): string | null => {
  if (t.protocol === Protocol.RDP) return 'remote desktop certificate';
  if (t.protocol === Protocol.HTTPS) return 'web site certificate';
  if (usesTlsApi(t.platform)) return t.api_tls === false ? null : 'API-SSL certificate';
  return PINNED_BY_CERTIFICATE.includes(t.platform) && t.protocol === ONLY_PROTOCOL[t.platform]
    ? 'TLS certificate'
    : null;
};

export enum Protocol {
  SSH = 'ssh',
  TELNET = 'telnet',
  RDP = 'rdp',
  VNC = 'vnc',
  HTTPS = 'https',
  DB = 'db',
  LDAPS = 'ldaps',
  /** A cloud provider's own API. */
  API = 'api',
}

/** Passwords of a Windows remote desktop target change over the machine's own SSH server. */
export const changesOverSsh = (t: { platform: string; protocol: string }) =>
  t.platform === 'windows' && t.protocol === Protocol.RDP;
/** Whether the target has an SSH host key to pin. */
export const hasHostKey = (t: { platform: string; protocol: string }) =>
  t.protocol === Protocol.SSH || changesOverSsh(t);

/** Opened on a screen of its own in a new tab. */
export const SCREEN_PROTOCOLS: readonly string[] = [Protocol.RDP, Protocol.HTTPS];
/** What stops while a target shows another certificate than the pinned one. */
export const blockedByCertificate = (protocol: string) =>
  protocol === Protocol.RDP
    ? 'Remote desktop is'
    : protocol === Protocol.HTTPS
      ? 'Opening the site is'
      : 'Rotation and verify are';

export const SECRET_TYPES: { value: string; label: string }[] = [
  { value: 'password', label: 'Password' },
  { value: 'enable_secret', label: 'Enable secret' },
  { value: 'ssh_key', label: 'SSH private key' },
  { value: 'api_key', label: 'API key' },
  { value: 'snmp_v2c', label: 'SNMP v2c community' },
  { value: 'snmp_v3', label: 'SNMP v3 (USM)' },
];

/** SNMP accounts store a structured secret (one sealed document), not a single value. */
export const isSnmpType = (secretType: string | null | undefined) => !!secretType?.startsWith('snmp_');

export const SNMP_SECURITY_LEVELS = ['noAuthNoPriv', 'authNoPriv', 'authPriv'] as const;
export const SNMP_AUTH_PROTOCOLS = ['MD5', 'SHA', 'SHA-224', 'SHA-256', 'SHA-384', 'SHA-512'] as const;
export const SNMP_PRIV_PROTOCOLS = ['DES', '3DES', 'AES', 'AES-192', 'AES-256'] as const;

export const DEFAULT_SECRET_TYPE = 'password';

export const platformLabel = (value: string | null | undefined) =>
  PLATFORMS.find((p) => p.value === value)?.label ?? value ?? '';
