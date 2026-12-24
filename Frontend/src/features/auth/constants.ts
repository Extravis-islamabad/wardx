/** Which code-confirmed MFA action the Security page is asking for. */
export enum MfaPromptMode {
  DISABLE = 'disable',
  REGENERATE = 'regenerate',
}

export const MFA_CODE_LENGTH = 6;

/** What a RADIUS server asks for can be longer. */
export const MFA_ANSWER_MAX_LENGTH = 128;

export const RECOVERY_CODES_COPIED = 'Copied';
