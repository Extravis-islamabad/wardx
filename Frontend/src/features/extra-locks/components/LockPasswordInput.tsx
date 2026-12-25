import { Input, type InputProps } from 'antd';

/** Never kept by the browser: it would open the lock for whoever sits there. */
export const LockPasswordInput = (props: InputProps) => <Input.Password {...props} autoComplete="new-password" />;

export default LockPasswordInput;
