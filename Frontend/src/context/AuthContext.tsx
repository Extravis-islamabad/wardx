import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { tokens } from '@/lib/authStorage';
import { authKeys } from '@/features/auth/hooks/authKeys';
import { useMe, useSessionMfaStatus } from '@/features/auth/hooks/useAuthSession';
import { signWithKey } from '@/features/auth/securityKeys';
import { authService, type LoginResult, type MfaMethod, type User } from '@/services/auth-services';
import { AuthEvent, type Role } from '@/constants/enums/auth';
import { onlyForUser, turnOffPush } from '@/lib/thisDevice';

export type AccessCheck = {
  /** Module code(s). Accepted for the registry's shape; the backend does not license modules yet. */
  module?: string | string[];
  /** Permission codename(s) — any one of them passes. */
  permission?: string | string[];
};

interface AuthState {
  user: User | null;
  loading: boolean;
  /** Signed in, but the role requires MFA and it is not on yet. */
  needsMfaEnrolment: boolean;
  login: (username: string, password: string, company?: string) => Promise<void>;
  /** Back from an identity provider. */
  finishSso: (code: string, secret: string) => Promise<void>;
  /** What the second step asks for. */
  secondStep: SecondStepAsk | null;
  verifyCode: (code: string) => Promise<void>;
  verifyKey: () => Promise<void>;
  /** Waits until the person answered on their phone. */
  verifyPush: () => Promise<void>;
  cancelCode: () => void;
  adoptTokens: (access: string, refresh: string) => void;
  logout: () => Promise<void>;
  hasRole: (...roles: Role[]) => boolean;
  /** The one gate routes, nav and in-page actions read (see `constants/routeAccess.ts`). */
  canAccess: (check: AccessCheck) => boolean;
}

export interface SecondStepAsk {
  token: string;
  methods: MfaMethod[];
  /** What the company's own system is called. */
  provider: string | null;
  /** What it asks for next. */
  prompt: string | null;
}

const AuthContext = createContext<AuthState | null>(null);

const asList = (v: string | string[] | undefined): string[] => (v === undefined ? [] : Array.isArray(v) ? v : [v]);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [signedIn, setSignedIn] = useState(() => !!tokens.access());
  const [secondStep, setSecondStep] = useState<SecondStepAsk | null>(null);

  const mfaToken = secondStep?.token ?? null;
  const me = useMe(signedIn);
  const mfa = useSessionMfaStatus(signedIn);

  const clearSession = useCallback(() => {
    tokens.clear();
    setSignedIn(false);
    setSecondStep(null);
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    const onLogout = () => clearSession();
    const onEnrol = () => void queryClient.invalidateQueries({ queryKey: authKeys.mfa() });
    window.addEventListener(AuthEvent.LOGOUT, onLogout);
    window.addEventListener(AuthEvent.MFA_ENROL, onEnrol);
    return () => {
      window.removeEventListener(AuthEvent.LOGOUT, onLogout);
      window.removeEventListener(AuthEvent.MFA_ENROL, onEnrol);
    };
  }, [clearSession, queryClient]);

  const finish = useCallback((result: LoginResult) => {
    if (result.mfa_required && result.mfa_token) {
      setSecondStep({
        token: result.mfa_token,
        methods: result.mfa_methods,
        provider: result.mfa_provider,
        prompt: result.mfa_prompt,
      });
    } else if (result.access_token && result.refresh_token) {
      tokens.set({ access_token: result.access_token, refresh_token: result.refresh_token });
      setSecondStep(null);
      setSignedIn(true);
    }
  }, []);

  const login = useCallback(
    async (username: string, password: string, company?: string) =>
      finish((await authService.login(username, password, company)).data),
    [finish],
  );

  const finishSso = useCallback(
    async (code: string, secret: string) => finish((await authService.ssoFinish(code, secret)).data),
    [finish],
  );

  const verifyCode = useCallback(
    async (code: string) => {
      if (!mfaToken) throw new Error('Sign in again');
      finish((await authService.mfaVerify(mfaToken, { code })).data);
    },
    [mfaToken, finish],
  );

  const verifyKey = useCallback(async () => {
    if (!mfaToken) throw new Error('Sign in again');
    const key = await signWithKey((await authService.mfaBeginKey(mfaToken)).data);
    finish((await authService.mfaVerify(mfaToken, { key })).data);
  }, [mfaToken, finish]);

  const verifyPush = useCallback(async () => {
    if (!mfaToken) throw new Error('Sign in again');
    finish((await authService.mfaVerify(mfaToken, { push: true })).data);
  }, [mfaToken, finish]);

  const adoptTokens = useCallback(
    (access: string, refresh: string) => {
      tokens.set({ access_token: access, refresh_token: refresh });
      void queryClient.invalidateQueries();
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await turnOffPush().catch(() => undefined); // notifications are for who is signed in
      await authService.logout();
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const user = signedIn ? (me.data ?? null) : null;

  const userId = user?.id;
  useEffect(() => {
    if (userId) void onlyForUser(userId).catch(() => undefined);
  }, [userId]);

  const canAccess = useCallback(
    ({ permission }: AccessCheck) => {
      if (!user) return false;
      const required = asList(permission);
      if (!required.length) return true;
      // Server-issued: the role's bundle plus direct grants (GET /auth/me).
      const held = user.permissions ?? [];
      return required.some((p) => held.includes(p));
    },
    [user],
  );

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading: signedIn && (me.isLoading || mfa.isLoading),
      needsMfaEnrolment: !!mfa.data && mfa.data.required && !mfa.data.enabled,
      login,
      finishSso,
      secondStep,
      verifyCode,
      verifyKey,
      verifyPush,
      cancelCode: () => setSecondStep(null),
      adoptTokens,
      logout,
      hasRole: (...roles) => !!user && roles.includes(user.role),
      canAccess,
    }),
    [user, signedIn, me.isLoading, mfa.isLoading, mfa.data, mfaToken, login, finishSso, secondStep, verifyCode, verifyKey, verifyPush, adoptTokens, logout, canAccess],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth outside AuthProvider');
  return ctx;
}
