import logo from '@/assets/pamx-logo.png';
import logoLight from '@/assets/pamx-logo-light.png';

/** The PAMX logo. `onNav`: the white cut, for the purple sidebar. */
export const Logo = ({ onNav = false, className }: { onNav?: boolean; className?: string }) => (
  <img src={onNav ? logoLight : logo} alt="PAMX" className={className} />
);

export default Logo;
