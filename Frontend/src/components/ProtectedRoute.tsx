import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '@/context/AuthContext';
import { landingRoute } from '@/constants/menuConfig';
import { ROUTE_ACCESS } from '@/constants/routeAccess';
import { ABOUT_PARAM, ROUTES } from '@/constants/enums/routes';
import { rememberPlace } from '@/lib/afterLogin';
import { PageLoader } from '@/components/SuspenseBoundary';

type Props = {
  children: React.ReactNode;
  /** Required module code(s). */
  module?: string | string[];
  /** Required permission codename(s) — user must have at least one. */
  permission?: string | string[];
};

const ProtectedRoute: React.FC<Props> = ({ children, module, permission }) => {
  const { user, loading, needsMfaEnrolment, canAccess } = useAuth();
  const { pathname, search, hash } = useLocation();

  if (loading) return <PageLoader />;
  // From an app that asks to be connected, or a notification on the phone.
  const fromOutside = pathname === ROUTES.CONNECT_APP || new URLSearchParams(search).has(ABOUT_PARAM);
  if (!user && fromOutside) rememberPlace(pathname + search + hash);
  if (!user) return <Navigate to={ROUTES.LOGIN} replace />;

  // A role that requires MFA can only reach the Security page until it is on.
  if (needsMfaEnrolment && pathname !== ROUTES.SECURITY) {
    return <Navigate to={ROUTES.SECURITY} replace />;
  }

  const routeConfig = ROUTE_ACCESS[pathname];
  if (!canAccess({ module: module ?? routeConfig?.module, permission: permission ?? routeConfig?.permission })) {
    return <Navigate to={landingRoute(canAccess)} replace />;
  }

  return <>{children}</>;
};

export default ProtectedRoute;
