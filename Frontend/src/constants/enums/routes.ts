/** Every route the console can navigate to. Paths are part of the product contract; keep them stable. */
export enum ROUTES {
  HOME = '/',
  LOGIN = '/login',

  // Inventory
  TARGETS = '/targets',
  /** The vault: accounts by folder and shelf. */
  ACCOUNTS = '/accounts',
  ACCOUNT_DETAIL = '/accounts/:accountId',
  /** Folders (the API calls them safes). */
  SAFES = '/safes',
  /** Networks PAMX reaches through an engine there. */
  SITES = '/sites',
  TEMPLATES = '/templates',
  /** Locks that open only with somebody's own lock password. */
  EXTRA_LOCKS = '/extra-locks',
  /** Systems and accounts PAMX does not manage yet. */
  DISCOVERY = '/discovery',
  ROTATION = '/rotation',
  /** Scripts for systems PAMX has no built-in password changer for. */
  CHANGERS = '/password-changers',

  // Access
  REQUESTS = '/requests',
  CHECKOUTS = '/checkouts',

  // Sessions
  SESSIONS = '/sessions',
  COMMAND_POLICY = '/policy',
  /** What PAMX does by itself when something happens. */
  EVENT_RULES = '/event-rules',
  /** The company's mail server. */
  MAIL = '/mail',
  /** SIEMs and log servers that get the audit trail. */
  LOG_FORWARDING = '/log-forwarding',
  /** ServiceNow and BMC Remedy, asked about the tickets people give. */
  TICKET_SYSTEMS = '/ticket-systems',
  /** A remote desktop, on its own without the console around it. */
  DESKTOP = '/desktop/:accountId',

  // Audit
  AUDIT = '/audit',
  /** Reports made on a schedule. */
  REPORTS = '/reports',
  /** Puts a report together; `new` for one that is not saved yet. */
  REPORT_BUILDER = '/reports/build/:reportId',

  // Identity
  USERS = '/users',
  ROLES = '/roles',
  /** Where people may sign in from. */
  NETWORKS = '/networks',
  DIRECTORY = '/directory',
  /** Identity providers people sign in through. */
  SSO = '/single-sign-on',
  /** The company's RADIUS server or Duo. */
  SECOND_STEP = '/second-step',
  /** Application identities: the credential provider's clients (MonetX collectors). */
  APPS = '/apps',

  // Platform
  COMPANIES = '/companies',
  KEYS = '/keys',

  // Own account
  SECURITY = '/security',
  /** Where an app sends the person to agree to connect it. */
  CONNECT_APP = '/connect',
}

/** In the address (public/sw.js): a notification of the phone was opened, about such an object. */
export const ABOUT_PARAM = 'about';

/** The list filtered by what was typed in the search box. */
export const searchPath = (list: ROUTES, text: string): string => `${list}?${SEARCH_PARAM}=${encodeURIComponent(text)}`;
export const SEARCH_PARAM = 'q';

export const accountPath = (id: string): string => `${ROUTES.ACCOUNTS}/${id}`;
export const desktopPath = (accountId: string): string => `/desktop/${accountId}`;
export const vaultFolderPath = (id: string): string => `${ROUTES.ACCOUNTS}?folder=${id}`;
