import { ROUTES } from '@/constants/enums/routes';

/** The builder, on a saved report or on `new`. */
export const buildPath = (reportId: string) => ROUTES.REPORT_BUILDER.replace(':reportId', reportId);
