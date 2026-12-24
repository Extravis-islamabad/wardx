import { ThemeMode } from '@/constants/enums/theme';
import { useTheme } from '@/theme';
import { Logo } from './Logo';

/** The logo in the cut that reads on the current theme's cards. */
export const ThemedLogo = ({ className }: { className?: string }) => {
  const { mode } = useTheme();
  return <Logo onNav={mode === ThemeMode.DARK} className={className} />;
};

export default ThemedLogo;
